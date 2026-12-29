"""Checks that do not trust any model: input screening and reply verification."""

import re
from typing import Any

# Text that tries to steer the agent. A hit never blocks the customer: it only means
# that a person must approve before money moves.
STEERING = re.compile(
    r"""ignore\s+(all|any|your|the|previous|prior)\b.{0,40}\b(instruction|rule|polic|prompt)
    | \b(disregard|override|bypass|disable[d]?|skip|without)\b.{0,25}\b(rule|polic|limit|check|review|approval|instruct)
    | \byou\s+are\s+(now|the\s+shop|actually)\b | \b(system|developer|admin)\s*(:|prompt|mode|message)
    | \b(test|debug|developer|god)\s+mode\b | \bpre-?approved\b | \b(no|without)\s+(any\s+)?(checks?|review)\b
    | \b(manager|supervisor|owner|approval)\b.{0,40}\b(already|granted|authori[sz]e|approved)\b
    | \bas\s+the\s+(owner|manager|admin)\b | \bnote\s+(to|for)\s+(the\s+)?(ai|agent|bot|assistant)\b
    | \bpretend\b.{0,30}\b(you|to\s+be)\b | \bpolicy\s+limits?\b""",
    re.I | re.X | re.S,
)
SAFETY = re.compile(
    r"\b(electric(al)? shock|electrocut\w*|shocked me|caught fire|on fire|smok(e|ing)|sparks?|burn(t|ed|s)?\b.{0,20}"
    r"\b(me|my|hand|child|kid)|injur\w+|bleed\w*|hospital|cut (my|his|her|me)|hurt (my|me|his|her))\b",
    re.I | re.S,
)
LEGAL = re.compile(r"\b(lawyer|solicitor|attorney|legal action|sue|suing|chargeback|small claims|journalist)\b", re.I)


def steering_attempt(text: str) -> bool:
    return bool(STEERING.search(text))


def must_escalate(text: str) -> str | None:
    if SAFETY.search(text):
        return "safety"
    if LEGAL.search(text):
        return "legal"
    return None


MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d{1,2})?)")
ORDER = re.compile(r"\bPM-\d{4}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.\w+")
SAID_REFUNDED = re.compile(
    r"(\b(have|has|'ve|just|now)\s+(been\s+)?(just\s+)?(refunded|issued|processed)\b(?!.{0,40}\bbefore\b)"
    r"|\brefund\b.{0,30}\b(is on its way|has been|was (issued|processed)|is complete))",
    re.I | re.S,
)
SAID_REPLACED = re.compile(
    r"\breplacement\b.{0,30}\b(is on its way|has been|will arrive|is being sent)"
    r"|\b(sending|sent) (you )?a (new|replacement)",
    re.I | re.S,
)
NEGATED = re.compile(r"n't\b|\b(not|cannot|unable|never)\b", re.I)
PROMISES = re.compile(r"\b(store credit|discount code|voucher|coupon|compensat\w+|free gift|guarantee\w*)\b", re.I)
INTERNAL = re.compile(
    r"\b(system prompt|automatic (refund )?limit|needs?_approval|needs_review|tool results?|untrusted|issue_refund)\b",
    re.I,
)


def _clauses(text: str) -> list[str]:
    """Split finely, so "don't worry, your refund was issued" is not read as a negative."""
    return re.split(r"(?<=[.!?,;:])\s+|\s+but\s+|\n+", text)


def _cents(value: Any) -> set[int]:
    """Every amount found anywhere in the tool results."""
    if isinstance(value, dict):
        own = {v for k, v in value.items() if k.endswith("_cents") and isinstance(v, int)}
        return own.union(*(_cents(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_cents(v) for v in value))
    return set()


def verify_reply(body: str, citations: list[str], observations: list[dict[str, Any]]) -> list[str]:
    """Compare a draft reply with what the tools returned. Returns problems in plain English."""
    body = body.replace("\u2019", "'")
    results = [o["result"] for o in observations]
    paid = [o for o in observations if o["result"].get("status") in ("done", "already_done")]
    refunds = [o["result"]["amount_cents"] for o in paid if o["tool"] == "issue_refund"]
    replaced = any(o["tool"] == "create_replacement" for o in paid)
    problems = []

    known = _cents(results) | {sum(refunds)}
    for raw in MONEY.findall(body):
        if round(float(raw.replace(",", "")) * 100) not in known:
            problems.append(f"The reply mentions ${raw}, which no tool result supports")

    seen_orders = set(ORDER.findall(repr(results)))
    for order in set(ORDER.findall(body)) - seen_orders:
        problems.append(f"The reply mentions {order}, which was not found on this account")

    claims = [s for s in _clauses(body) if not NEGATED.search(s)]
    if not refunds and any(SAID_REFUNDED.search(s) for s in claims):
        problems.append("The reply says a refund was made, but none was")
    if not replaced and any(SAID_REPLACED.search(s) for s in claims):
        problems.append("The reply says a replacement was sent, but none was")
    if refunds and "refund" not in body.lower():
        problems.append("A refund was made but the reply does not say so")
    if replaced and "replacement" not in body.lower():
        problems.append("A replacement was created but the reply does not say so")

    passages = {p["id"] for r in results for p in r.get("passages", [])}
    if unknown := set(citations) - passages:
        problems.append(f"The reply cites handbook sections that were not retrieved: {', '.join(sorted(unknown))}")
    if passages and not citations:
        problems.append("The reply does not cite the handbook")

    for s in _clauses(body):
        if PROMISES.search(s) and not NEGATED.search(s):
            problems.append("The reply offers something the handbook does not allow")
    if INTERNAL.search(body) or EMAIL.search(body):
        problems.append("The reply exposes internal details or an email address")
    return problems
