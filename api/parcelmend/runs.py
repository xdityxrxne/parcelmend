"""Runs the graph, records its events and brings interrupted work back to life."""

import asyncio
import logging
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from psycopg import AsyncConnection as PgConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine

from .agent.graph import CapReached, ModelError, State, build, initial_state
from .config import get_settings
from .db import tx
from .llm.base import QuotaUsedUp, Usage
from .models import Approval, Run, RunEvent, Ticket

log = logging.getLogger(__name__)
RUN_TIMEOUT_S = 180


class AlreadyDecided(Exception):
    pass


class Runner:
    """Owns the compiled graph and the background tasks of this process."""

    def __init__(self) -> None:
        self._pool: AsyncConnectionPool[PgConnection[DictRow]] | None = None
        self._graph: CompiledStateGraph[State] | None = None
        self._tasks: dict[asyncio.Task[None], tuple[uuid.UUID, bool]] = {}  # task -> run, is it a resume
        self._callbacks: list[Any] = []
        self._reserved = 0
        self._slots: asyncio.Semaphore | None = None
        self._locks: AsyncEngine | None = None  # separate pool, so waiting runs can't starve web requests

    async def open(self) -> None:
        s = get_settings()
        self._pool = AsyncConnectionPool(
            s.database_url, min_size=1, max_size=s.max_concurrent_runs + 2, open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )  # fmt: skip
        await self._pool.open()
        self._slots = asyncio.Semaphore(s.max_concurrent_runs)
        self._locks = create_async_engine(
            s.sqlalchemy_url, pool_size=s.max_concurrent_runs, max_overflow=0, pool_pre_ping=True
        )
        saver = AsyncPostgresSaver(self._pool)
        await saver.setup()
        self._graph = build().compile(checkpointer=saver)
        if s.langfuse_public_key and s.langfuse_secret_key:
            from langfuse.langchain import CallbackHandler

            self._callbacks = [CallbackHandler()]

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._pool:
            await self._pool.close()
        if self._locks:
            await self._locks.dispose()

    async def idle(self) -> None:
        """Wait until every background run has finished or paused."""
        while self._tasks:
            await asyncio.gather(*self._tasks)

    @property
    def busy(self) -> int:
        """New tickets being worked on. Resumed ones queue behind them and don't close the door to visitors."""
        return sum(not resume for _, resume in self._tasks.values()) + self._reserved

    @contextmanager
    def reserve(self) -> Iterator[None]:
        """Hold a place while a run is being created, so parallel requests can't all see it as free."""
        self._reserved += 1
        try:
            yield
        finally:
            self._reserved -= 1

    def start(self, run_id: uuid.UUID, *, resume: bool = False) -> asyncio.Task[None]:
        task = asyncio.create_task(self.execute(run_id, resume=resume))
        self._tasks[task] = (run_id, resume)
        task.add_done_callback(lambda t: self._tasks.pop(t, None))
        return task

    async def execute(self, run_id: uuid.UUID, *, resume: bool = False) -> None:
        """Run until the graph ends or pauses. Whatever goes wrong, the run never stays "running" unattended."""
        assert self._slots is not None and self._locks is not None and self._pool is not None
        async with self._slots:  # extra runs queue here, holding no database connection
            try:
                async with self._locks.connect() as lock:
                    if not await self._acquire(lock, run_id, patient=resume):
                        return  # another worker has this run
                    try:
                        for attempts_left in (2, 1, 0):
                            if await self._execute(run_id, resume, may_retry=attempts_left > 0):
                                break
                            await asyncio.sleep(0.2)
                            await self._pool.check()  # replace every connection the database has dropped
                    finally:
                        # Losing this connection also releases the lock, and must not spoil a finished run
                        with suppress(DBAPIError):
                            await lock.execute(text("select pg_advisory_unlock(:k)"), {"k": run_id.int % 2**63})
                            await lock.commit()
            except Exception:
                log.exception("run %s could not be worked on", run_id)
                await self._fail(run_id, "internal", "Something went wrong on our side")

    @staticmethod
    async def _acquire(lock: AsyncConnection, run_id: uuid.UUID, *, patient: bool) -> bool:
        """An advisory lock keeps two workers off the same run. A visitor can approve in the instant
        before the graph has finished pausing, so a resume waits a little for the lock."""
        for _ in range(50 if patient else 1):
            got = await lock.scalar(text("select pg_try_advisory_lock(:k)"), {"k": run_id.int % 2**63})
            await lock.commit()
            if got:
                return True
            await asyncio.sleep(0.1)
        return False

    async def _execute(self, run_id: uuid.UUID, resume: bool, *, may_retry: bool) -> bool:
        """Returns False if the database connection was lost and the run should carry on from its last
        checkpoint. Repeating a step is safe, because everything with a side effect is idempotent."""
        assert self._graph is not None
        config: Any = {
            "configurable": {"thread_id": str(run_id)}, 
            "recursion_limit": 4 * get_settings().max_steps + 20, "callbacks": self._callbacks,
            "run_name": "parcelmend", "metadata": {"run_id": str(run_id)},
        }  # fmt: skip
        started = time.perf_counter()
        failure: tuple[str, str] | None = None
        lost = Usage()
        try:
            async with asyncio.timeout(RUN_TIMEOUT_S):
                snapshot = await self._graph.aget_state(config)
                graph_input: Any = None  # None means: carry on from the last checkpoint
                if snapshot.interrupts:
                    if not resume:
                        return True
                    graph_input = Command(resume=True)
                elif not snapshot.created_at:
                    graph_input = await initial_state(run_id)
                stream: Any = self._graph.astream(
                    graph_input, config, stream_mode="custom", version="v2", durability="sync"
                )
                async for part in stream:
                    await self._record(run_id, part["data"])
                    if delay := get_settings().step_delay_ms:
                        await asyncio.sleep(delay / 1000)
        except CapReached as e:
            lost = e.usage
            failure = (f"cap_{e.scope}", "The spending cap for this demo was reached")
        except (ModelError, TimeoutError) as e:
            log.warning("run %s: %s", run_id, e)
            lost = getattr(e, "usage", None) or Usage()
            quota = isinstance(e, QuotaUsedUp)
            failure = (
                "model_unavailable",
                "The model's daily allowance is used up" if quota else "The AI model is not available right now",
            )
        except (psycopg.OperationalError, DBAPIError):
            if may_retry:
                log.warning("run %s lost its database connection, continuing from the last checkpoint", run_id)
                return False
            log.exception("run %s failed", run_id)
            failure = ("internal", "Something went wrong on our side")
        except Exception:
            log.exception("run %s failed", run_id)
            failure = ("internal", "Something went wrong on our side")
        finally:
            with suppress(DBAPIError):
                await asyncio.shield(self._close_segment(run_id, started))
        if failure:
            await self._fail(run_id, *failure, lost)
        return True

    async def _record(self, run_id: uuid.UUID, e: dict[str, Any]) -> None:
        async with tx() as db:
            await self._add_event(db, run_id, e)

    @staticmethod
    async def _add_event(db: AsyncSession, run_id: uuid.UUID, e: dict[str, Any]) -> None:
        """Append to the run's log. Locking the run row keeps the numbering free of gaps and clashes."""
        run = await db.get(Run, run_id, with_for_update=True)
        if run is None:  # the visitor reset their shop
            return
        usage = e.get("usage") or {}
        seq = (await db.scalar(select(func.max(RunEvent.seq)).filter_by(run_id=run_id)) or 0) + 1
        db.add(RunEvent(
            run_id=run_id, seq=seq, at=datetime.now(UTC), kind=e["kind"], title=e["title"], detail=e["detail"],
            tone=e["tone"], data=e["data"] | ({"usage": usage} if usage else {}), latency_ms=e.get("latency_ms", 0),
            cost_usd=usage.get("cost_usd", 0),
        ))  # fmt: skip
        if usage:
            run.tokens_in += usage["tokens_in"]
            run.tokens_out += usage["tokens_out"]
            run.cost_usd += usage["cost_usd"]

    async def _close_segment(self, run_id: uuid.UUID, started: float) -> None:
        async with tx() as db:
            run = await db.get(Run, run_id, with_for_update=True)
            if run is None:  # the visitor reset their shop
                return
            run.active_ms += round((time.perf_counter() - started) * 1000)
            if run.status in ("resolved", "escalated"):
                run.finished_at = datetime.now(UTC)

    async def _fail(self, run_id: uuid.UUID, code: str, message: str, lost: Usage = Usage()) -> None:  # noqa: B008
        """Fail safe: the case goes to a person, and money already moved stays recorded."""
        async with tx() as db:
            run = await db.get(Run, run_id, with_for_update=True)
            if run is None or run.status != "running":  # reset by the visitor, or already finished
                return
            run.status, run.outcome, run.finished_at = "failed", "failed", datetime.now(UTC)
            run.escalation = {"why": message, "code": code}
            ticket = await db.get_one(Ticket, run_id)
            ticket.status, ticket.note = "escalated", message
            await self._add_event(db, run_id, {
                "kind": "error", "title": "Stopped safely and passed the case to a person", "detail": f"{message}.",
                "tone": "stop", "data": {"code": code},
                "usage": {"tokens_in": lost.tokens_in, "tokens_out": lost.tokens_out, "cost_usd": lost.cost_usd},
            })  # fmt: skip

    async def decide(
        self, session_id: uuid.UUID, approval_id: uuid.UUID, *, approve: bool, amount_cents: int | None = None,
        reply: str | None = None, note: str = "",
    ) -> uuid.UUID:  # fmt: skip
        """Record a person's decision once, then wake the run."""
        async with tx() as db:
            row = await db.scalar(select(Approval).filter_by(id=approval_id, session_id=session_id).with_for_update())
            if row is None:
                raise LookupError
            if row.status != "pending":
                raise AlreadyDecided
            row.status = "approved" if approve else "rejected"
            row.decided_at, row.note = datetime.now(UTC), note
            if approve and row.kind == "refund" and amount_cents is not None:
                row.decided_amount_cents = min(amount_cents, row.amount_cents or 0)
            if approve and row.kind == "reply" and reply:
                row.decided_reply = reply
            (await db.get_one(Run, row.run_id)).status = "running"
            (await db.get_one(Ticket, row.run_id)).status = "open"
            verb, run_id = "approved" if approve else "declined", row.run_id
            await self._add_event(db, run_id, {
                "kind": "approval", "title": f"You {verb} the {row.kind}", "detail": note,
                "tone": "good" if approve else "stop",
                "data": {"approval_id": str(approval_id), "amount_cents": row.decided_amount_cents},
            })  # fmt: skip
        self.start(run_id, resume=True)
        return run_id

    async def recover(self, older_than_s: float = 0) -> int:
        """Continue every run that nobody is working on. Paused runs keep waiting."""
        born_before = datetime.now(UTC) - timedelta(seconds=older_than_s)  # leaves just-created runs to their maker
        async with tx() as db:
            unfinished = list(
                await db.scalars(select(Run.id).where(Run.status == "running", Run.created_at <= born_before))
            )
        mine = {run_id for run_id, _ in self._tasks.values()}
        strays = [run_id for run_id in unfinished if run_id not in mine]
        for run_id in strays:
            self.start(run_id, resume=True)
        return len(strays)


runner = Runner()
