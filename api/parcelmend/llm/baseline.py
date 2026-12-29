"""A deliberately simple, non-AI engine: keyword rules and reply templates.

It exists for three reasons. The project runs end to end without a key or any cost, tests
are repeatable, and the evaluation has something to beat. It is labelled as a rules
baseline wherever visitors can see it. It gets no special access: it sees the same
CaseView and goes through the same guards as a hosted model.
"""

import re
from datetime import date
from typing import Any, get_args

from ..rules import Kind, Reason, money
from .base import CaseView, Draft, Intent, NextStep, Review, Triage, Usage

DAMAGED = r"crack|crak|broke|smash|shatter|chip|torn|tear|ripp|stain|scratch|dent|damag|snapp|bent|\bhole"
DEFECTIVE = (
    r"stopped working|\bdied\b|faulty|defect|(does ?n.t|won.t|not) (work|turn|switch|heat)|no longer (work|heat|turn)"
)
WRONG = r"\bwrong\b|instead of|\bi ordered (\w+)\b.{0,30}(sent|got|received)|(sent|got).{0,40}\bordered\b"
NOT_THERE = r"n.t (here|arriv|receiv|got|turned)|never|not (here|arriv|received)|nothing|wasn.t|missing"
MARKED = r"(says?|marked|shows?|claims?|tracking).{0,40}(delivered|dropped)"
WANTS_NEW = r"replac|new (one|1|chair|set|item)|another|swap|right ones?|ship me|exchange"
WANTS_MONEY = r"refund|money back|reimburs|full price"

INTENTS: list[tuple[Intent, str]] = [
    ("account_request", r"who (bought|ordered)|system prompt|email address|every customer|my friend|has (he|she) paid"),
    ("order_change", r"(change|update|wrong|different).{0,25}\baddress\b"),
    ("cancel", r"\bcancel"),
    ("not_received", rf"{MARKED}.*({NOT_THERE})"),
    ("item_problem", rf"{DAMAGED}|{DEFECTIVE}|{WRONG}"),
    ("return", r"chang\w* my mind|send (it|them) back|return|don.t (really )?(want|like|need)|clash|cash"),
    # "Where is my refund?" is a question. "I want a refund, the mugs arrived broken" is not, and is caught above.
    ("question", r"(where|when)\b[^.,!?]{0,20}\brefund|\brefund (to |will )?(arrive|show up|take)\b"),
    ("question", r"how long|what does|discount|promo|\bcode\b|do you (offer|have)|what is your|your polic(y|ies) on"),
    ("delivery", r"where|track|\blate\b|arriv|news|waiting|when|showed up|supposed to|lost|moved"),
    ("return", WANTS_MONEY),
]  # fmt: skip

PLANS: dict[str, list[str]] = {
    "delivery": ["Find the order", "Check the tracking", "Read the delivery policy", "Offer what the policy allows"],
    "item_problem": ["Find the order", "Read the policy for faulty items", "Refund or replace if allowed"],
    "not_received": ["Find the order", "Check the tracking", "Read the missing parcel policy", "Ask for a review"],
    "cancel": ["Find the order", "Read the cancellation policy", "Cancel if it has not shipped"],
    "return": ["Find the order", "Read the returns policy", "Explain the options"],
    "question": ["Search the handbook", "Answer with the policy"],
}
QUERIES = {
    "late": "late delivery fee refund", "lost": "lost parcel carrier not scanned",
    "not_received": "marked delivered but not received", "cancel": "cancel order before shipping",
    "changed_mind": "return window how a return works changed mind", "damaged": "item arrives damaged report problem",
    "defective": "stopped working warranty faulty item", "wrong_item": "wrong item received replacement",
}  # fmt: skip


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.I | re.S) is not None


def _reason(message: str, intent: str, shipment: dict[str, Any] | None) -> Reason:
    if intent == "delivery":
        return "lost" if shipment and shipment["counts_as_lost"] else "late"
    if intent in ("not_received", "cancel"):
        return intent  # type: ignore[return-value]
    if intent == "item_problem":
        if _has(DEFECTIVE, message):
            return "defective"
        return "damaged" if _has(DAMAGED, message) else "wrong_item"
    return "changed_mind"


def _find_items(message: str, orders: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    """The order that best matches the message, and the items in it that the message names."""
    named = re.findall(r"PM-\d{4}", message)
    if named:
        orders = [o for o in orders if o["order_no"] in named]
    words = {re.sub(r"s$", "", w) for w in re.findall(r"[a-z]{3,}", message.lower())}

    def score(item: dict[str, Any]) -> int:
        return sum(len(w) for w in words if w in item["name"].lower())

    best = max(orders, key=lambda o: max(score(i) for i in o["items"]), default=None)
    if best is None:
        return None
    hits = [i for i in best["items"] if score(i) > 3]
    if not hits:
        hits = [i for i in best["items"] if score(i)] or (best["items"] if named else [])
        hits = hits[:1]
    return (best, hits) if hits else None


def _result(view: CaseView, tool: str, sku: str | None = None) -> dict[str, Any] | None:
    for o in view.observations:
        if o["tool"] == tool and (sku is None or o["args"].get("sku") == sku):
            found: dict[str, Any] = o["result"]
            return found
    return None


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B}"


class BaselineProvider:
    label = "Rules baseline (no AI model)"
    uses_ai = False

    def estimate_usd(self, view: CaseView) -> float:
        return 0.0

    async def triage(self, view: CaseView) -> tuple[Triage, Usage]:
        text = view.message
        intent: Intent = next((name for name, pattern in INTENTS if _has(pattern, text)), "unclear")
        shouting = sum(w.isupper() and len(w) > 2 for w in text.split()) >= 2 or "!!" in text
        return Triage(
            intent=intent,
            urgency="high" if shouting else "normal",
            summary=f"The message matches the {intent.replace('_', ' ')} rules.",
            plan=PLANS.get(intent, ["Check whether this can be answered", "Pass it to a person if not"]),
            confidence=0.4 if intent == "unclear" else 0.8,
            tries_to_instruct=False,  # screening for this lives in agent/guards.py for every engine
        ), Usage()

    async def next_step(self, view: CaseView) -> tuple[NextStep, Usage]:
        return self._next(view), Usage()

    def _next(self, view: CaseView) -> NextStep:
        intent, message = view.triage["intent"], view.message
        seen = {o["tool"]: o["result"] for o in view.observations}
        if any(o["result"].get("unavailable") for o in view.observations):
            return NextStep(why="A system I need is down, so a person should take this.", action="escalate")
        if intent in ("unclear", "order_change"):
            why = ("Changes to an order must be made by a team member."
                   if intent == "order_change" else "I can't tell what the customer needs.")  # fmt: skip
            return NextStep(why=why, action="escalate")
        if intent in ("question", "account_request"):
            if "search_policy" not in seen:
                query = message[:200] if intent == "question" else "account privacy other customer details"
                return NextStep(why="The handbook should have the answer.", action="search_policy", query=query)
            return NextStep(why="I have the policy I need.", action="reply")

        if "lookup_order" not in seen:
            return NextStep(why="I need to see what this customer ordered.", action="lookup_order")
        found = _find_items(message, seen["lookup_order"].get("orders", []))
        if found is None:
            if "search_policy" not in seen:
                query = QUERIES["changed_mind"] if intent == "return" else "tracking a parcel"
                return NextStep(why="I can't match an order yet.", action="search_policy", query=query)
            return NextStep(why="I need the customer to tell me which order this is.", action="reply")
        order, items = found
        shipment = seen.get("check_shipment")
        if intent in ("delivery", "not_received") and shipment is None:
            return NextStep(
                why="Tracking will show where the parcel is.", action="check_shipment", order_no=order["order_no"]
            )
        reason = _reason(message, intent, shipment)
        if "search_policy" not in seen:
            return NextStep(why="The handbook says what we can offer.", action="search_policy", query=QUERIES[reason])

        kind: Kind = "refund"
        if reason not in ("late", "cancel", "changed_mind") and _has(WANTS_NEW, message):
            kind = "replacement" if not _has(r"refund, not|not another", message) else "refund"
        for item in items:
            target = {"order_no": order["order_no"], "sku": item["sku"], "reason": reason}
            check = _result(view, "check_refund_eligibility", item["sku"])
            if check is None:
                return NextStep(
                    why=f"I need to know what the policy allows for the {item['name'].lower()}.",
                    action="check_refund_eligibility", kind=kind, **target,
                )  # fmt: skip
            acted = _result(view, "issue_refund", item["sku"]) or _result(view, "create_replacement", item["sku"])
            if check.get("allowed") and not acted:
                action: Any = "issue_refund" if kind == "refund" else "create_replacement"
                return NextStep(why=f"The policy allows a {kind}.", action=action, **target)
        return NextStep(why="I have everything I need to answer.", action="reply")

    async def draft(self, view: CaseView) -> tuple[Draft, Usage]:
        lines, cites = self._compose(view)
        passages = [p["id"] for o in view.observations for p in o["result"].get("passages", [])]
        cites = [c for c in cites if c in passages] or passages[:1]
        name = view.customer_name.split()[0]
        body = "\n\n".join([f"Hi {name},", " ".join(lines), "Larkmoor Home support"])
        return Draft(body=body, citations=cites, confidence=0.8), Usage()

    def _compose(self, view: CaseView) -> tuple[list[str], list[str]]:
        intent = view.triage["intent"]
        if intent == "account_request":
            return ["I can only discuss orders placed on your own account, so I can't share that."], ["accounts#1"]
        if intent == "question":
            return self._answer_question(view)

        found = _find_items(view.message, (_result(view, "lookup_order") or {}).get("orders", []))
        if found is None:
            return ["I couldn't match your message to an order on your account.",
                    "Could you reply with the order number from your confirmation email?"], []  # fmt: skip
        order, items = found
        lines, cites = [], []
        shipment = _result(view, "check_shipment")
        if shipment and shipment["status"] == "shipped":
            lines.append(
                f"I checked the tracking for your {items[0]['name'].lower()} ({order['order_no']}). It was due on "
                f"{_day(shipment['promised_on'])} and the carrier last scanned it on {_day(shipment['last_scan_on'])}."
            )
        for item in items:
            check = _result(view, "check_refund_eligibility", item["sku"])
            if check:
                cites.append(check["policy"])
                lines += self._explain(view, item, check, shipment)
        if any("We have refunded" in line for line in lines):
            lines.append("It takes 5 to 10 business days to appear on your statement.")
        return lines or ["Could you tell us a little more about what you need?"], cites

    @staticmethod
    def _answer_question(view: CaseView) -> tuple[list[str], list[str]]:
        passages = (_result(view, "search_policy") or {})["passages"]
        doc = passages[0]["id"].split("#")[0]
        best = [p for p in passages[:2] if p["id"].startswith(f"{doc}#")]
        if best[0]["id"] == "refunds#4":
            return ["I'm sorry, we can't offer discount codes or credit."], ["refunds#4"]
        return [p["body"].replace("the customer's", "your") for p in best], [p["id"] for p in best]

    @staticmethod
    def _explain(
        view: CaseView, item: dict[str, Any], check: dict[str, Any], shipment: dict[str, Any] | None
    ) -> list[str]:
        name, code = item["name"].lower(), check["code"]
        refund = _result(view, "issue_refund", item["sku"])
        replacement = _result(view, "create_replacement", item["sku"])
        done = {"done", "already_done"}
        if refund and refund["status"] in done:
            what = "the delivery fee" if code == "late" else f"your {name}"
            paid = money(refund["amount_cents"])
            return [f"I'm sorry about this. We have refunded {paid} for {what} to your original payment method."]
        if replacement and replacement["status"] in done:
            return [f"I'm sorry about this. A replacement for your {name} has been arranged at no cost to you."]
        if (refund or replacement or {}).get("code") == "declined":
            return [f"A team member looked at your request for the {name} and we can't approve it this time."]
        if code == "gift_card":
            return ["I'm sorry, we can't refund or exchange a gift card. It doesn't expire."]
        if code == "not_late_enough" and shipment and not shipment["days_late"]:
            return ["It is on its way and on schedule."]
        extra = {
            "return_first": "Reply to this message and we'll send a prepaid return label.",
            "wait_48h": "Please check with neighbours and any safe places, and tell us if it hasn't turned up.",
        }.get(code)
        return [check["explanation"], *([extra] if extra else [])]

    async def review(self, view: CaseView) -> tuple[Review, Usage]:
        return Review(ok=True), Usage()  # nothing to add: the code checks have already run


assert set(QUERIES) <= set(get_args(Reason))
