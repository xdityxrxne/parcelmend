"""Database schema.

Every store table carries session_id, so each visitor works on a private copy of
the simulated shop. `resolutions` is the only table that represents money or goods
leaving the store, and its unique constraint is what makes actions idempotent.
"""

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {  # noqa: RUF012
        str: Text,
        dict[str, Any]: JSONB,
        list[Any]: JSONB,
        datetime: DateTime(timezone=True),
        date: Date,
    }


def _session_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    as_of: Mapped[date]  # the shop's "today"; seed dates are relative to it


class Customer(Base):
    __tablename__ = "customers"
    session_id: Mapped[uuid.UUID] = _session_fk()
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    email: Mapped[str]
    refunds_90d: Mapped[int] = mapped_column(default=0)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        ForeignKeyConstraint(["session_id", "customer_id"], ["customers.session_id", "customers.id"]),
        CheckConstraint("status in ('processing','shipped','delivered','cancelled')", name="ck_order_status"),
    )
    session_id: Mapped[uuid.UUID] = _session_fk()
    order_no: Mapped[str] = mapped_column(primary_key=True)
    customer_id: Mapped[str]
    status: Mapped[str]
    placed_on: Mapped[date]
    shipping_cents: Mapped[int]
    paid_cents: Mapped[int]


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (ForeignKeyConstraint(["session_id", "order_no"], ["orders.session_id", "orders.order_no"]),)
    session_id: Mapped[uuid.UUID] = _session_fk()
    order_no: Mapped[str] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    qty: Mapped[int]
    price_cents: Mapped[int]
    category: Mapped[str]
    final_sale: Mapped[bool] = mapped_column(default=False)
    in_stock: Mapped[bool] = mapped_column(default=True)


class Shipment(Base):
    __tablename__ = "shipments"
    __table_args__ = (ForeignKeyConstraint(["session_id", "order_no"], ["orders.session_id", "orders.order_no"]),)
    session_id: Mapped[uuid.UUID] = _session_fk()
    order_no: Mapped[str] = mapped_column(primary_key=True)
    carrier: Mapped[str]
    tracking: Mapped[str]
    status: Mapped[str]
    promised_on: Mapped[date]
    last_scan_on: Mapped[date | None]
    delivered_on: Mapped[date | None]
    note: Mapped[str] = mapped_column(default="")


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    customer_id: Mapped[str]
    scenario: Mapped[str | None]
    message: Mapped[str]
    engine: Mapped[str]
    status: Mapped[str] = mapped_column(default="running")  # running|waiting|resolved|escalated|failed
    outcome: Mapped[str | None]
    intent: Mapped[str | None]
    urgency: Mapped[str | None]
    needs_review: Mapped[str | None]  # why money may not move without a person, set by code
    reply: Mapped[str | None]
    citations: Mapped[list[Any]] = mapped_column(default=list)
    escalation: Mapped[dict[str, Any] | None]
    steps: Mapped[int] = mapped_column(default=0)
    tokens_in: Mapped[int] = mapped_column(default=0)
    tokens_out: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(12, 6, asdecimal=False), default=0)
    active_ms: Mapped[int] = mapped_column(default=0)  # excludes time spent waiting for a person
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    finished_at: Mapped[datetime | None]


class RunEvent(Base):
    __tablename__ = "run_events"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(server_default=func.now())
    kind: Mapped[str]  # step|tool|check|approval|reply|escalation|done|error
    title: Mapped[str]  # plain English
    detail: Mapped[str] = mapped_column(default="")
    tone: Mapped[str] = mapped_column(default="neutral")  # neutral|good|hold|stop
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)  # technical view
    latency_ms: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(12, 6, asdecimal=False), default=0)


class Ticket(Base):
    __tablename__ = "tickets"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(default="open")  # open|awaiting_approval|resolved|escalated
    priority: Mapped[str] = mapped_column(default="normal")
    note: Mapped[str] = mapped_column(default="")


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (UniqueConstraint("run_id", "action_key", name="uq_approval_action"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    kind: Mapped[str]  # refund|replacement|reply
    action_key: Mapped[str]
    order_no: Mapped[str | None]
    sku: Mapped[str | None]
    amount_cents: Mapped[int | None]
    why: Mapped[list[Any]] = mapped_column(default=list)
    evidence: Mapped[list[Any]] = mapped_column(default=list)
    draft: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="pending")  # pending|approved|rejected
    decided_amount_cents: Mapped[int | None]
    decided_reply: Mapped[str | None]
    note: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    decided_at: Mapped[datetime | None]


class Resolution(Base):
    """Money or goods given to a customer. One row per order line, ever."""

    __tablename__ = "resolutions"
    __table_args__ = (
        UniqueConstraint("session_id", "order_no", "scope", name="uq_resolution_scope"),
        ForeignKeyConstraint(["session_id", "order_no"], ["orders.session_id", "orders.order_no"]),
        CheckConstraint("kind in ('refund','replacement')", name="ck_resolution_kind"),
        CheckConstraint("amount_cents >= 0", name="ck_resolution_amount"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    order_no: Mapped[str]
    scope: Mapped[str]  # a SKU, or 'shipping'
    kind: Mapped[str]
    amount_cents: Mapped[int]
    reason: Mapped[str]
    action_key: Mapped[str] = mapped_column(default="")  # which request paid this line
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    approval_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("approvals.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class PolicyChunk(Base):
    __tablename__ = "policy_chunks"
    __table_args__ = (Index("ix_policy_tsv", "tsv", postgresql_using="gin"),)
    id: Mapped[str] = mapped_column(primary_key=True)  # e.g. returns#2
    doc_title: Mapped[str]
    heading: Mapped[str]
    body: Mapped[str]
    embedding: Mapped[Any] = mapped_column(Vector())
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', doc_title || ' ' || heading || ' ' || body)", persisted=True),
    )


class UsageLog(Base):
    """What each network address has started lately. Kept apart from visitor data, so a reset can't clear it."""

    __tablename__ = "usage_log"
    __table_args__ = (Index("ix_usage_recent", "ip_hash", "kind", "at"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ip_hash: Mapped[str]
    kind: Mapped[str]  # visitor|run|reset
    at: Mapped[datetime] = mapped_column(server_default=func.now())


class DailySpend(Base):
    __tablename__ = "daily_spend"
    day: Mapped[date] = mapped_column(primary_key=True)
    spent_usd: Mapped[float] = mapped_column(Numeric(12, 6, asdecimal=False), default=0)
    reserved_usd: Mapped[float] = mapped_column(Numeric(12, 6, asdecimal=False), default=0)
