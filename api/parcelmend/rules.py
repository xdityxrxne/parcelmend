"""The store's refund and replacement policy as pure code.

The model can only name an order line and a reason. This module decides whether that
is allowed, how much it is worth and whether a person must agree. It reads facts from
the database, never from the conversation.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

Kind = Literal["refund", "replacement"]
Reason = Literal[
    "damaged", "defective", "wrong_item", "not_as_described",
    "changed_mind", "late", "lost", "not_received", "cancel",
]  # fmt: skip
Status = Literal["allow", "needs_approval", "deny"]

FAULT_REASONS = {"damaged", "defective", "wrong_item", "not_as_described"}

LATE_AFTER_DAYS = 3
LOST_AFTER_DAYS = 10
MISSING_WAIT_DAYS = 2
RETURN_WINDOW_DAYS = 30
EXCEPTION_WINDOW_DAYS = 45
WARRANTY_DAYS = 365
FREQUENT_REFUNDS = 3


@dataclass(frozen=True)
class Facts:
    as_of: date
    order_status: str
    shipping_cents: int
    sku: str
    item_name: str
    item_cents: int
    category: str
    final_sale: bool
    in_stock: bool
    promised_on: date
    last_scan_on: date | None
    delivered_on: date | None
    refunds_90d: int
    resolved_scopes: frozenset[str] = frozenset()
    auto_refunded_cents: int = 0  # already paid to this customer without a person agreeing
    auto_replaced_cents: int = 0  # value of goods already sent out the same way
    declined_in_this_run: bool = False  # a person said no to this item during this ticket
    declined_before: bool = False  # or during an earlier one


@dataclass(frozen=True)
class Verdict:
    status: Status
    code: str
    explanation: str
    policy: str  # policy section that backs the decision
    lines: list[tuple[str, int]] = field(default_factory=list)  # (scope, cents)
    review: list[str] = field(default_factory=list)  # why a person must agree

    @property
    def total_cents(self) -> int:
        return sum(cents for _, cents in self.lines)


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def _deny(code: str, explanation: str, policy: str) -> Verdict:
    return Verdict("deny", code, explanation, policy)


def is_lost(f: Facts) -> bool:
    return (
        f.order_status == "shipped"
        and f.last_scan_on is not None
        and (f.as_of - f.last_scan_on).days >= LOST_AFTER_DAYS
    )


def days_late(f: Facts) -> int:
    return max(0, ((f.delivered_on or f.as_of) - f.promised_on).days)


def evaluate(
    kind: Kind,
    reason: Reason,
    f: Facts,
    *,
    refund_limit: int,
    replacement_limit: int,
    review_reason: str | None = None,
) -> Verdict:
    """Decide one request. `review_reason` can only make the outcome stricter."""
    if f.declined_in_this_run:
        return _deny("declined", "A team member declined this request.", "refunds#3")
    base = _entitlement(kind, reason, f)
    if base.status == "deny":
        return base

    review = list(base.review)
    # Limits are cumulative per customer, so a large refund cannot be split into small ones.
    if kind == "refund" and base.total_cents + f.auto_refunded_cents > refund_limit:
        earlier = f" together with {money(f.auto_refunded_cents)} refunded earlier" if f.auto_refunded_cents else ""
        review.append(f"{money(base.total_cents)}{earlier} is above the {money(refund_limit)} automatic refund limit")
    if kind == "replacement" and f.item_cents + f.auto_replaced_cents > replacement_limit:
        earlier = f" together with {money(f.auto_replaced_cents)} replaced earlier" if f.auto_replaced_cents else ""
        review.append(
            f"An item worth {money(f.item_cents)}{earlier} is above the {money(replacement_limit)} "
            "automatic replacement limit"
        )
    if f.refunds_90d >= FREQUENT_REFUNDS:
        review.append(f"The customer already had {f.refunds_90d} refunds in the last 90 days")
    if f.declined_before:
        review.append("A person already declined a request for this item")
    if review_reason:
        review.append(review_reason)

    status: Status = "needs_approval" if review else "allow"
    return Verdict(status, base.code, base.explanation, base.policy, base.lines, review)


def _entitlement(kind: Kind, reason: Reason, f: Facts) -> Verdict:
    scope = "shipping" if reason == "late" else f.sku
    if scope in f.resolved_scopes:
        what = "The delivery fee" if scope == "shipping" else f.item_name
        return _deny("already_resolved", f"{what} was already refunded or replaced on this order.", "refunds#3")
    if f.category == "gift_card":
        return _deny("gift_card", "Gift cards cannot be refunded or replaced.", "gift-cards#1")

    delivered_days = (f.as_of - f.delivered_on).days if f.delivered_on else None

    if reason == "late":
        return _late(kind, f)
    if reason == "cancel":
        if kind != "refund":
            return _deny("cancel_is_refund", "Cancelling an order leads to a refund.", "cancellations#1")
        if f.order_status != "processing":
            return _deny(
                "already_shipped",
                "The order has already shipped, so it can't be cancelled. It can be returned after delivery.",
                "cancellations#2",
            )
        return Verdict("allow", "cancel", "The order has not shipped yet.", "cancellations#1", _with_shipping(f))
    if reason == "lost":
        if not is_lost(f):
            return _deny(
                "not_lost",
                f"Tracking does not show a lost parcel. That needs {LOST_AFTER_DAYS} days without a scan.",
                "shipping#3",
            )
        return _goods(kind, f, "lost", "The carrier has not scanned the parcel in over "
                      f"{LOST_AFTER_DAYS} days.", "shipping#3", include_shipping=True)  # fmt: skip
    if reason == "not_received":
        if delivered_days is None:
            return _deny("still_moving", "The parcel is still on its way.", "shipping#1")
        if delivered_days < MISSING_WAIT_DAYS:
            return _deny(
                "wait_48h",
                "Parcels marked delivered sometimes turn up within 48 hours, so we wait that long first.",
                "shipping#4",
            )
        return _goods(
            kind, f, "not_received", "Tracking says delivered but the customer does not have it.",
            "shipping#4", include_shipping=True,
            review=["Tracking says delivered, so a person must check the claim"],
        )  # fmt: skip

    if delivered_days is None:
        return _deny("not_delivered", "The order has not been delivered yet.", "shipping#1")

    if reason == "changed_mind":
        if f.final_sale:
            return _deny("final_sale", "Final sale items can't be returned.", "returns#3")
        if delivered_days > RETURN_WINDOW_DAYS:
            return _deny(
                "window_closed",
                f"The {RETURN_WINDOW_DAYS}-day return window closed. Delivery was {delivered_days} days ago.",
                "returns#1",
            )
        return _deny(
            "return_first",
            "The item can be returned. The refund is paid after the return reaches the warehouse.",
            "returns#2",
        )

    # Faulty, damaged, wrong or misdescribed goods
    if delivered_days <= RETURN_WINDOW_DAYS:
        return _goods(kind, f, "fault_in_window", f"Reported {delivered_days} days after delivery.", "damaged-items#1")
    if delivered_days <= EXCEPTION_WINDOW_DAYS:
        return _goods(
            kind, f, "fault_exception", f"Reported {delivered_days} days after delivery.", "damaged-items#3",
            review=[f"The report came {delivered_days} days after delivery, past the "
                    f"{RETURN_WINDOW_DAYS}-day window"],
        )  # fmt: skip
    if reason == "defective" and delivered_days <= WARRANTY_DAYS and kind == "replacement":
        return _goods(
            kind, f, "warranty", "The item is within its one-year warranty.", "warranty#1",
            review=["Warranty claims need a person to confirm the fault"],
        )  # fmt: skip
    if reason == "defective" and delivered_days <= WARRANTY_DAYS:
        return _deny(
            "warranty_replacement_only", "The one-year warranty covers a replacement, not a refund.",
            "warranty#1",
        )  # fmt: skip
    return _deny(
        "window_closed",
        f"The {RETURN_WINDOW_DAYS}-day window closed. Delivery was {delivered_days} days ago.",
        "damaged-items#3",
    )


def _late(kind: Kind, f: Facts) -> Verdict:
    if kind != "refund":
        return _deny("late_fee_only", "A late parcel qualifies for the delivery fee back.", "shipping#2")
    if is_lost(f):
        return _deny("treat_as_lost", "The parcel counts as lost, not late.", "shipping#3")
    if f.order_status == "processing":
        return _deny("not_shipped", "The order has not shipped yet.", "shipping#1")
    late = days_late(f)
    if late < LATE_AFTER_DAYS:
        return _deny(
            "not_late_enough",
            f"The delivery fee is refunded once a parcel is {LATE_AFTER_DAYS} days late.",
            "shipping#2",
        )
    if f.shipping_cents == 0:
        return _deny("free_delivery", "Delivery was free on this order.", "shipping#2")
    return Verdict("allow", "late", f"The parcel is {late} days late.", "shipping#2", [("shipping", f.shipping_cents)])


def _with_shipping(f: Facts) -> list[tuple[str, int]]:
    lines = [(f.sku, f.item_cents)]
    if f.shipping_cents and "shipping" not in f.resolved_scopes:
        lines.append(("shipping", f.shipping_cents))
    return lines


def _goods(
    kind: Kind, f: Facts, code: str, explanation: str, policy: str,
    *, include_shipping: bool = False, review: list[str] | None = None,
) -> Verdict:  # fmt: skip
    if kind == "replacement":
        if not f.in_stock:
            return _deny("out_of_stock", f"{f.item_name} is out of stock, so it can't be replaced.",
                         "damaged-items#2")  # fmt: skip
        lines = [(f.sku, 0)]
    else:
        lines = _with_shipping(f) if include_shipping else [(f.sku, f.item_cents)]
    return Verdict("allow", code, explanation, policy, lines, review or [])
