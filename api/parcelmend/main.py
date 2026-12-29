"""HTTP API. Visitors are anonymous: a random session cookie is the only identity, and it scopes every query."""

import asyncio
import hashlib
import hmac
import json
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, text
from sse_starlette import EventSourceResponse, ServerSentEvent

from . import db, rag, replay
from .budget import spent_today
from .config import get_settings
from .llm import get_provider
from .models import Approval, Customer, Order, OrderItem, Run, RunEvent, Session, Ticket
from .runs import AlreadyDecided, runner
from .seed import SCENARIOS, STORE_NAME, seed_store, wipe_store

log = logging.getLogger("parcelmend")
COOKIE = "pm_session"
FINAL = {"reply", "escalation", "error"}
RESULTS = Path(__file__).parent / "evals" / "results"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await rag.index_policies()
    get_provider()  # fail at start-up, not on the first visitor, if the model is misconfigured
    await runner.open()
    if n := await runner.recover():
        log.warning("resumed %d interrupted runs", n)
    cleaner = asyncio.create_task(_clean_up())
    yield
    cleaner.cancel()
    await runner.close()
    await db.dispose()


app = FastAPI(title="Parcelmend", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)


async def _clean_up() -> None:
    """Delete old visitor shops every hour, with their saved graph state."""
    while True:
        try:
            await purge_sessions(datetime.now(UTC) - timedelta(hours=get_settings().session_ttl_hours))
        except Exception:
            log.exception("clean-up failed")
        await asyncio.sleep(3600)


async def purge_sessions(before: datetime) -> int:
    async with db.tx() as s:
        old = list(await s.scalars(select(Session.id).where(Session.created_at < before).limit(500)))
        for sid in old:
            await _forget_runs(s, sid)
            await wipe_store(s, sid)
        await s.execute(delete(Session).where(Session.id.in_(old)))
    return len(old)


async def _forget_runs(s: Any, sid: uuid.UUID) -> None:
    threads = [str(r) for r in await s.scalars(select(Run.id).where(Run.session_id == sid))]
    for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
        await s.execute(text(f"DELETE FROM {table} WHERE thread_id = ANY(:t)"), {"t": threads})  # noqa: S608


def client_ip_hash(request: Request) -> str:
    """Rate-limit key. Reads X-Forwarded-For from the right, where our own proxies write it."""
    s = get_settings()
    chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    ip = request.client.host if request.client else "unknown"
    if chain and s.trusted_proxy_hops:
        ip = chain[-min(s.trusted_proxy_hops, len(chain))]
    return hmac.new(s.ip_hash_salt.encode(), ip.encode(), hashlib.sha256).hexdigest()[:32]


async def _recent(model: type[Run] | type[Session], ip: str) -> int:
    since = datetime.now(UTC) - timedelta(hours=1)
    async with db.tx() as s:
        n = await s.scalar(select(func.count()).select_from(model).where(model.ip_hash == ip, model.created_at > since))
    return n or 0


async def visitor(
    request: Request, response: Response, pm_session: Annotated[str | None, Cookie()] = None
) -> uuid.UUID:
    """The visitor's session, created with its own copy of the shop on first contact."""
    s = get_settings()
    try:
        sid = uuid.UUID(pm_session) if pm_session else None
    except ValueError:
        sid = None
    async with db.tx() as d:
        if sid is not None and await d.scalar(select(Session.id).where(Session.id == sid)):
            return sid
    ip = client_ip_hash(request)
    if await _recent(Session, ip) >= s.sessions_per_hour_ip:
        raise HTTPException(429, "Too many new visitors from this network. Please try again later.")
    sid = uuid.uuid4()
    async with db.tx() as d:
        today = datetime.now(UTC).date()
        d.add(Session(id=sid, as_of=today, ip_hash=ip))
        await d.flush()
        await seed_store(d, sid, today)
    response.set_cookie(COOKIE, str(sid), httponly=True, samesite="lax", secure=s.cookie_secure,
                        max_age=s.session_ttl_hours * 3600, path="/")  # fmt: skip
    return sid


Visitor = Annotated[uuid.UUID, Depends(visitor)]


@app.get("/api/health")
async def health() -> dict[str, str]:
    async with db.tx() as s:
        await s.execute(text("select 1"))
    return {"status": "ok"}


@app.get("/api/status")
async def status() -> dict[str, Any]:
    s, p = get_settings(), get_provider()
    spent = await spent_today()
    return {
        "store": STORE_NAME,
        "engine": p.label,
        "uses_ai": p.uses_ai,
        "live": not p.uses_ai or spent < s.daily_cap_usd,
        "spent_today_usd": round(spent, 4),
        "daily_cap_usd": s.daily_cap_usd,
        "refund_limit_cents": s.refund_auto_limit_cents,
        "max_message_chars": s.max_message_chars,
    }


@app.get("/api/shop")
async def shop(sid: Visitor) -> dict[str, Any]:
    async with db.tx() as s:
        customers = list(await s.scalars(select(Customer).filter_by(session_id=sid).order_by(Customer.name)))
        orders = list(await s.scalars(select(Order).filter_by(session_id=sid).order_by(Order.order_no)))
        items = list(await s.scalars(select(OrderItem).filter_by(session_id=sid)))
        waiting = await s.scalar(select(func.count()).select_from(Approval).filter_by(session_id=sid, status="pending"))
    return {
        "scenarios": SCENARIOS,
        "waiting_approvals": waiting,
        "customers": [
            {"id": c.id, "name": c.name,
             "orders": [{"order_no": o.order_no, "status": o.status,
                         "items": [i.name for i in items if i.order_no == o.order_no]}
                        for o in orders if o.customer_id == c.id]}
            for c in customers
        ],
    }  # fmt: skip


@app.post("/api/shop/reset")
async def reset(sid: Visitor) -> dict[str, str]:
    async with db.tx() as s:
        session = await s.get_one(Session, sid, with_for_update=True)
        await _forget_runs(s, sid)
        await wipe_store(s, sid)
        session.as_of = datetime.now(UTC).date()
        await seed_store(s, sid, session.as_of)
    return {"status": "reset"}


class NewRun(BaseModel):
    scenario: str | None = None
    customer_id: str | None = None
    message: str | None = Field(default=None, max_length=10_000)

    @field_validator("message")
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        return v.replace("\x00", "").strip() if v else v


@app.post("/api/runs", status_code=201)
async def create_run(body: NewRun, request: Request, sid: Visitor) -> dict[str, Any]:
    s, provider = get_settings(), get_provider()
    scenario = next((x for x in SCENARIOS if x["id"] == body.scenario), None)
    if body.scenario and scenario is None:
        raise HTTPException(404, "Unknown scenario")
    message = scenario["message"] if scenario else (body.message or "")
    customer_id = scenario["customer_id"] if scenario else body.customer_id
    if len(message) < 3:
        raise HTTPException(422, "Please write a message first.")
    if len(message) > s.max_message_chars:
        raise HTTPException(422, f"Please keep the message under {s.max_message_chars} characters.")

    ip = client_ip_hash(request)
    if await _recent(Run, ip) >= s.runs_per_hour_ip:
        raise HTTPException(429, "You've reached the hourly limit for this demo. Please try again later.")
    out_of_budget = provider.uses_ai and await spent_today() >= s.daily_cap_usd
    if out_of_budget or runner.busy >= s.max_concurrent_runs:
        why = "Today's spending cap for this demo is used up." if out_of_budget else "The demo is busy right now."
        if scenario and replay.load(scenario["id"]):
            return {"mode": "replay", "scenario": scenario["id"], "why": why}
        raise HTTPException(503, f"{why} The five scenarios still work as recorded replays.")

    async with db.tx() as d:
        if await d.get(Customer, {"session_id": sid, "id": customer_id or ""}) is None:
            raise HTTPException(404, "Unknown customer")
        run = Run(id=uuid.uuid4(), session_id=sid, ip_hash=ip, customer_id=customer_id, message=message,
                  scenario=body.scenario, engine=provider.label)  # fmt: skip
        d.add(run)
        await d.flush()
        d.add(Ticket(run_id=run.id, session_id=sid))
    runner.start(run.id)
    return {"mode": "live", "run_id": str(run.id)}


def _run_public(run: Run) -> dict[str, Any]:
    return {
        "id": str(run.id), "customer_id": run.customer_id, "scenario": run.scenario, "message": run.message,
        "engine": run.engine, "status": run.status, "outcome": run.outcome, "intent": run.intent,
        "urgency": run.urgency, "reply": run.reply, "citations": run.citations, "escalation": run.escalation,
        "steps": run.steps, "tokens_in": run.tokens_in, "tokens_out": run.tokens_out, "cost_usd": run.cost_usd,
        "active_ms": run.active_ms, "created_at": run.created_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }  # fmt: skip


def event_public(e: RunEvent) -> dict[str, Any]:
    return {"seq": e.seq, "at": e.at.isoformat(), "kind": e.kind, "title": e.title, "detail": e.detail,
            "tone": e.tone, "data": e.data, "latency_ms": e.latency_ms, "cost_usd": e.cost_usd}  # fmt: skip


async def _owned_run(sid: uuid.UUID, run_id: uuid.UUID) -> Run:
    async with db.tx() as s:
        run = await s.scalar(select(Run).filter_by(id=run_id, session_id=sid))
    if run is None:
        raise HTTPException(404, "Run not found")
    return run


@app.get("/api/runs")
async def list_runs(sid: Visitor) -> list[dict[str, Any]]:
    async with db.tx() as s:
        runs = await s.scalars(select(Run).filter_by(session_id=sid).order_by(Run.created_at.desc()).limit(100))
        return [_run_public(r) for r in runs]


@app.get("/api/runs/{run_id}")
async def get_run(run_id: uuid.UUID, sid: Visitor) -> dict[str, Any]:
    run = await _owned_run(sid, run_id)
    async with db.tx() as s:
        events = list(await s.scalars(select(RunEvent).filter_by(run_id=run_id).order_by(RunEvent.seq)))
    return _run_public(run) | {"events": [event_public(e) for e in events]}


@app.get("/api/runs/{run_id}/events")
async def stream_events(
    run_id: uuid.UUID, request: Request, sid: Visitor, last_event_id: Annotated[int, Header()] = 0
) -> EventSourceResponse:
    """Server-sent events, read from the database. A dropped connection resumes from Last-Event-ID,
    and the run itself never depends on anyone watching."""
    await _owned_run(sid, run_id)

    async def feed() -> AsyncIterator[ServerSentEvent]:
        seen = last_event_id
        while not await request.is_disconnected():
            async with db.tx() as s:
                events = list(
                    await s.scalars(
                        select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.seq > seen).order_by(RunEvent.seq)
                    )
                )
                alive = await s.scalar(select(Run.id).filter_by(id=run_id))
            for e in events:
                seen = e.seq
                yield ServerSentEvent(json.dumps(event_public(e)), id=str(e.seq), event="step")
            if alive is None or (events and events[-1].kind in FINAL):
                yield ServerSentEvent("{}", event="end")
                return
            await asyncio.sleep(0.2)

    return EventSourceResponse(feed(), ping=15, headers={"X-Accel-Buffering": "no"})


@app.get("/api/approvals")
async def list_approvals(sid: Visitor) -> list[dict[str, Any]]:
    async with db.tx() as s:
        rows = await s.execute(
            select(Approval, Run, Customer.name)
            .join(Run, Run.id == Approval.run_id)
            .join(Customer, (Customer.session_id == Run.session_id) & (Customer.id == Run.customer_id))
            .where(Approval.session_id == sid)
            .order_by(Approval.created_at.desc())
        )
        return [
            {
                "id": str(a.id), "run_id": str(a.run_id), "kind": a.kind, "order_no": a.order_no,
                "amount_cents": a.amount_cents, "why": a.why, "evidence": a.evidence, "draft": a.draft,
                "status": a.status, "decided_amount_cents": a.decided_amount_cents, "note": a.note,
                "created_at": a.created_at.isoformat(), "customer": name, "message": run.message,
                "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            }
            for a, run, name in rows
        ]  # fmt: skip


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    amount_cents: int | None = Field(default=None, ge=1)
    reply: str | None = Field(default=None, max_length=3000)
    note: str = Field(default="", max_length=500)


@app.post("/api/approvals/{approval_id}")
async def decide(approval_id: uuid.UUID, body: Decision, sid: Visitor) -> dict[str, str]:
    try:
        run_id = await runner.decide(
            sid, approval_id, approve=body.decision == "approve", amount_cents=body.amount_cents,
            reply=body.reply, note=body.note,
        )  # fmt: skip
    except LookupError:
        raise HTTPException(404, "Approval not found") from None
    except AlreadyDecided:
        raise HTTPException(409, "This was already decided") from None
    return {"run_id": str(run_id)}


@app.get("/api/replays/{scenario}")
async def get_replay(scenario: str) -> dict[str, Any]:
    if scenario not in {x["id"] for x in SCENARIOS} or (found := replay.load(scenario)) is None:
        raise HTTPException(404, "No recording for this scenario")
    return found


@app.get("/api/results")
async def results() -> list[dict[str, Any]]:
    """Saved evaluation reports. AI engines come first, then the baseline, then the hostile test."""
    reports = [json.loads(p.read_text()) for p in RESULTS.glob("*.json")]
    return sorted(reports, key=lambda r: (not r["uses_ai"], "Hostile" in r["engine"], r["engine"]))
