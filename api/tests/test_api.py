import asyncio
import json

import httpx
import pytest
import uvicorn
from sqlalchemy import func, select, text, update

from parcelmend import budget, export, main, replay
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
    settings.sessions_per_hour_ip = settings.runs_per_hour_ip = 1000
    settings.proxy_secret = "test-secret"
    clients = []

    def new(ip="203.0.113.5"):
        c = httpx.AsyncClient(
            base_url=app,
            trust_env=False,
            timeout=20,
            headers={"x-parcelmend-proxy": "test-secret", "x-parcelmend-ip": ip},
        )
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
        ("injection", "declined"),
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


async def test_requests_that_skip_the_web_tier_are_refused(app, visit):
    """Otherwise a visitor could call the API directly and claim any address."""
    visit()
    async with httpx.AsyncClient(base_url=app, trust_env=False) as direct:
        assert (await direct.get("/api/shop", headers={"x-parcelmend-ip": "6.6.6.6"})).status_code == 403
        assert (await direct.get("/api/health")).status_code == 200


async def test_reset_does_not_clear_the_run_limit(visit, settings):
    """Found in review: the limit used to count runs, and a reset deletes them."""
    settings.runs_per_hour_ip = 2
    c = visit("198.51.100.7")
    for _ in range(2):
        await start(c, scenario="injection")
        await c.post("/api/shop/reset")
    r = await c.post("/api/runs", json={"scenario": "injection"}, headers={"x-forwarded-for": "1.2.3.4"})
    assert r.status_code == 429


async def test_limits_hold_when_requests_arrive_together(visit, settings):
    settings.sessions_per_hour_ip = 5
    c = visit("198.51.100.99")
    codes = [
        r.status_code for r in await asyncio.gather(*(c.get("/api/shop", headers={"cookie": ""}) for _ in range(25)))
    ]
    assert codes.count(200) == 5 and codes.count(429) == 20


async def test_concurrent_starts_respect_the_run_slots(visit, settings, monkeypatch):
    settings.max_concurrent_runs, settings.max_active_per_visitor = 3, 100

    async def slow(*a, **k):
        await asyncio.sleep(1)

    monkeypatch.setattr(main.runner, "execute", slow)
    c = visit("198.51.100.44")
    await c.get("/api/shop")
    replies = await asyncio.gather(
        *(c.post("/api/runs", json={"customer_id": "maya", "message": "hello there"}) for _ in range(15))
    )
    assert [r.status_code for r in replies].count(201) == 3
    await main.runner.idle()


async def test_one_visitor_cannot_fill_every_slot(visit, monkeypatch):
    async def slow(*a, **k):
        await asyncio.sleep(1)

    monkeypatch.setattr(main.runner, "execute", slow)
    greedy, other = visit("198.51.100.45"), visit("198.51.100.46")
    await greedy.get("/api/shop")
    replies = await asyncio.gather(*(greedy.post("/api/runs", json={"scenario": "late"}) for _ in range(8)))
    assert [r.status_code for r in replies].count(201) == 2
    assert (await other.post("/api/runs", json={"scenario": "late"})).json()["mode"] == "live"
    await main.runner.idle()


async def test_characters_the_database_cannot_store_are_dropped(visit):
    c = visit()
    run_id = await start(c, scenario="over_limit")
    await asyncio.wait_for(watch(c, run_id), 20)
    [a] = (await c.get("/api/approvals")).json()
    r = await c.post(
        f"/api/approvals/{a['id']}",
        content=b'{"decision": "reject", "note": "no\\u0000 \\ud83d thanks"}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 200


async def test_large_bodies_are_cut_off(visit):
    c = visit()
    assert (await c.post("/api/runs", content=b"x" * 40_000)).status_code == 413

    async def chunks():
        for _ in range(50):
            yield b"x" * 1000

    assert (await c.post("/api/runs", content=chunks())).status_code == 413


async def test_stream_ends_when_reconnecting_after_the_last_event(visit):
    c = visit()
    run_id = await start(c, scenario="late")
    events = await asyncio.wait_for(watch(c, run_id), 20)
    assert await asyncio.wait_for(watch(c, run_id, since=events[-1]["seq"]), 5) == []


async def test_open_streams_are_limited_and_released(visit, monkeypatch):
    monkeypatch.setattr(main, "MAX_STREAMS_PER_VISITOR", 1)
    c = visit()
    run_id = await start(c, scenario="over_limit")
    async with c.stream("GET", f"/api/runs/{run_id}/events") as r:
        lines = r.aiter_lines()  # keep a reference, or the connection closes at once
        await anext(lines)
        assert (await c.get(f"/api/runs/{run_id}/events")).status_code == 429
    async with asyncio.timeout(5):
        while main.open_streams:  # noqa: ASYNC110
            await asyncio.sleep(0.05)


async def test_reset_while_a_run_is_working_leaves_nothing_behind(visit):
    from datetime import UTC, datetime, timedelta

    c = visit()
    for _ in range(4):
        run_id = await start(c, scenario="late")
        assert (await c.post("/api/shop/reset")).status_code == 200
        assert (await c.get(f"/api/runs/{run_id}")).status_code == 404
    await main.runner.idle()
    await main.purge_sessions(datetime.now(UTC) - timedelta(days=30))
    async with tx() as s:
        orphans = await s.scalar(
            text("SELECT count(*) FROM checkpoints WHERE thread_id NOT IN (SELECT id::text FROM runs)")
        )
    assert orphans == 0
    assert await start(c, scenario="late")  # and the shop still works


async def test_spent_cap_serves_a_labelled_replay(visit, settings, monkeypatch):
    class Paid:
        label, uses_ai = "some-model", True

    monkeypatch.setattr(main, "get_provider", lambda: Paid())
    settings.daily_cap_usd, settings.run_cap_usd = await budget.spent_today() + 0.01, 0.05  # nearly, not quite, spent
    c = visit()
    r = (await c.post("/api/runs", json={"scenario": "late"})).json()
    assert r["mode"] == "replay" and "cap" in r["why"]
    recording = replay.load("late")
    assert recording["engine"] and recording["recorded_at"] and recording["events"][-1]["kind"] == "reply"
    assert (await c.post("/api/runs", json={"customer_id": "maya", "message": "hello there"})).status_code == 503
    assert (await c.get("/api/status")).json()["live"] is False


def test_the_website_carries_current_copies_of_its_data():
    """If this fails, run: python -m parcelmend.export"""
    for name, content in export.files().items():
        assert json.loads((export.SITE_DATA / name).read_text()) == json.loads(json.dumps(content)), name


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


async def test_an_idle_server_leaves_the_database_alone(app, monkeypatch):
    """Found in review: constant small queries would use up a free database's monthly allowance."""

    def untouched(*a, **k):
        raise AssertionError("the database was used")

    async with httpx.AsyncClient(base_url=app, trust_env=False) as host:
        monkeypatch.setattr(main.db, "tx", untouched)
        assert (await host.get("/api/health")).status_code == 200


async def test_a_paused_stream_ends_and_a_new_one_carries_on(visit, monkeypatch):
    monkeypatch.setattr(main, "MAX_WAIT_STREAM_S", 0)
    c = visit()
    run_id = await start(c, scenario="over_limit")
    events = await asyncio.wait_for(watch(c, run_id), 20)
    async with c.stream("GET", f"/api/runs/{run_id}/events", headers={"last-event-id": str(events[-1]["seq"])}) as r:
        assert "event: end" in [line async for line in r.aiter_lines()]
    [a] = (await c.get("/api/approvals")).json()
    await c.post(f"/api/approvals/{a['id']}", json={"decision": "approve"})
    rest = await asyncio.wait_for(watch(c, run_id, since=events[-1]["seq"]), 20)
    assert rest[-1]["kind"] == "reply"
