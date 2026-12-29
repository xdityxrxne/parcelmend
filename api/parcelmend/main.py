"""HTTP API. Visitors are anonymous: a random session cookie is the only identity, and it scopes every query."""

import asyncio
import hashlib
import hmac
import json
import logging
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, BeforeValidator, Field
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette import EventSourceResponse, ServerSentEvent
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import db, rag, replay
from .budget import spent_today, used_up
from .config import get_settings
from .llm import get_provider
from .models import Approval, Customer, Order, OrderItem, Run, RunEvent, Session, Ticket, UsageLog
from .runs import AlreadyDecided, runner
from .seed import SCENARIOS, STORE_NAME, seed_store, wipe_store

log = logging.getLogger("parcelmend")
COOKIE = "pm_session"
CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")
MAX_BODY_BYTES = 32_000
MAX_STREAMS_PER_VISITOR = 4
MAX_STREAMS_PER_ADDRESS = 30
MAX_STREAMS = 200
MAX_WAIT_STREAM_S = 300  # after this a paused run needs no stream: the page reconnects on a decision
QUIET_AFTER_S = 900
last_visit = time.monotonic()
STREAM_LIFETIME_S = 600  # the browser reconnects by itself and carries on where it was
open_streams: Counter[str] = Counter()  # by visitor and by address

RESULTS = Path(__file__).parent / "evals" / "results"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await rag.index_policies()
    get_provider()  # fail at start-up, not on the first visitor, if the model is misconfigured
    await runner.open()
    if n := await runner.recover():
        log.warning("resumed %d interrupted runs", n)
    chores = [asyncio.create_task(_clean_up()), asyncio.create_task(_pick_up_strays())]
    yield
    for chore in chores:
        chore.cancel()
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


async def _pick_up_strays() -> None:
    """Every minute, continue runs whose worker disappeared, for example during a rolling deploy.
    Without recent visitors there is nothing to find, so it leaves the database alone."""
    unfinished_business = False
    while True:
        await asyncio.sleep(60)
        if time.monotonic() - last_visit > QUIET_AFTER_S and not unfinished_business:
            continue
        try:
            await runner.recover(older_than_s=30)
            unfinished_business = False
        except Exception:
            unfinished_business = True  # the database is down, so keep trying even without visitors
            log.exception("could not look for interrupted runs")


async def purge_sessions(before: datetime) -> int:
    async with db.tx() as s:
        old = list(await s.scalars(select(Session.id).where(Session.created_at < before).limit(500)))
        for sid in old:
            await _forget_runs(s, sid)
            await wipe_store(s, sid)
        await s.execute(delete(Session).where(Session.id.in_(old)))
        # Usage counters, and saved graph state whose run was reset while it was still working
        await s.execute(delete(UsageLog).where(UsageLog.at < datetime.now(UTC) - timedelta(hours=2)))
        for table in CHECKPOINT_TABLES:
            await s.execute(text(f"DELETE FROM {table} WHERE thread_id NOT IN (SELECT id::text FROM runs)"))  # noqa: S608
    return len(old)


async def _forget_runs(s: Any, sid: uuid.UUID) -> None:
    threads = [str(r) for r in await s.scalars(select(Run.id).where(Run.session_id == sid))]
    for table in CHECKPOINT_TABLES:
        await s.execute(text(f"DELETE FROM {table} WHERE thread_id = ANY(:t)"), {"t": threads})  # noqa: S608


class Guard:
    """Outermost layer: refuses oversized bodies and requests that skipped the web tier."""

    def __init__(self, inner: ASGIApp) -> None:
        self.inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/api/health":
            return await self.inner(scope, receive, send)
        secret = get_settings().proxy_secret
        given = Headers(scope=scope).get("x-parcelmend-proxy", "")
        if secret and not hmac.compare_digest(given.encode(), secret.encode()):
            return await JSONResponse({"detail": "Please use the website."}, 403)(scope, receive, send)

        body = b""
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return
            body += message.get("body", b"")
            if len(body) > MAX_BODY_BYTES:
                return await JSONResponse({"detail": "That message is too long."}, 413)(scope, receive, send)
            if not message.get("more_body"):
                break
        sent = False

        async def replay_body() -> Message:
            nonlocal sent
            if sent:
                return await receive()  # only a disconnect can follow
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.inner(scope, replay_body, send)


app.add_middleware(Guard)


def client_ip_hash(request: Request) -> str:
    """Rate-limit key. The address header is believed only when the web tier proved itself (see Guard)."""
    s = get_settings()
    direct = request.client.host if request.client else "unknown"
    ip = request.headers.get("x-parcelmend-ip", direct) if s.proxy_secret else direct
    return hmac.new(s.ip_hash_salt.encode(), ip.encode(), hashlib.sha256).hexdigest()[:32]


async def _allow(d: AsyncSession, ip: str, kind: str, per_hour: int) -> None:
    """Count one use, or refuse. The lock makes counting and adding a single step for each address."""
    await d.execute(select(func.pg_advisory_xact_lock(int(ip[:15], 16))))
    since = datetime.now(UTC) - timedelta(hours=1)
    used = await d.scalar(
        select(func.count()).select_from(UsageLog).where(
            UsageLog.ip_hash == ip, UsageLog.kind == kind, UsageLog.at > since
        )
    )  # fmt: skip
    if (used or 0) >= per_hour:
        raise HTTPException(429, "You've reached the hourly limit for this demo. Please try again later.")
    d.add(UsageLog(ip_hash=ip, kind=kind))


async def visitor(
    request: Request, response: Response, pm_session: Annotated[str | None, Cookie()] = None
) -> uuid.UUID:
    """The visitor's session, created with its own copy of the shop on first contact."""
    global last_visit
    last_visit = time.monotonic()
    s = get_settings()
    try:
        sid = uuid.UUID(pm_session) if pm_session else None
    except ValueError:
        sid = None
    async with db.tx() as d:
        if sid is not None and await d.scalar(select(Session.id).where(Session.id == sid)):
            return sid
        await _allow(d, client_ip_hash(request), "visitor", s.sessions_per_hour_ip)
        sid = uuid.uuid4()
        today = datetime.now(UTC).date()
        d.add(Session(id=sid, as_of=today))
        await d.flush()
        await seed_store(d, sid, today)
    response.set_cookie(COOKIE, str(sid), httponly=True, samesite="lax", secure=s.cookie_secure,
                        max_age=s.session_ttl_hours * 3600, path="/")  # fmt: skip
    return sid


Visitor = Annotated[uuid.UUID, Depends(visitor)]


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Answers once start-up has finished, which includes reaching the database. It doesn't query the
    database again: hosts call this every few seconds, and that would keep a sleeping database awake."""
    return {"status": "ok"}


@app.get("/api/status")
async def status() -> dict[str, Any]:
    s, p = get_settings(), get_provider()
    spent = await spent_today()
    return {
        "store": STORE_NAME,
        "engine": p.label,
        "uses_ai": p.uses_ai,
        "live": not p.uses_ai or not await used_up(),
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
async def reset(sid: Visitor, request: Request) -> dict[str, str]:
    async with db.tx() as s:
        await _allow(s, client_ip_hash(request), "reset", get_settings().runs_per_hour_ip)
        session = await s.get_one(Session, sid, with_for_update=True)
        await _forget_runs(s, sid)
        await wipe_store(s, sid)
        session.as_of = datetime.now(UTC).date()
        await seed_store(s, sid, session.as_of)
    return {"status": "reset"}


def _storable(v: object) -> object:
    """Drop the few characters Postgres can't store: NUL and broken halves of emoji."""
    return v.encode("utf-8", "ignore").decode().replace("\x00", "").strip() if isinstance(v, str) else v


CleanText = Annotated[str, BeforeValidator(_storable)]


class NewRun(BaseModel):
    scenario: CleanText | None = None
    customer_id: CleanText | None = None
    message: CleanText | None = Field(default=None, max_length=10_000)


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

    out_of_budget = provider.uses_ai and await used_up()
    if out_of_budget or runner.busy >= s.max_concurrent_runs:
        why = "Today's spending cap for this demo is used up." if out_of_budget else "The demo is busy right now."
        if scenario and replay.load(scenario["id"]):
            return {"mode": "replay", "scenario": scenario["id"], "why": why}
        raise HTTPException(503, f"{why} The five scenarios still work as recorded replays.")

    with runner.reserve():
        async with db.tx() as d:
            if await d.get(Customer, {"session_id": sid, "id": customer_id or ""}) is None:
                raise HTTPException(404, "Unknown customer")
            await _allow(d, client_ip_hash(request), "run", s.runs_per_hour_ip)
            working = select(func.count()).select_from(Run).filter_by(session_id=sid, status="running")
            if (await d.scalar(working) or 0) >= s.max_active_per_visitor:
                raise HTTPException(429, "Let your last ticket finish first, then send the next one.")
            run = Run(id=uuid.uuid4(), session_id=sid, customer_id=customer_id, message=message,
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

    me, address = f"visitor {sid}", f"address {client_ip_hash(request)}"

    def full() -> bool:
        return (
            open_streams.get(me, 0) >= MAX_STREAMS_PER_VISITOR
            or open_streams.get(address, 0) >= MAX_STREAMS_PER_ADDRESS
            or open_streams.total() >= 2 * MAX_STREAMS  # each stream is counted twice
        )

    if full():
        raise HTTPException(429, "Too many open connections. Close other tabs of this demo and try again.")

    async def feed() -> AsyncIterator[ServerSentEvent]:
        seen, started = last_event_id, time.monotonic()
        if full():  # several arrived at the same moment
            return
        open_streams.update([me, address])
        try:
            while time.monotonic() - started < STREAM_LIFETIME_S and not await request.is_disconnected():
                async with db.tx() as s:
                    # finished_at is written after the last event, so nothing can be missed
                    run = await s.get(Run, run_id)
                    log_end = select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.seq > seen)
                    events = list(await s.scalars(log_end.order_by(RunEvent.seq)))
                    paused_at = None
                    if run and run.status == "waiting":  # counted from the pause, so reconnecting doesn't extend it
                        paused_at = await s.scalar(select(func.max(RunEvent.at)).filter_by(run_id=run_id))
                for e in events:
                    seen = e.seq
                    yield ServerSentEvent(json.dumps(event_public(e)), id=str(e.seq), event="step")
                abandoned = paused_at and (datetime.now(UTC) - paused_at).total_seconds() > MAX_WAIT_STREAM_S
                if run is None or abandoned or (run.finished_at and not events):
                    yield ServerSentEvent("{}", event="end")
                    return
                await asyncio.sleep(1.0 if run.status == "waiting" else 0.2)
        finally:
            for key in (me, address):
                open_streams[key] -= 1
                if open_streams[key] <= 0:
                    del open_streams[key]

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
    reply: CleanText | None = Field(default=None, max_length=3000)
    note: CleanText = Field(default="", max_length=500)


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
