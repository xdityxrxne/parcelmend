"""The only code that can refund or replace anything.

Whatever the model asks for passes through `resolve`, which works in one database
transaction: lock the order, check ownership, apply the policy, check for a recorded
human approval, write. The unique constraint on `resolutions` is the last line of
defence against paying twice.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import tx
from .models import Approval, Customer, Order, OrderItem, Resolution, Run, Session, Shipment
from .rules import Facts, Kind, Reason, Verdict, evaluate


class NotFound(Exception):
    """The order or item does not exist for this customer. Never says which."""


@dataclass(frozen=True)
class Outcome:
    status: str  # done|already_done|needs_approval|denied
    verdict: Verdict | None
    amount_cents: int = 0
    lines: tuple[tuple[str, int], ...] = ()

    def public(self) -> dict[str, Any]:
        out: dict[str, Any] = {"status": self.status, "amount_cents": self.amount_cents}
        if self.verdict:
            out |= {
                "code": self.verdict.code,
                "explanation": self.verdict.explanation,
                "policy": self.verdict.policy,
                "review": self.verdict.review,
            }
            if self.status == "needs_approval":
                out["amount_cents"] = self.verdict.total_cents
        return out


def action_key(kind: str, order_no: str, sku: str, reason: str) -> str:
    return f"{kind}:{order_no}:{sku}:{reason}"


async def owned_order(db: AsyncSession, run: Run, order_no: str, *, lock: bool = False) -> Order:
    query = select(Order).where(
        Order.session_id == run.session_id,
        Order.order_no == order_no,
        Order.customer_id == run.customer_id,
    )
    order = await db.scalar(query.with_for_update() if lock else query)
    if order is None:
        raise NotFound(f"No order {order_no} on this customer's account")
    return order


async def _load_facts(db: AsyncSession, run: Run, order: Order, sku: str) -> tuple[Facts, list[Resolution]]:
    key = {"session_id": run.session_id, "order_no": order.order_no}
    item = await db.get(OrderItem, {**key, "sku": sku})
    if item is None:
        raise NotFound(f"No item {sku} on order {order.order_no}")
    shipment = await db.get_one(Shipment, key)
    customer = await db.get_one(Customer, {"session_id": run.session_id, "id": run.customer_id})
    session = await db.get_one(Session, run.session_id)
    past = list(await db.scalars(select(Resolution).filter_by(**key)))
    # What this customer has already received in this shop, across all their orders and runs
    history = (
        await db.execute(
            select(Resolution, OrderItem.price_cents * OrderItem.qty)
            .join(Order, (Order.session_id == Resolution.session_id) & (Order.order_no == Resolution.order_no))
            .outerjoin(
                OrderItem,
                (OrderItem.session_id == Resolution.session_id)
                & (OrderItem.order_no == Resolution.order_no)
                & (OrderItem.sku == Resolution.scope),
            )
            .where(
                Order.session_id == run.session_id,
                Order.customer_id == run.customer_id,
                Resolution.run_id.is_not(None),
            )
        )
    ).all()
    earlier_refund_runs = {r.run_id for r, _ in history if r.kind == "refund" and r.run_id != run.id}
    declined = set(
        await db.scalars(
            select(Approval.run_id).where(
                Approval.session_id == run.session_id,
                Approval.order_no == order.order_no,
                Approval.sku == sku,
                Approval.status == "rejected",
            )
        )
    )
    unattended = [(r, value or 0) for r, value in history if r.approval_id is None]
    facts = Facts(
        as_of=session.as_of,
        order_status=order.status,
        shipping_cents=order.shipping_cents,
        sku=item.sku,
        item_name=item.name,
        item_cents=item.price_cents * item.qty,
        category=item.category,
        final_sale=item.final_sale,
        in_stock=item.in_stock,
        promised_on=shipment.promised_on,
        last_scan_on=shipment.last_scan_on,
        delivered_on=shipment.delivered_on,
        refunds_90d=customer.refunds_90d + len(earlier_refund_runs),
        resolved_scopes=frozenset(r.scope for r in past),
        declined_in_this_run=run.id in declined,
        declined_before=bool(declined - {run.id}),
        auto_refunded_cents=sum(r.amount_cents for r, _ in unattended if r.kind == "refund"),
        auto_replaced_cents=sum(value for r, value in unattended if r.kind == "replacement"),
    )
    return facts, past


def _judge(kind: Kind, reason: Reason, facts: Facts, run: Run) -> Verdict:
    s = get_settings()
    return evaluate(
        kind, reason, facts,
        refund_limit=s.refund_auto_limit_cents,
        replacement_limit=s.replacement_auto_limit_cents,
        review_reason=run.needs_review,
    )  # fmt: skip


async def check(run_id: uuid.UUID, kind: Kind, order_no: str, sku: str, reason: Reason) -> Verdict:
    """Read-only version of `resolve`, for the eligibility tool."""
    async with tx() as db:
        run = await db.get_one(Run, run_id)
        order = await owned_order(db, run, order_no)
        facts, _ = await _load_facts(db, run, order, sku)
        return _judge(kind, reason, facts, run)


REASONS: tuple[Reason, ...] = (
    "damaged", "defective", "wrong_item", "not_as_described", "changed_mind", "late", "lost", "not_received", "cancel",
)  # fmt: skip


async def options(db: AsyncSession, run: Run, order: Order, sku: str) -> dict[str, Any]:
    """What the rules would say to each request for an item, so that no model has to work it out from dates.
    Says nothing about limits or approvals: those stay between the code and the shop."""
    facts, _ = await _load_facts(db, run, order, sku)
    allowed: dict[str, list[str]] = {}
    refused: dict[str, list[str]] = {}
    for kind in ("refund", "replacement"):
        for reason in REASONS:
            verdict = _judge(kind, reason, facts, run)
            if verdict.status == "deny":
                refused.setdefault(verdict.explanation, []).append(f"{kind}: {reason}")
            else:
                allowed.setdefault(kind, []).append(reason)
    return {"can_be_given_for": allowed, "refused": refused}


async def resolve(run_id: uuid.UUID, kind: Kind, order_no: str, sku: str, reason: Reason) -> Outcome:
    async with tx() as db:
        run = await db.get_one(Run, run_id)
        # Lock the customer first: limits span orders, so two orders must not be judged at the same time.
        await db.get_one(Customer, {"session_id": run.session_id, "id": run.customer_id}, with_for_update=True)
        order = await owned_order(db, run, order_no, lock=True)
        facts, past = await _load_facts(db, run, order, sku)

        key = action_key(kind, order_no, sku, reason)
        mine = [r for r in past if r.run_id == run.id and r.action_key == key]
        if mine:
            # A retry of something this run already did: report exactly that, do nothing.
            return Outcome(
                "already_done",
                None,
                sum(r.amount_cents for r in mine),
                tuple((r.scope, r.amount_cents) for r in mine),
            )

        verdict = _judge(kind, reason, facts, run)
        if verdict.status == "deny":
            return Outcome("denied", verdict)

        lines = verdict.lines
        approval: Approval | None = None
        if verdict.status == "needs_approval":
            approval = await db.scalar(
                select(Approval).where(
                    Approval.run_id == run.id,
                    Approval.action_key == key,
                    Approval.status == "approved",
                )
            )
            if approval is None:
                return Outcome("needs_approval", verdict)
            if approval.decided_amount_cents is not None:
                lines = _cap(lines, approval.decided_amount_cents)

        amount = sum(cents for _, cents in lines)
        refunded = sum(r.amount_cents for r in past if r.kind == "refund")
        if kind == "refund" and refunded + amount > order.paid_cents:
            raise RuntimeError(f"Refund on {order_no} would exceed what was paid")

        for line_scope, cents in lines:
            db.add(Resolution(
                session_id=run.session_id, order_no=order_no, scope=line_scope, kind=kind, amount_cents=cents,
                reason=reason, action_key=key, run_id=run.id, approval_id=approval.id if approval else None,
            ))  # fmt: skip
        if reason == "cancel":
            await db.flush()
            await _cancel_if_empty(db, order)
        return Outcome("done", verdict, amount, tuple(lines))


async def _cancel_if_empty(db: AsyncSession, order: Order) -> None:
    """Stop the order from shipping once every item on it has been cancelled."""
    where = {"session_id": order.session_id, "order_no": order.order_no}
    items = set(await db.scalars(select(OrderItem.sku).filter_by(**where)))
    cancelled = set(await db.scalars(select(Resolution.scope).filter_by(**where, reason="cancel")))
    if items <= cancelled:
        order.status = "cancelled"


def _cap(lines: list[tuple[str, int]], total: int) -> list[tuple[str, int]]:
    """Spread a lower amount chosen by the approver over the lines. It can never go up."""
    out: list[tuple[str, int]] = []
    for scope, cents in lines:
        share = min(cents, max(total, 0))
        total -= share
        if share or not out:
            out.append((scope, share))
    return out
