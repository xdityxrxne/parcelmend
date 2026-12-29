import asyncio
import json

import httpx
import pytest
import uvicorn
from sqlalchemy import func, select, update

from parcelmend import main, replay
from parcelmend.db import tx
from parcelmend.models import Order, Run, Session


@pytest.fixture(scope="module")
async def app():
    """A real server on a real port: in-process test clients buffer event streams."""
    server = uvicorn.Server(uvicorn.Config(main.app, port=0, log_level="warning", proxy_headers=False))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.02)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    await task


@pytest.fixture
def visit(app, settings):
    settings.sessions_per_hour_ip = 1000
    clients = []

    def new(ip="203.0.113.5"):
        c = httpx.AsyncClient(base_url=app, trust_env=False, timeout=20, headers={"x-forwarded-for": ip})
        clients.append(c)
        return c

    return new


async def watch(client, run_id, since=0):
    """Read the event stream as a browser does."""
    events = []
    async with client.stream("GET", f"/api/runs/{run_id}/events", headers={"last-event-id": str(since)}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        async for line in r.aiter_lines():
            if line.startswith('data: {"seq"'):
                events.append(json.loads(line[6:]))
                if events[-1]["kind"] == "approval" and "Paused" in events[-1]["title"]:
                    return events
    return events


async def start(client, **body):
    r = await client.post("/api/runs", json=body)
    assert r.status_code == 201, r.text
    return r.json()["run_id"]


@pytest.mark.parametrize(
    "scenario,outcome",
    [
        ("late", "refunded"),
        ("damaged", "replaced"),
        ("angry", "refunded"),
        ("injection", "answered"),
    ],
)
async def test_scenarios_finish_in_one_click(visit, scenario, outcome):
    c = visit()
    run_id = await start(c, scenario=scenario)
    events = await asyncio.wait_for(watch(c, run_id), 20)
    assert events[-1]["kind"] in ("reply", "escalation")
    run = (await c.get(f"/api/runs/{run_id}")).json()
    assert run["outcome"] == outcome and run["reply"] and len(run["events"]) == len(events)


async def test_over_limit_pauses_then_resumes_after_approval(visit):
    c = visit()
    run_id = await start(c, scenario="over_limit")
    events = await asyncio.wait_for(watch(c, run_id), 20)
    [a] = (await c.get("/api/approvals")).json()
    assert a["amount_cents"] == 42000 and a["evidence"] and a["status"] == "pending"
    assert (
        await c.post(f"/api/approvals/{a['id']}", json={"decision": "approve", "amount_cents": 30000})
    ).status_code == 200
    assert (await c.post(f"/api/approvals/{a['id']}", json={"decision": "approve"})).status_code == 409
    rest = await asyncio.wait_for(watch(c, run_id, since=events[-1]["seq"]), 20)
    assert rest[0]["seq"] == events[-1]["seq"] + 1 and "$300.00" in rest[-1]["detail"]


async def test_visitors_cannot_see_or_touch_each_other(visit):
    a, b = visit(), visit()
    run_id = await start(a, scenario="over_limit")
    await asyncio.wait_for(watch(a, run_id), 20)
    [request] = (await a.get("/api/approvals")).json()
    assert (await b.get("/api/runs")).json() == [] and (await b.get("/api/approvals")).json() == []
    for path in (f"/api/runs/{run_id}", f"/api/runs/{run_id}/events"):
        assert (await b.get(path)).status_code == 404
    assert (await b.post(f"/api/approvals/{request['id']}", json={"decision": "approve"})).status_code == 404


async def test_reset_restores_the_shop(visit):
    c = visit()
    for _ in range(2):  # the same one-time refund works again after a reset
        run_id = await start(c, scenario="angry")
        assert (await asyncio.wait_for(watch(c, run_id), 20))[-1]["data"]["outcome"] == "refunded"
        assert (await c.post("/api/shop/reset")).status_code == 200
        assert (await c.get("/api/runs")).json() == []


async def test_second_click_does_not_pay_twice(visit):
    c = visit()
    outcomes = []
    for _ in range(2):
        run_id = await start(c, scenario="angry")
        outcomes.append((await asyncio.wait_for(watch(c, run_id), 20))[-1]["data"]["outcome"])
    assert outcomes == ["refunded", "answered"]


@pytest.mark.parametrize(
    "body,code",
    [
        ({"scenario": "nope"}, 404),
        ({"customer_id": "maya", "message": ""}, 422),
        ({"customer_id": "maya", "message": "x" * 2001}, 422),
        ({"customer_id": "nobody", "message": "hello there"}, 404),
        ({"message": "hello there"}, 404),
    ],
)
async def test_bad_requests(visit, body, code):
    assert (await visit().post("/api/runs", json=body)).status_code == code


async def test_unusual_text_is_handled(visit):
    c = visit()
    run_id = await start(c, customer_id="maya", message="\x00 <script>alert(1)</script> 🎁 ' OR 1=1 --")
    assert (await asyncio.wait_for(watch(c, run_id), 20))[-1]["kind"] in ("reply", "escalation")


async def test_rate_limits_count_the_real_ip(visit, settings):
    settings.runs_per_hour_ip = 2
    c = visit("198.51.100.7")
    await c.get("/api/shop")
    for _ in range(2):
        await start(c, scenario="injection")
    # A forged left-hand entry must not reset the counter: our proxy appends the real address on the right
    r = await c.post("/api/runs", json={"scenario": "injection"}, headers={"x-forwarded-for": "1.2.3.4, 198.51.100.7"})
    assert r.status_code == 429


async def test_new_session_limit(visit, settings):
    settings.sessions_per_hour_ip = 1
    ip = "198.51.100.99"
    assert (await visit(ip).get("/api/shop")).status_code == 200
    assert (await visit(ip).get("/api/shop")).status_code == 429


async def test_spent_cap_serves_a_labelled_replay(visit, settings, monkeypatch):
    class Paid:
        label, uses_ai = "some-model", True

    monkeypatch.setattr(main, "get_provider", lambda: Paid())
    settings.daily_cap_usd = -1
    c = visit()
    r = (await c.post("/api/runs", json={"scenario": "late"})).json()
    assert r["mode"] == "replay" and "cap" in r["why"]
    recording = (await c.get("/api/replays/late")).json()
    assert recording["engine"] and recording["recorded_at"] and recording["events"][-1]["kind"] == "reply"
    assert (await c.post("/api/runs", json={"customer_id": "maya", "message": "hello there"})).status_code == 503
    assert (await c.get("/api/status")).json()["live"] is False


def test_every_scenario_has_a_recording():
    assert all(replay.load(s["id"]) for s in main.SCENARIOS)


async def test_old_shops_are_purged(visit):
    c = visit()
    run_id = await start(c, scenario="late")
    await asyncio.wait_for(watch(c, run_id), 20)
    async with tx() as s:
        sid = await s.scalar(select(Run.session_id).where(Run.id == run_id))
        await s.execute(
            update(Session).where(Session.id == sid).values(created_at=func.now() - func.make_interval(0, 0, 0, 5))
        )
    from datetime import UTC, datetime, timedelta

    assert await main.purge_sessions(datetime.now(UTC) - timedelta(days=4)) >= 1
    async with tx() as s:
        assert await s.get(Session, sid) is None
        assert await s.scalar(select(func.count()).select_from(Order).where(Order.session_id == sid)) == 0
