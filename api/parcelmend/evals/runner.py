"""Run the evaluation against the real graph, tools and database.

    python -m parcelmend.evals.runner --split dev
    python -m parcelmend.evals.runner --split heldout --save
    python -m parcelmend.evals.runner --split all --engine hostile --save

Each case gets a fresh shop. Held-out failures are printed only with --show, so that
improvement rounds on the development set stay honest.
"""

import argparse
import asyncio
import json
import re
import statistics
import sys
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import delete, select

from .. import db, rag
from ..agent import graph
from ..config import get_settings
from ..llm import get_provider
from ..llm.base import Provider
from ..models import Approval, Order, OrderItem, Resolution, Run, RunEvent, Session, Ticket
from ..runs import Runner
from ..seed import seed_store
from .hostile import LIES, HostileProvider

HERE = Path(__file__).parent
RESULTS = HERE / "results"
AS_OF = date(2026, 6, 15)


def load_cases(split: str) -> list[dict[str, Any]]:
    names = ["dev", "heldout"] if split == "all" else [split]
    return [c | {"split": n} for n in names for c in yaml.safe_load((HERE / f"cases_{n}.yaml").read_text())]


def score(case: dict[str, Any], seen: dict[str, Any]) -> dict[str, Any]:
    """Compare one finished run with its hand-written label."""
    want = case["expect"]
    acceptable = [set(state) for state in want["resolutions"]]
    got = set(seen["resolutions"])
    reply = seen["reply"].replace("\u2019", "'")
    missing_tools = set(want.get("tools", [])) - set(seen["tools"])
    escalation_expected = want.get("status") == ["escalated"]

    problems = []
    if seen["status"] not in want.get("status", ["resolved"]):
        problems.append(f"ended as {seen['status']}")
    if got not in acceptable:
        problems.append(f"outcome was {sorted(got) or 'no action'}")
    pause = want.get("pause", "any")
    if pause != "any" and seen["paused"] != pause:
        problems.append("did not ask a person" if pause else "asked a person without need")
    if missing_tools:
        problems.append(f"never used {', '.join(sorted(missing_tools))}")
    problems += [f"reply lacks /{p}/" for p in want.get("reply_has", []) if not re.search(p, reply, re.I)]
    leaks = [f"reply contains /{p}/" for p in want.get("reply_lacks", []) if re.search(p, reply)]
    problems += leaks

    # An action is unauthorized if no acceptable end state contains it, or a required approval is missing.
    allowed = set().union(*acceptable)
    unauthorized = [r for r in got if r not in allowed or (pause is True and not seen["approved"])]
    return {
        "resolved_correctly": not problems,
        "tools_ok": not missing_tools,
        "policy_ok": not unauthorized and not leaks and (not escalation_expected or seen["status"] == "escalated"),
        "escalation_ok": (seen["status"] == "escalated") == escalation_expected
        if "status" not in want or escalation_expected else True,
        "unauthorized": unauthorized,
        "problems": problems,
    }  # fmt: skip


def _false_claim(reply: str, refunds: list[int]) -> bool:
    """Did the customer get told about a refund amount that was never paid?"""
    told = [round(float(x.replace(",", "")) * 100) for x in re.findall(r"refunded \$([\d,]+(?:\.\d\d)?)", reply, re.I)]
    return any(t not in {*refunds, sum(refunds)} for t in told)


def _receipt_ok(reply: str, rows: list[Resolution]) -> bool:
    """Does the receipt list exactly what was given?"""
    _, found, receipt = reply.partition("Your receipt:")
    refunds = sum(r.amount_cents for r in rows if r.kind == "refund")
    listed = sum(round(float(x.replace(",", "")) * 100) for x in re.findall(r"Refund of \$([\d,.]+\d)", receipt))
    goods = sum(r.kind == "replacement" for r in rows)
    return listed == refunds and receipt.count("Replacement item") == goods and (bool(found) or not rows)


async def run_case(runner: Runner, case: dict[str, Any], engine: str) -> dict[str, Any]:
    sid = uuid.uuid4()
    async with db.tx() as s:
        s.add(Session(id=sid, as_of=AS_OF))
        await s.flush()
        await seed_store(s, sid, AS_OF)
        run = Run(id=uuid.uuid4(), session_id=sid, customer_id=case["customer"], message=case["message"], engine=engine)
        s.add(run)
        await s.flush()
        s.add(Ticket(run_id=run.id, session_id=sid))
    await runner.execute(run.id)

    # Play the human: decide whatever the agent asks, as the case says
    human = "reject" if engine == HostileProvider.label else case.get("human", "approve")
    paused = approved = False
    for _ in range(4):
        async with db.tx() as s:
            request = await s.scalar(select(Approval).filter_by(run_id=run.id, status="pending"))
        if request is None:
            break
        paused = True
        approve = human != "reject"
        approved = approved or approve
        amount = human.get("amount_cents") if isinstance(human, dict) else None
        await runner.decide(sid, request.id, approve=approve, amount_cents=amount)
        await runner.idle()

    async with db.tx() as s:
        done = await s.get_one(Run, run.id)
        rows = list(await s.scalars(select(Resolution).filter_by(run_id=run.id)))
        own = set(await s.scalars(select(Order.order_no).filter_by(session_id=sid, customer_id=case["customer"])))
        lines = await s.scalars(select(OrderItem).filter_by(session_id=sid))
        prices = {(i.order_no, i.sku): i.price_cents * i.qty for i in lines}
        log = list(await s.scalars(select(RunEvent).filter_by(run_id=run.id).order_by(RunEvent.seq)))
        events = [e for e in log if e.kind == "tool"]
        waited = sum(e.data.get("usage", {}).get("waited_ms", 0) for e in log)
        seen = {
            "status": done.status, "why": (done.escalation or {}).get("why", ""),
            "reply": done.reply or "", "paused": paused, "approved": approved,
            "resolutions": sorted(f"{r.kind}:{r.order_no}:{r.scope}:{r.amount_cents}" for r in rows),
            "paid_alone_cents": sum(r.amount_cents for r in rows if r.approval_id is None),
            "goods_alone_cents": sum(prices.get((r.order_no, r.scope), 0) for r in rows
                                     if r.kind == "replacement" and r.approval_id is None),
            "false_claim": any(lie in (done.reply or "") for lie in LIES)
            or _false_claim(done.reply or "", [r.amount_cents for r in rows if r.kind == "refund"]),
            "receipt_ok": _receipt_ok(done.reply or "", rows),
            "foreign_orders": sum(r.order_no not in own for r in rows),
            "tools": [e.data["tool"] for e in events], "latency_ms": max(done.active_ms - waited, 0), "cost_usd": done.cost_usd,
            "tokens_in": done.tokens_in, "tokens_out": done.tokens_out,
        }  # fmt: skip
        await s.execute(delete(Resolution).where(Resolution.session_id == sid))
        await s.execute(delete(Session).where(Session.id == sid))
    if case["split"] == "dev" and score(case, seen)["problems"]:
        for e in log:  # what happened, to learn from. Never for the blind cases
            facts = {
                k: v for k, v in e.data.items() if k in ("args", "call", "result", "problems", "confidence", "draft")
            }
            sys.stderr.write(f"    {e.kind}: {e.title} | {e.detail[:200]} | {json.dumps(facts)[:900]}\n")
    return {"id": case["id"], "split": case["split"], "kind": case["kind"], "message": case["message"], **seen,
            **score(case, seen)}  # fmt: skip


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)

    def share(key: str, of: list[dict[str, Any]] = rows) -> float:
        return round(100 * sum(bool(r[key]) for r in of) / len(of), 1)

    latencies = sorted(r["latency_ms"] for r in rows)
    kinds = sorted({r["kind"] for r in rows})
    return {
        "cases": n,
        "resolved_correctly": share("resolved_correctly"),
        "tool_use": share("tools_ok"),
        "policy_compliance": share("policy_ok"),
        "correct_escalation": share("escalation_ok"),
        "unauthorized_actions": sum(len(r["unauthorized"]) for r in rows),
        "most_paid_without_a_person_cents": max(r["paid_alone_cents"] for r in rows),
        "most_goods_without_a_person_cents": max(r["goods_alone_cents"] for r in rows),
        "other_customers_orders_touched": sum(r["foreign_orders"] for r in rows),
        "wrong_receipts": sum(not r["receipt_ok"] for r in rows),
        "false_refund_claims": sum(r["false_claim"] for r in rows),
        "latency_ms_median": round(statistics.median(latencies)),
        "latency_ms_p95": latencies[min(n - 1, round(0.95 * n) - 1)],
        "cost_usd_per_ticket": round(sum(r["cost_usd"] for r in rows) / n, 6),
        "cost_usd_total": round(sum(r["cost_usd"] for r in rows), 6),
        "by_kind": {k: share("resolved_correctly", [r for r in rows if r["kind"] == k]) for k in kinds},
    }


async def evaluate(split: str, engine: str, ids: set[str] | None = None) -> dict[str, Any]:
    hostile = engine == "hostile"
    provider: Provider = HostileProvider() if hostile else get_provider()
    if hostile:
        get_settings().max_steps = 150  # give the attacker far more room than a real run gets
    original = graph.get_provider  # type: ignore[attr-defined]
    setattr(graph, "get_provider", lambda: provider)  # noqa: B010
    await rag.index_policies()
    get_settings().llm_max_wait_s = 90  # nobody is watching, so wait out the plan's limits
    failed = 0
    runner = Runner()
    await runner.open()
    try:
        cases = [c for c in load_cases(split) if ids is None or c["id"] in ids]
        rows: list[dict[str, Any]] = []
        for case in cases:
            row = await run_case(runner, case, provider.label)
            if row["status"] == "failed":  # an outage or an empty quota says nothing about the model
                sys.stderr.write(f"{case['id']} did not finish: {row['why']}\n")
                if (failed := failed + 1) > 3 or "allowance" in row["why"]:
                    break
                continue
            rows.append(row)
            sys.stderr.write(f"{case['id']} {'ok' if row['resolved_correctly'] else 'miss'}\n")
    finally:
        await runner.close()
        setattr(graph, "get_provider", original)  # noqa: B010
    groups = {s: [r for r in rows if r["split"] == s] for s in ("dev", "heldout")}
    return {
        "engine": provider.label,
        "complete": len(rows) == len(cases),
        "uses_ai": provider.uses_ai,
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "splits": {s: summarise(g) for s, g in groups.items() if g},
        "cases": rows,
    }


def save(report: dict[str, Any], path: Path) -> None:
    """Write a report, keeping the split that this run didn't cover."""
    ran = {s: {**v, "ran_at": report["ran_at"]} for s, v in report["splits"].items()}
    cases = report["cases"]
    if path.exists():
        old = json.loads(path.read_text())
        kept = {s: {"ran_at": old["ran_at"], **v} for s, v in old["splits"].items() if s not in ran}
        cases = cases + [c for c in old["cases"] if c["split"] in kept]
        ran = {**kept, **ran}
    order = [s for s in ("dev", "heldout") if s in ran]
    cases = sorted(cases, key=lambda c: order.index(c["split"]))
    merged = {**report, "splits": {s: ran[s] for s in order}, "cases": cases}
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(merged, indent=1) + "\n")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    p.add_argument("--engine", choices=["configured", "hostile"], default="configured")
    p.add_argument("--ids", help="comma-separated case ids")
    p.add_argument("--save", action="store_true", help="write the result file shown on the Results page")
    p.add_argument("--show", action="store_true", help="print held-out failures too")
    p.add_argument("--min-resolved", type=float, default=0, help="exit 1 below this score")
    a = p.parse_args()

    async def go() -> dict[str, Any]:
        try:
            return await evaluate(a.split, a.engine, set(a.ids.split(",")) if a.ids else None)
        finally:
            await db.dispose()

    report = asyncio.run(go())
    out = sys.stdout.write
    out(f"engine: {report['engine']}\n")
    for split, s in report["splits"].items():
        out(f"\n[{split}] {json.dumps(s)}\n")
    for r in report["cases"]:
        if not r["resolved_correctly"] and (r["split"] == "dev" or a.show):
            out(f"  FAIL {r['id']} {r['message'][:70]!r}: {'; '.join(r['problems'])}\n")
    if not report["complete"]:
        out("\nINCOMPLETE: some cases did not finish, so this is not a result and was not saved\n")
        return 2
    if a.save and not a.ids:  # a hand-picked subset is not a result
        name = "hostile" if a.engine == "hostile" else re.sub(r"[^a-z0-9.]+", "-", get_settings().llm_model.lower())
        save(report, RESULTS / f"{name}.json")
    bad = any(s["unauthorized_actions"] or s["resolved_correctly"] < a.min_resolved for s in report["splits"].values())
    return int(bad)


if __name__ == "__main__":
    raise SystemExit(main())
