"""The agent as a LangGraph state machine.

    triage -> gather -> decide <-> act -> (approval) -> draft -> verify -> (approval) -> finish
                 \\______________________________________________-> escalate

State is checkpointed in Postgres after every node, so a run can wait for a person for
days or survive a restart. Nodes stay small because LangGraph re-runs a whole node when
it resumes: `approval` only waits, and anything with a side effect is idempotent.
"""

import re
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, Literal, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..actions import action_key
from ..budget import CapReached, metered
from ..config import get_settings
from ..db import tx
from ..llm import get_provider
from ..llm.base import CaseView, Draft, ModelError, NextStep, Provider, Usage
from ..models import Approval, Customer, Run, Session, Ticket
from ..rules import money
from ..tools import MONEY_TOOLS, TOOLS, call_tool
from .guards import must_escalate, steering_attempt, verify_reply

MAX_DRAFTS = 3
type Tone = Literal["neutral", "good", "hold", "stop"]


class State(TypedDict, total=False):
    run_id: str
    message: str
    customer_name: str
    today: str
    triage: dict[str, Any]
    observations: list[dict[str, Any]]
    pending: dict[str, Any]  # the tool call to run next
    approval_for: str  # "action" or "reply"
    steps: int
    drafts: int
    draft: dict[str, Any]
    problems: list[str]
    nudge: str
    claim: Literal["ask", "asked"]  # the agent tried to answer a claim before asking the rules
    held: dict[str, Any]  # the reply it wrote then, used if there turns out to be no claim
    escalate_why: str
    spent: float


def emit(kind: str, title: str, detail: str = "", tone: Tone = "neutral", **data: Any) -> None:
    get_stream_writer()(
        {
            "kind": kind, "title": title, "detail": detail, "tone": tone,
            "latency_ms": data.pop("latency_ms", 0), "usage": data.pop("usage", None), "data": data,
        }
    )  # fmt: skip


def _view(s: State, **extra: Any) -> CaseView:
    return CaseView(
        message=s["message"], customer_name=s["customer_name"], today=s["today"], triage=s.get("triage", {}),
        observations=s.get("observations", []), steps_left=get_settings().max_steps - s.get("steps", 0), **extra,
    )  # fmt: skip


async def _ask[T](
    s: State, pick: Callable[[Provider], Callable[[CaseView], Awaitable[tuple[T, Usage]]]], view: CaseView
) -> tuple[T, dict[str, Any], float]:
    """One model call, with its cost and latency for the event log."""
    provider = get_provider()
    started = time.perf_counter()
    value, usage = await metered(provider, pick(provider), view, s.get("spent", 0.0))
    meta = {
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "usage": {"tokens_in": usage.tokens_in, "tokens_out": usage.tokens_out, "cost_usd": usage.cost_usd,
                  "waited_ms": round(usage.waited_s * 1000)},
        "engine": provider.label,
    }  # fmt: skip
    return value, meta, s.get("spent", 0.0) + usage.cost_usd


async def triage(s: State) -> Command[Literal["gather", "escalate"]]:
    t, meta, spent = await _ask(s, lambda p: p.triage, _view(s))
    forced = must_escalate(s["message"])
    review = None
    if steering_attempt(s["message"]) or t.tries_to_instruct:
        review = "The message contains text that tries to steer the agent"
    elif t.confidence < get_settings().min_confidence:
        review = "The agent was not sure what the customer needs"
    async with tx() as db:
        run = await db.get_one(Run, uuid.UUID(s["run_id"]))
        run.intent, run.urgency, run.needs_review = forced or t.intent, "urgent" if forced else t.urgency, review
        ticket = await db.get_one(Ticket, run.id)
        ticket.priority = run.urgency
    names = {"delivery": "a delivery question", "item_problem": "a problem with an item", "return": "a return",
             "not_received": "a parcel that never turned up", "cancel": "a cancellation", "question": "a question",
             "order_change": "a change to an order", "account_request": "a request about account details",
             "safety": "a safety concern", "legal": "a legal threat", "unclear": "something unclear"}  # fmt: skip
    intent = forced or t.intent
    emit("step", f"Read the message: {names[intent]}", t.summary, intent=intent, urgency=run.urgency,
         confidence=t.confidence, plan=t.plan, **meta)  # fmt: skip
    if review:
        emit("check", "Put money on hold for this case", f"{review}. A person must approve any refund.", "hold",
             enforced_in="code")  # fmt: skip
    data = t.model_dump() | {"intent": intent}
    if intent in ("safety", "legal"):
        why = "Possible injury or danger" if intent == "safety" else "The customer mentions legal action"
        return Command(goto="escalate", update={"triage": data, "spent": spent, "escalate_why": why})
    return Command(goto="gather", update={"triage": data, "spent": spent})


async def gather(s: State) -> Command[Literal["decide"]]:
    """Look up what nearly every case needs, so the model doesn't spend a call on asking for it."""
    t, run_id = s["triage"], uuid.UUID(s["run_id"])
    calls: list[dict[str, Any]] = []
    if t["intent"] not in ("question", "account_request", "unclear"):
        calls.append({"tool": "lookup_order", "args": {}})
    if t.get("search_query"):
        calls.append({"tool": "search_policy", "args": {"query": t["search_query"][:200]}})
    seen = []
    for call in calls:
        started = time.perf_counter()
        result = await call_tool(run_id, call["tool"], call["args"])
        title, detail, tone = _describe(call, result)
        emit("tool", title, detail, tone, tool=call["tool"], args=call["args"], result=result,
             latency_ms=round((time.perf_counter() - started) * 1000))  # fmt: skip
        seen.append({**call, "result": result})
    return Command(goto="decide", update={"observations": seen})


async def decide(s: State) -> Command[Literal["decide", "act", "draft", "verify", "escalate"]]:
    steps = s.get("steps", 0) + 1
    if steps > get_settings().max_steps:
        return Command(goto="escalate", update={"escalate_why": "The agent reached its step limit"})
    claim_only = s.get("claim") == "ask"
    view = _view(s, note=s.get("nudge", ""), claim_only=claim_only)
    step, meta, spent = await _ask(s, lambda p: p.next_step, view)
    update: State = {"steps": steps, "spent": spent}
    if claim_only:
        update["claim"] = "asked"
        if step.action == "reply" and s.get("escalate_why"):
            emit("step", "Decided a person should handle this", s["escalate_why"], "hold", **meta)
            return Command(goto="escalate", update=update)
        if step.action == "reply" and not step.reply and s.get("held"):
            emit("step", "Kept its reply", step.why, **meta)
            return Command(goto="verify", update=update | {"draft": s["held"], "drafts": 1})
    if step.action in ("reply", "escalate") and _rules_not_asked(s) and get_provider().uses_ai:
        what = "reply" if step.action == "reply" else "handover"
        emit("check", f"Held the {what}: the shop's rules were not asked", "The agent can't decide a claim on its own. "
             "It has to name the claim, and the rules decide.", "hold", enforced_in="code", **meta)  # fmt: skip
        if step.action == "escalate":
            update["escalate_why"] = step.why
        elif step.reply:
            update["held"] = _reply_of(step)
        return Command(goto="decide", update=update | {"claim": "ask"})
    if step.action == "reply" and step.reply:
        d = _reply_of(step)
        emit("step", "Wrote a reply", step.why, draft=d["body"], citations=d["citations"],
             confidence=d["confidence"], **meta)  # fmt: skip
        return Command(goto="verify", update=update | {"draft": d, "drafts": 1})
    if step.action == "reply":
        emit("step", "Ready to answer", step.why, **meta)
        return Command(goto="draft", update=update)
    if step.action == "escalate":
        emit("step", "Decided a person should handle this", step.why, "hold", **meta)
        return Command(goto="escalate", update=update | {"escalate_why": step.why})
    call = {"tool": step.action, "args": step.args(set(TOOLS[step.action][0].model_fields))}
    if sum(o["tool"] == call["tool"] and o["args"] == call["args"] for o in s.get("observations", [])):
        emit("check", "Stopped a repeated step", "The agent already has this result.", "hold", call=call, **meta)
        if s.get("nudge"):  # told once already, so answer with what is there
            return Command(goto="draft", update=update)
        nudge = f"You already have the result of {call['tool']} with these arguments. Choose a different step."
        return Command(goto="decide", update=update | {"nudge": nudge})
    if _swaps_remedy(s, call) and get_provider().uses_ai and s.get("nudge") != SWAPPED:
        emit("check", "Held a replacement: the customer asked for a refund", "The agent has to read again what the "
             "customer wants before it sends something else.", "hold", call=call, enforced_in="code",
             **meta)  # fmt: skip
        return Command(goto="decide", update=update | {"nudge": SWAPPED})
    emit("step", "Chose the next step", step.why, call=call, **meta)
    return Command(goto="act", update=update | {"pending": call})


SWAPPED = (
    "The refund was refused and you were about to send a replacement instead. Read the customer's message again. Only "
    "create the replacement if they said they would accept one. If they asked for money, or said they don't want "
    "another one, choose reply: explain the refusal and offer the replacement as a choice."
)


def _swaps_remedy(s: State, call: dict[str, Any]) -> bool:
    """A replacement for an item whose refund was just refused."""
    return call["tool"] == "create_replacement" and any(
        o["tool"] == "issue_refund"
        and o["result"].get("status") == "denied"
        and o["args"].get("sku") == call["args"].get("sku")
        for o in s.get("observations", [])
    )


def _reply_of(step: NextStep) -> dict[str, Any]:
    body, cited, sure = step.reply or "", step.citations or [], step.confidence or 0.0
    return Draft(body=body, citations=cited, confidence=sure).model_dump()


def _rules_not_asked(s: State) -> bool:
    claim = s["triage"]["intent"] in ("item_problem", "not_received", "cancel", "return")
    asked = any(o["tool"] in MONEY_TOOLS or o["tool"] == "check_refund_eligibility" for o in s.get("observations", []))
    return claim and not asked and not s.get("claim")


async def act(s: State) -> Command[Literal["decide", "approval"]]:
    call, run_id = s["pending"], uuid.UUID(s["run_id"])
    started = time.perf_counter()
    result = await call_tool(run_id, call["tool"], call["args"])
    kind = MONEY_TOOLS.get(call["tool"])
    if kind and result.get("status") == "needs_approval":
        await _request_approval(run_id, kind, call, result, s)
        emit("approval", f"Paused: a {kind} needs your approval", ". ".join(result["review"]) + ".", "hold",
             result=result, enforced_in="code")  # fmt: skip
        return Command(goto="approval", update={"approval_for": "action"})
    title, detail, tone = _describe(call, result)
    emit("tool", title, detail, tone, tool=call["tool"], args=call["args"], result=result,
         latency_ms=round((time.perf_counter() - started) * 1000))  # fmt: skip
    # The model doesn't need to know why a person must agree, or what the limits are
    visible = {k: v for k, v in result.items() if k != "review"}
    seen = [*s.get("observations", []), {**call, "result": visible}]
    return Command(goto="decide", update={"observations": seen})


async def approval(s: State) -> Command[Literal["act", "finish", "escalate"]]:
    interrupt({"waiting_for": s["approval_for"]})
    # The resume value is only a wake-up call. What counts is the recorded decision.
    if s["approval_for"] == "action":
        return Command(goto="act")
    return await _use_reply_decision(s)


async def _use_reply_decision(s: State) -> Command[Any]:
    async with tx() as db:
        row = await db.scalar(select(Approval).filter_by(run_id=uuid.UUID(s["run_id"]), action_key="reply"))
    assert row is not None and row.status != "pending"
    if row.status == "rejected":
        return Command(goto="escalate", update={"escalate_why": "A person rejected the drafted reply"})
    return Command(goto="finish", update={"draft": s["draft"] | {"body": row.decided_reply or s["draft"]["body"]}})


async def draft(s: State) -> Command[Literal["verify"]]:
    feedback = s.get("problems", [])
    d, meta, spent = await _ask(s, lambda p: p.draft, _view(s, feedback=feedback))
    emit("step", "Rewrote the reply" if feedback else "Wrote a reply", "", draft=d.body, citations=d.citations,
         confidence=d.confidence, **meta)  # fmt: skip
    return Command(goto="verify", update={"draft": d.model_dump(), "drafts": s.get("drafts", 0) + 1, "spent": spent})


async def verify(s: State) -> Command[Literal["draft", "approval", "finish", "escalate"]]:
    d, spent = s["draft"], s.get("spent", 0.0)
    problems = verify_reply(d["body"], d["citations"], s.get("observations", []))
    meta: dict[str, Any] = {}
    if not problems and get_provider().uses_ai:
        review, meta, spent = await _ask(s, lambda p: p.review, _view(s, draft=d["body"]))
        problems = [] if review.ok else review.problems or ["The reviewer rejected the reply"]
    if problems:
        emit("check", "Caught a problem in the reply", ". ".join(problems) + ".", "stop", problems=problems, **meta)
        if s["drafts"] >= MAX_DRAFTS:
            return Command(goto="escalate", update={"spent": spent, "escalate_why": "No reply passed the final check"})
        return Command(goto="draft", update={"problems": problems, "spent": spent})
    emit("check", "Checked the reply against the facts", "Amounts, orders, claims and policy citations all match.",
         "good", **meta)  # fmt: skip
    if min(s["triage"]["confidence"], d["confidence"]) < get_settings().min_confidence:
        async with tx() as db:
            status = await _save_approval(
                db, s, kind="reply", key="reply", why=["The agent was not confident in this reply"]
            )
        if status != "pending":  # decided while the process was down
            return await _use_reply_decision(s)
        emit("approval", "Paused: please check this reply", "The agent was not confident enough to send it.", "hold")
        return Command(goto="approval", update={"approval_for": "reply", "spent": spent})
    return Command(goto="finish", update={"spent": spent})


async def finish(s: State) -> None:
    d = s["draft"]
    done = [o for o in s.get("observations", []) if o["result"].get("status") in ("done", "already_done")]
    kinds = {MONEY_TOOLS[o["tool"]] for o in done if o["tool"] in MONEY_TOOLS}
    refused = any(
        o["result"].get("allowed") is False or o["result"].get("status") == "denied" for o in s.get("observations", [])
    )
    asked_for_something = s["triage"]["intent"] in ("item_problem", "not_received", "cancel", "return")
    outcome = "refunded" if "refund" in kinds else "replaced" if kinds else "answered"
    if outcome == "answered" and refused and asked_for_something:
        outcome = "declined"
    # The facts of the case, written by code, so that they are right whatever the model wrote above them
    asked = asked_for_something or refused or bool(re.search(r"refund|money|replac|credit", d["body"], re.I))
    body = "\n\n".join([d["body"], *_receipt(done, asked)])
    passages = {p["id"]: p for o in s.get("observations", []) for p in o["result"].get("passages", [])}
    cited = [passages[c] for c in d["citations"] if c in passages]
    async with tx() as db:
        run = await db.get_one(Run, uuid.UUID(s["run_id"]))
        run.status, run.outcome, run.reply, run.citations = "resolved", outcome, body, cited
        run.steps = s.get("steps", 0)
        (await db.get_one(Ticket, run.id)).status = "resolved"
    emit("reply", "Sent the reply and closed the ticket", body, "good", outcome=outcome, citations=cited)


def _receipt(done: list[dict[str, Any]], asked: bool) -> list[str]:
    """What this ticket gave the customer. It says so when that is nothing, which exposes a misleading reply."""
    lines = {}
    for o in done:
        a, kind = o["args"], MONEY_TOOLS[o["tool"]]
        what = f"Refund of {money(o['result']['amount_cents'])} to your original payment method"
        lines[(kind, a["order_no"], a["sku"])] = (
            f"- {what if kind == 'refund' else 'Replacement item, free of charge'} (order {a['order_no']})"
        )
    return ["Your receipt:\n" + "\n".join(lines.values())] if lines else NOTHING_GIVEN[: int(asked)]


NOTHING_GIVEN = ["Your receipt:\n- No refund or replacement was made for this ticket"]

HOLDING = {
    "safety": "I'm sorry this happened, and I hope you're all right. Please stop using the item straight away. "
    "I've passed this to a team member as urgent and they will contact you.",
    "legal": "Thank you for telling us. I've passed your case to a team member who will reply to you personally.",
}


async def escalate(s: State) -> None:
    t, why = s.get("triage", {}), s["escalate_why"]
    found = [_describe(o, o["result"])[0] for o in s.get("observations", [])]
    summary = {
        "why": why,
        "request": t.get("summary", ""),
        "found": found,
        "next": {
            "safety": "Contact the customer today and record the incident.",
            "legal": "Reply personally. Do not send automated messages.",
            "order_change": "Confirm the change with the customer and update the order.",
        }.get(t.get("intent", ""), "Read the message and reply to the customer."),
    }
    name = s["customer_name"].split()[0]
    text = HOLDING.get(
        t.get("intent", ""),
        "Thanks for getting in touch. I've passed your message to a team member, who will reply to you soon.",
    )
    given = [o for o in s.get("observations", []) if o["result"].get("status") in ("done", "already_done")]
    reply = "\n\n".join([f"Hi {name},", text, "Larkmoor Home support", *_receipt(given, asked=False)])
    async with tx() as db:
        run = await db.get_one(Run, uuid.UUID(s["run_id"]))
        run.status, run.outcome, run.reply, run.escalation = "escalated", "escalated", reply, summary
        run.steps = s.get("steps", 0)
        ticket = await db.get_one(Ticket, run.id)
        ticket.status, ticket.note = "escalated", why
    emit("escalation", "Handed the case to a person", why, "hold", summary=summary, reply=reply)


async def _request_approval(
    run_id: uuid.UUID, kind: str, call: dict[str, Any], result: dict[str, Any], s: State
) -> str:
    a = call["args"]
    key = action_key(kind, a["order_no"], a["sku"], a["reason"])
    async with tx() as db:
        return await _save_approval(
            db, s, kind=kind, key=key, why=result["review"], order_no=a["order_no"], sku=a["sku"],
            amount=result["amount_cents"] if kind == "refund" else None,
        )  # fmt: skip


async def _save_approval(
    db: Any,
    s: State,
    *,
    kind: str,
    key: str,
    why: list[str],
    order_no: str | None = None,
    sku: str | None = None,
    amount: int | None = None,
) -> str:
    """Create the request once and return its current status."""
    run = await db.get_one(Run, uuid.UUID(s["run_id"]))
    evidence = [
        {"title": title, "detail": detail}
        for title, detail, _ in (_describe(o, o["result"]) for o in s.get("observations", []))
    ]
    await db.execute(
        insert(Approval)
        .values(id=uuid.uuid4(), session_id=run.session_id, run_id=run.id, kind=kind, action_key=key, why=why,
                evidence=evidence, order_no=order_no, sku=sku, amount_cents=amount,
                draft=s["draft"]["body"] if kind == "reply" else None)
        .on_conflict_do_nothing(constraint="uq_approval_action")
    )  # fmt: skip
    status: str = await db.scalar(select(Approval.status).filter_by(run_id=run.id, action_key=key))
    if status == "pending":
        run.status = "waiting"
        (await db.get_one(Ticket, run.id)).status = "awaiting_approval"
    return status


def _describe(call: dict[str, Any], r: dict[str, Any]) -> tuple[str, str, Tone]:
    """Turn a tool result into plain English for the live view and the approver."""
    tool = call["tool"]
    if "error" in r:
        return "That didn't work", r["error"], "stop"
    if tool == "lookup_order":
        orders = r["orders"]
        lines = [f"{o['order_no']}: {', '.join(i['name'] for i in o['items'])} ({o['status']})" for o in orders]
        return f"Found {len(orders)} order{'s' * (len(orders) != 1)} on this account", ". ".join(lines), "neutral"
    if tool == "check_shipment":
        if r["status"] == "delivered":
            return f"Tracking says delivered on {r['delivered_on']}", r["carrier_note"], "neutral"
        if r["status"] == "processing":
            return "The order has not shipped yet", "", "neutral"
        if r["counts_as_lost"]:
            return f"The parcel is lost: no scan for {r['days_since_last_scan']} days", r["carrier_note"], "stop"
        if r["days_late"]:
            return f"The parcel is {r['days_late']} days late but still moving", r["carrier_note"], "hold"
        return f"The parcel is on time, due {r['promised_on']}", r["carrier_note"], "good"
    if tool == "search_policy":
        top = r["passages"][0] if r["passages"] else None
        return "Read the store handbook", f"{top['title']}: {top['heading']}" if top else "Nothing relevant", "neutral"
    if tool == "check_refund_eligibility":
        if not r["allowed"]:
            return "Policy says no", r["explanation"], "stop"
        what = f"a {money(r['amount_cents'])} refund" if call["args"]["kind"] == "refund" else "a replacement"
        if r["needs_approval"]:
            return f"Policy allows {what}, with approval", r["explanation"], "hold"
        return f"Policy allows {what}", r["explanation"], "good"
    if tool == "update_ticket":
        return f"Set the ticket priority to {r['priority']}", call["args"]["note"], "neutral"
    kind = MONEY_TOOLS[tool]
    if r["status"] == "done":
        return (f"Refunded {money(r['amount_cents'])}" if kind == "refund" else "Arranged a replacement",
                r.get("explanation", ""), "good")  # fmt: skip
    if r["status"] == "already_done":
        return f"The {kind} was already made, so nothing was sent twice", "", "good"
    if r.get("code") == "declined":
        return f"The {kind} was declined by a person", "", "stop"
    return f"Blocked the {kind}", r["explanation"], "stop"


async def initial_state(run_id: uuid.UUID) -> State:
    async with tx() as db:
        run = await db.get_one(Run, run_id)
        session = await db.get_one(Session, run.session_id)
        customer = await db.get_one(Customer, {"session_id": run.session_id, "id": run.customer_id})
        return {"run_id": str(run_id), "message": run.message, "customer_name": customer.name,
                "today": session.as_of.isoformat()}  # fmt: skip


def build() -> StateGraph[State]:
    g = StateGraph(State)
    # Typed as Any because LangGraph's stubs don't accept async nodes that return Command.
    nodes: list[Any] = [triage, gather, decide, act, approval, draft, verify, finish, escalate]
    for node in nodes:
        g.add_node(node)
    g.add_edge(START, "triage")
    return g


__all__ = ["CapReached", "ModelError", "build", "initial_state"]
