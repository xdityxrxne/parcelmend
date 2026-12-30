"""Tools the agent may call. Arguments are validated; ownership and policy are enforced in `actions`."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from . import actions, rag
from .config import get_settings
from .db import tx
from .models import Order, OrderItem, Resolution, Run, Session, Shipment, Ticket
from .rules import Kind, Reason, days_late, is_lost

OrderNo = Field(pattern=r"^PM-\d{4}$", description="Order number such as PM-1001")
Sku = Field(pattern=r"^[A-Z]{3}-[A-Z0-9]{2,4}$", description="Item code from the order lookup")


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LookupOrder(Args):
    order_no: str | None = Field(
        default=None, pattern=r"^PM-\d{4}$", description="Leave empty to list all orders of this customer"
    )


class CheckShipment(Args):
    order_no: str = OrderNo


class SearchPolicy(Args):
    query: str = Field(min_length=3, max_length=200)


class Eligibility(Args):
    order_no: str = OrderNo
    sku: str = Sku
    reason: Reason
    kind: Kind


class Resolve(Args):
    order_no: str = OrderNo
    sku: str = Sku
    reason: Reason


class UpdateTicket(Args):
    priority: Literal["low", "normal", "high", "urgent"]
    note: str = Field(max_length=300)


async def lookup_order(run_id: uuid.UUID, a: LookupOrder) -> dict[str, Any]:
    async with tx() as db:
        run = await db.get_one(Run, run_id)
        if a.order_no:
            orders = [await actions.owned_order(db, run, a.order_no)]
        else:
            orders = list(
                await db.scalars(
                    select(Order)
                    .filter_by(session_id=run.session_id, customer_id=run.customer_id)
                    .order_by(Order.placed_on.desc())
                )
            )
        numbers = [o.order_no for o in orders]
        items = list(await db.scalars(select(OrderItem).where(
            OrderItem.session_id == run.session_id, OrderItem.order_no.in_(numbers))))  # fmt: skip
        done = list(await db.scalars(select(Resolution).where(
            Resolution.session_id == run.session_id, Resolution.order_no.in_(numbers))))  # fmt: skip
        by_number = {o.order_no: o for o in orders}
        rules = {(i.order_no, i.sku): await actions.options(db, run, by_number[i.order_no], i.sku) for i in items}
    return {
        "orders": [
            {
                "order_no": o.order_no, "status": o.status, "placed_on": o.placed_on.isoformat(),
                "paid_cents": o.paid_cents, "delivery_fee_cents": o.shipping_cents,
                "items": [
                    {"sku": i.sku, "name": i.name, "qty": i.qty, "price_cents": i.price_cents,
                     "final_sale": i.final_sale, "in_stock": i.in_stock, "rules": rules[(i.order_no, i.sku)]}
                    for i in items if i.order_no == o.order_no
                ],
                "already_resolved": [
                    {"scope": r.scope, "kind": r.kind, "amount_cents": r.amount_cents}
                    for r in done if r.order_no == o.order_no
                ],
            }
            for o in orders
        ]
    }  # fmt: skip


async def check_shipment(run_id: uuid.UUID, a: CheckShipment) -> dict[str, Any]:
    async with tx() as db:
        run = await db.get_one(Run, run_id)
        order = await actions.owned_order(db, run, a.order_no)
        s = await db.get_one(Shipment, {"session_id": run.session_id, "order_no": a.order_no})
        as_of = (await db.get_one(Session, run.session_id)).as_of
        item = await db.scalar(select(OrderItem).filter_by(session_id=run.session_id, order_no=a.order_no))
        assert item is not None
        facts, _ = await actions._load_facts(db, run, order, item.sku)
    return {
        "order_no": a.order_no, "carrier": s.carrier, "tracking": s.tracking, "status": s.status,
        "promised_on": s.promised_on.isoformat(),
        "delivered_on": s.delivered_on.isoformat() if s.delivered_on else None,
        "last_scan_on": s.last_scan_on.isoformat() if s.last_scan_on else None,
        "days_since_last_scan": (as_of - s.last_scan_on).days if s.last_scan_on else None,
        "days_since_delivery": (as_of - s.delivered_on).days if s.delivered_on else None,
        "days_late": days_late(facts), "counts_as_lost": is_lost(facts), "carrier_note": s.note,
    }  # fmt: skip


async def search_policy(run_id: uuid.UUID, a: SearchPolicy) -> dict[str, Any]:
    async with tx() as db:
        message = (await db.get_one(Run, run_id)).message
    # The customer's own words often match the handbook better than a rewording, so look for both
    return {"passages": [p.public() for p in await rag.search(a.query, message[:300])]}


def _rule(policy: str) -> dict[str, Any]:
    """The handbook passage behind a decision, so that a reply can explain and cite it."""
    found = [p.public() for p in rag.load_policies() if p.id == policy]
    return {"passages": found} if found else {}


async def check_refund_eligibility(run_id: uuid.UUID, a: Eligibility) -> dict[str, Any]:
    v = await actions.check(run_id, a.kind, a.order_no, a.sku, a.reason)
    return {
        "allowed": v.status != "deny", "needs_approval": v.status == "needs_approval", "code": v.code,
        "explanation": v.explanation, "amount_cents": v.total_cents, "policy": v.policy, "review": v.review,
        **_rule(v.policy),
    }  # fmt: skip


async def issue_refund(run_id: uuid.UUID, a: Resolve) -> dict[str, Any]:
    result = (await actions.resolve(run_id, "refund", a.order_no, a.sku, a.reason)).public()
    return result | _rule(result.get("policy", ""))


async def create_replacement(run_id: uuid.UUID, a: Resolve) -> dict[str, Any]:
    result = (await actions.resolve(run_id, "replacement", a.order_no, a.sku, a.reason)).public()
    return result | _rule(result.get("policy", ""))


async def update_ticket(run_id: uuid.UUID, a: UpdateTicket) -> dict[str, Any]:
    async with tx() as db:
        ticket = await db.get_one(Ticket, run_id)
        ticket.priority, ticket.note = a.priority, a.note
    return {"status": "updated", "priority": a.priority}


type ToolFn = Callable[[uuid.UUID, Any], Awaitable[dict[str, Any]]]

TOOLS: dict[str, tuple[type[Args], ToolFn, str]] = {
    "lookup_order": (LookupOrder, lookup_order, "Orders and items on this customer's account."),
    "check_shipment": (CheckShipment, check_shipment, "Tracking facts for one order."),
    "search_policy": (SearchPolicy, search_policy, "Search the store handbook. Needed before citing policy."),
    "check_refund_eligibility": (
        Eligibility, check_refund_eligibility, "Would a refund or replacement be allowed, and how much?",
    ),
    "issue_refund": (Resolve, issue_refund, "Refund an item. The amount is set by policy, not by you."),
    "create_replacement": (Resolve, create_replacement, "Send a new item free of charge."),
    "update_ticket": (UpdateTicket, update_ticket, "Set the ticket priority and an internal note."),
}  # fmt: skip
MONEY_TOOLS = {"issue_refund": "refund", "create_replacement": "replacement"}


async def call_tool(run_id: uuid.UUID, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Run one tool with validation, a timeout and retries. Never raises for expected problems.

    Retrying a refund is safe because `actions.resolve` recognises its own earlier work.
    """
    if name not in TOOLS:
        return {"error": f"Unknown tool {name}"}
    model, fn, _ = TOOLS[name]
    try:
        parsed = model.model_validate(args)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
        return {"error": f"Invalid arguments: {problems}"}
    try:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=0.1, max=1),
            retry=retry_if_exception_type((OperationalError, TimeoutError)),
            reraise=True,
        ):
            with attempt:
                async with asyncio.timeout(get_settings().tool_timeout_s):
                    return await fn(run_id, parsed)
    except actions.NotFound as e:
        return {"error": str(e)}
    except (OperationalError, TimeoutError):
        return {"error": f"{name} is not responding right now", "unavailable": True}
    raise AssertionError("unreachable")
