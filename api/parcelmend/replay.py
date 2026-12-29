"""Recordings of real runs, shown when the live demo can't run.

    python -m parcelmend.replay

plays the five scenarios through the configured engine and saves every event with its
timing. Nothing in a recording is written by hand.
"""

import asyncio
import json
import uuid
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select

from . import db, rag
from .llm import get_provider
from .models import Approval, Resolution, Run, RunEvent, Session, Ticket
from .runs import runner
from .seed import SCENARIOS, seed_store

FOLDER = Path(__file__).parent / "replays"


@lru_cache
def load(scenario: str) -> dict[str, Any] | None:
    path = FOLDER / f"{scenario}.json"
    if not path.exists():
        return None
    found: dict[str, Any] = json.loads(path.read_text())
    return found


async def record(scenario: dict[str, str]) -> dict[str, Any]:
    from .main import event_public

    sid, today = uuid.uuid4(), datetime.now(UTC).date()
    async with db.tx() as s:
        s.add(Session(id=sid, as_of=today, ip_hash="recording"))
        await s.flush()
        await seed_store(s, sid, today)
        run = Run(id=uuid.uuid4(), session_id=sid, customer_id=scenario["customer_id"], scenario=scenario["id"],
                  message=scenario["message"], engine=get_provider().label)  # fmt: skip
        s.add(run)
        await s.flush()
        s.add(Ticket(run_id=run.id, session_id=sid))
    await runner.execute(run.id)
    async with db.tx() as s:
        request = await s.scalar(select(Approval).filter_by(run_id=run.id, status="pending"))
    if request:
        await runner.decide(sid, request.id, approve=True, note="Approved during recording")
        await runner.idle()
    async with db.tx() as s:
        done = await s.get_one(Run, run.id)
        if done.status not in ("resolved", "escalated"):
            raise RuntimeError(f"{scenario['id']} ended as {done.status}, not saving it")
        events = list(await s.scalars(select(RunEvent).filter_by(run_id=run.id).order_by(RunEvent.seq)))
        out = {
            "scenario": scenario["id"], "engine": done.engine, "uses_ai": get_provider().uses_ai,
            "recorded_at": done.created_at.isoformat(), "active_ms": done.active_ms, "cost_usd": done.cost_usd,
            "events": [event_public(e) for e in events],
        }  # fmt: skip
        await s.execute(delete(Resolution).where(Resolution.session_id == sid))
        await s.execute(delete(Session).where(Session.id == sid))
    return out


async def main() -> None:
    await rag.index_policies()
    await runner.open()
    FOLDER.mkdir(exist_ok=True)
    try:
        for scenario in SCENARIOS:
            recording = await record(scenario)
            (FOLDER / f"{scenario['id']}.json").write_text(json.dumps(recording, indent=1) + "\n")
            print(f"{scenario['id']}: {len(recording['events'])} events with {recording['engine']}")
    finally:
        await runner.close()
        await db.dispose()


if __name__ == "__main__":
    asyncio.run(main())
