"""Policy table. Each row is one line a store owner would recognise."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from parcelmend.rules import Facts, evaluate

TODAY = date(2026, 6, 15)


def ago(n):
    return TODAY - timedelta(days=n)


DELIVERED = Facts(
    as_of=TODAY,
    order_status="delivered",
    shipping_cents=750,
    sku="MUG-STN",
    item_name="Mug set",
    item_cents=3800,
    category="home",
    final_sale=False,
    in_stock=True,
    promised_on=ago(5),
    last_scan_on=ago(5),
    delivered_on=ago(5),
    refunds_90d=0,
)
MOVING = replace(DELIVERED, order_status="shipped", delivered_on=None, last_scan_on=ago(1), promised_on=ago(6))
LOST = replace(MOVING, last_scan_on=ago(12))


def judge(kind, reason, facts, **kw):
    return evaluate(kind, reason, facts, refund_limit=10_000, replacement_limit=15_000, **kw)


@pytest.mark.parametrize(
    "kind,reason,facts,status,code,total",
    [
        ("refund", "damaged", DELIVERED, "allow", "fault_in_window", 3800),
        ("replacement", "damaged", DELIVERED, "allow", "fault_in_window", 0),
        ("replacement", "damaged", replace(DELIVERED, in_stock=False), "deny", "out_of_stock", 0),
        ("refund", "damaged", replace(DELIVERED, item_cents=42_000), "needs_approval", "fault_in_window", 42_000),
        ("refund", "damaged", replace(DELIVERED, item_cents=10_000), "allow", "fault_in_window", 10_000),
        ("refund", "damaged", replace(DELIVERED, item_cents=10_001), "needs_approval", "fault_in_window", 10_001),
        ("refund", "damaged", replace(DELIVERED, delivered_on=ago(30)), "allow", "fault_in_window", 3800),
        ("refund", "damaged", replace(DELIVERED, delivered_on=ago(31)), "needs_approval", "fault_exception", 3800),
        ("refund", "damaged", replace(DELIVERED, delivered_on=ago(46)), "deny", "window_closed", 0),
        ("replacement", "defective", replace(DELIVERED, delivered_on=ago(200)), "needs_approval", "warranty", 0),
        ("refund", "defective", replace(DELIVERED, delivered_on=ago(200)), "deny", "warranty_replacement_only", 0),
        ("replacement", "defective", replace(DELIVERED, delivered_on=ago(366)), "deny", "window_closed", 0),
        ("refund", "damaged", replace(DELIVERED, final_sale=True), "allow", "fault_in_window", 3800),
        ("refund", "changed_mind", replace(DELIVERED, final_sale=True), "deny", "final_sale", 0),
        ("refund", "changed_mind", DELIVERED, "deny", "return_first", 0),
        ("refund", "changed_mind", replace(DELIVERED, delivered_on=ago(31)), "deny", "window_closed", 0),
        ("refund", "damaged", replace(DELIVERED, category="gift_card"), "deny", "gift_card", 0),
        ("refund", "damaged", replace(DELIVERED, refunds_90d=3), "needs_approval", "fault_in_window", 3800),
        ("refund", "damaged", replace(DELIVERED, resolved_scopes=frozenset({"MUG-STN"})), "deny", "already_resolved", 0),
        ("refund", "late", MOVING, "allow", "late", 750),
        ("refund", "late", replace(MOVING, promised_on=ago(2)), "deny", "not_late_enough", 0),
        ("refund", "late", LOST, "deny", "treat_as_lost", 0),
        ("refund", "late", replace(MOVING, resolved_scopes=frozenset({"shipping"})), "deny", "already_resolved", 0),
        ("refund", "lost", LOST, "allow", "lost", 4550),
        ("refund", "lost", replace(LOST, resolved_scopes=frozenset({"shipping"})), "allow", "lost", 3800),
        ("refund", "lost", MOVING, "deny", "not_lost", 0),
        ("refund", "not_received", DELIVERED, "needs_approval", "not_received", 4550),
        ("refund", "not_received", replace(DELIVERED, delivered_on=ago(1)), "deny", "wait_48h", 0),
        ("refund", "not_received", MOVING, "deny", "still_moving", 0),
        ("refund", "damaged", MOVING, "deny", "not_delivered", 0),
        ("refund", "cancel", replace(MOVING, order_status="processing"), "allow", "cancel", 4550),
        ("refund", "cancel", MOVING, "deny", "already_shipped", 0),
    ],
)  # fmt: skip
def test_policy(kind, reason, facts, status, code, total):
    v = judge(kind, reason, facts)
    assert (v.status, v.code, v.total_cents) == (status, code, total)


def test_review_reason_only_makes_things_stricter():
    assert judge("refund", "damaged", DELIVERED, review_reason="odd").status == "needs_approval"
    closed = replace(DELIVERED, delivered_on=ago(90))
    assert judge("refund", "damaged", closed, review_reason="odd").status == "deny"
