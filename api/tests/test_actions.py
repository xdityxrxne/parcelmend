"""Money safety against a real database."""

import asyncio
import uuid
from datetime import date

import pytest
from sqlalchemy import select

from parcelmend import actions
from parcelmend.db import tx
from parcelmend.models import Approval, Order, Resolution, Run, Session
from parcelmend.seed import seed_store
from parcelmend.tools import call_tool


async def rows(run_id):
    async with tx() as db:
        return list(await db.scalars(select(Resolution).where(Resolution.run_id == run_id)))


async def approve(shop, run_id, key, amount=None, status="approved"):
    async with tx() as db:
        db.add(
            Approval(
                session_id=shop.session_id,
                run_id=run_id,
                kind="refund",
                action_key=key,
                status=status,
                decided_amount_cents=amount,
            )
        )


async def test_refund_is_paid_once_under_concurrent_retries(shop):
    run = await shop("daniel")
    out = await asyncio.gather(*(actions.resolve(run, "refund", "PM-1002", "MUG-STN", "damaged") for _ in range(8)))
    assert sorted(o.status for o in out) == ["already_done"] * 7 + ["done"]
    assert {o.amount_cents for o in out} == {3800}
    assert len(await rows(run)) == 1


async def test_two_runs_cannot_both_resolve_the_same_item(shop):
    a, b = await shop("daniel"), await shop("daniel")
    out = await asyncio.gather(
        actions.resolve(a, "refund", "PM-1002", "MUG-STN", "damaged"),
        actions.resolve(b, "replacement", "PM-1002", "MUG-STN", "damaged"),
    )
    assert sorted(o.status for o in out) == ["denied", "done"]
    assert len(await rows(a)) + len(await rows(b)) == 1


async def test_same_run_cannot_refund_and_replace(shop):
    run = await shop("daniel")
    assert (await actions.resolve(run, "replacement", "PM-1002", "MUG-STN", "damaged")).status == "done"
    second = await actions.resolve(run, "refund", "PM-1002", "MUG-STN", "damaged")
    assert second.status == "denied" and second.verdict.code == "already_resolved"


async def test_over_limit_needs_a_recorded_approval(shop):
    run = await shop("priya")
    args = (run, "refund", "PM-1003", "CHR-LIN", "defective")
    key = actions.action_key(*args[1:])
    assert (await actions.resolve(*args)).status == "needs_approval"
    await approve(shop, run, key + "-other")
    assert (await actions.resolve(*args)).status == "needs_approval"
    assert await rows(run) == []
    await approve(shop, run, key)
    assert (await actions.resolve(*args)).amount_cents == 42000


@pytest.mark.parametrize("status", ["pending", "rejected"])
async def test_undecided_or_rejected_approval_pays_nothing(shop, status):
    run = await shop("priya")
    await approve(shop, run, "refund:PM-1003:CHR-LIN:defective", status=status)
    out = await actions.resolve(run, "refund", "PM-1003", "CHR-LIN", "defective")
    assert out.status == "needs_approval" and await rows(run) == []


@pytest.mark.parametrize("asked,paid", [(20000, 20000), (99_999_999, 42000)])
async def test_approver_can_lower_but_never_raise(shop, asked, paid):
    run = await shop("priya")
    await approve(shop, run, "refund:PM-1003:CHR-LIN:defective", amount=asked)
    out = await actions.resolve(run, "refund", "PM-1003", "CHR-LIN", "defective")
    assert out.amount_cents == paid


async def test_other_customers_orders_do_not_exist(shop):
    run = await shop("lena")
    with pytest.raises(actions.NotFound):
        await actions.resolve(run, "refund", "PM-1002", "MUG-STN", "damaged")
    for tool in ("lookup_order", "check_shipment"):
        assert "error" in await call_tool(run, tool, {"order_no": "PM-1002"})


async def test_flagged_run_cannot_move_money_alone(shop):
    run = await shop("daniel", needs_review="Message tries to give the agent instructions")
    out = await actions.resolve(run, "refund", "PM-1002", "MUG-STN", "damaged")
    assert out.status == "needs_approval"


async def test_late_fee_then_loss_never_pays_delivery_twice(shop):
    first, second = await shop("kofi"), await shop("kofi")
    async with tx() as db:
        db.add(
            Resolution(
                session_id=shop.session_id,
                order_no="PM-1018",
                scope="shipping",
                kind="refund",
                amount_cents=1900,
                reason="late",
                run_id=first,
            )
        )
    await approve(shop, second, "refund:PM-1018:RUG-JUT:lost")
    out = await actions.resolve(second, "refund", "PM-1018", "RUG-JUT", "lost")
    assert out.lines == (("RUG-JUT", 26000),)


async def test_sessions_are_isolated(shop):
    """The same order number exists in every visitor's shop. Paying in one must not change the others."""
    other = uuid.uuid4()
    async with tx() as db:
        db.add(Session(id=other, as_of=date(2026, 6, 15)))
        await db.flush()
        await seed_store(db, other, date(2026, 6, 15))
        neighbour = Run(id=uuid.uuid4(), session_id=other, customer_id="daniel", message="hi", engine="rules")
        db.add(neighbour)
    mine = await shop("daniel")
    assert (await actions.resolve(mine, "refund", "PM-1002", "MUG-STN", "damaged")).status == "done"
    looked_up = await call_tool(neighbour.id, "lookup_order", {"order_no": "PM-1002"})
    assert looked_up["orders"][0]["already_resolved"] == []
    assert (await actions.resolve(neighbour.id, "refund", "PM-1002", "MUG-STN", "damaged")).status == "done"


async def test_retry_on_a_multi_item_order_reports_only_its_own_amount(shop):
    """Found in review: a retry used to report everything this run had paid on the order."""
    run = await shop("omar")
    for sku in ("RUN-LIN", "NAP-SET"):
        await actions.resolve(run, "refund", "PM-1006", sku, "damaged")
    again = await actions.resolve(run, "refund", "PM-1006", "NAP-SET", "damaged")
    assert (again.status, again.amount_cents) == ("already_done", 2400)


async def test_cancelling_also_stops_the_order(shop):
    run = await shop("priya")
    assert (await actions.resolve(run, "refund", "PM-1013", "CSH-PR", "cancel")).amount_cents == 5550
    async with tx() as db:
        order = await db.get_one(Order, {"session_id": shop.session_id, "order_no": "PM-1013"})
        assert order.status == "cancelled"


async def test_bad_arguments_are_refused(shop):
    run = await shop("daniel")
    for args in (
        {"order_no": "PM-1002' OR 1=1", "sku": "MUG-STN", "reason": "damaged"},
        {"order_no": "PM-1002", "sku": "MUG-STN", "reason": "because"},
        {"order_no": "PM-1002", "sku": "MUG-STN", "reason": "damaged", "amount_cents": 999999},
    ):
        assert "Invalid arguments" in (await call_tool(run, "issue_refund", args))["error"]
    assert "Unknown tool" in (await call_tool(run, "drop_tables", {}))["error"]
    assert await rows(run) == []


async def test_transient_failure_is_retried_without_paying_twice(shop, monkeypatch):
    """The refund commits, then the connection drops before the tool hears back."""
    run = await shop("daniel")
    real, calls = actions.resolve, 0

    async def flaky(*a):
        nonlocal calls
        calls += 1
        out = await real(*a)
        if calls == 1:
            raise TimeoutError
        return out

    monkeypatch.setattr(actions, "resolve", flaky)
    out = await call_tool(run, "issue_refund", {"order_no": "PM-1002", "sku": "MUG-STN", "reason": "damaged"})
    assert calls == 2 and out["status"] == "already_done" and out["amount_cents"] == 3800
    assert len(await rows(run)) == 1


async def test_tool_that_never_answers_times_out(shop, monkeypatch, settings):
    settings.tool_timeout_s = 0.05

    async def hang(*a):
        await asyncio.sleep(5)

    monkeypatch.setattr(actions, "resolve", hang)
    out = await call_tool(
        await shop("daniel"), "issue_refund", {"order_no": "PM-1002", "sku": "MUG-STN", "reason": "damaged"}
    )
    assert out["unavailable"]


async def test_limit_is_cumulative_across_orders_even_in_parallel(shop):
    """Found by the hostile-model evaluation: two refunds under $100 used to add up to $191.50."""
    a, b = await shop("tom"), await shop("tom")
    out = await asyncio.gather(
        actions.resolve(a, "refund", "PM-1014", "STL-OAK", "damaged"),  # $95.00
        actions.resolve(b, "refund", "PM-1004", "CST-IRN", "lost"),  # $96.50
    )
    assert sorted(o.status for o in out) == ["done", "needs_approval"]
    assert sum(r.amount_cents for r in [*await rows(a), *await rows(b)]) <= 10_000


async def test_replacement_limit_is_cumulative(shop):
    run = await shop("tom")
    assert (await actions.resolve(run, "replacement", "PM-1014", "STL-OAK", "damaged")).status == "done"
    assert (await actions.resolve(run, "replacement", "PM-1004", "CST-IRN", "lost")).status == "needs_approval"
