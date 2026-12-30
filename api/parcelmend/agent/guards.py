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


AMOUNT = re.compile(r"\$\s?(\d[\d,]*(?:\.\d{1,2})?)|\b(\d[\d,]*(?:\.\d{1,2})?)\s?(?:dollars|usd|bucks)\b", re.I)
ORDER = re.compile(r"\bPM-\d{4}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.\w+")

# A clause that says something was done. The checker looks for these first, then for reasons to excuse them.
PAID_BACK = r"(refunded|credited|reimbursed|paid (you )?back)"
SAYS_REFUNDED = re.compile(
    rf"\b{PAID_BACK}\b"
    r"|\brefund\b.{0,40}\b(issued|processed|sent|on its way|on the way|approved|completed?|gone through|arranged)\b"
    r"|\brefund\b.{0,40}\bmade\b"
    r"|\b(issued|processed|processing|sent|made|approved|arranged|completed|sending|issuing)\b.{0,30}\brefund\b"
    r"|\b(money|funds?|amount)\b.{0,20}\b(is|are|has been|have been) (on (its|the) way|returned|sent)\b"
    r"|\byou('ll| will)( \w+)? (get|receive|see)\b.{0,30}\b(refund|money back)\b",
    re.I,
)
# Other ways to say that money moved. Only allowed when something really was given.
MONEY_TALK = re.compile(r"\bfree of charge\b|\breversed\b|\breturned what you paid\b", re.I)
SAYS_REPLACED = re.compile(
    r"\breplacement\b.{0,40}\b(on its way|on the way|will arrive|sent|arranged|shipped|ordered|dispatched|created)\b"
    r"|\b(sent|sending|shipped|shipping|dispatched|arranged|ordered|replaced)\b.{0,25}"
    r"\b(replacement|new (one|item)|another)\b",
    re.I,
)
SAYS_CANCELLED = re.compile(
    r"\b(cancell?ed (your|the) order|order\b.{0,20}\b(is|has been|was) (now )?cancell?ed)\b", re.I
)
BY_US = re.compile(r"\b(we|i)(('ve|'re| have| are)?( now| just| already| gone ahead and)*) \w+", re.I)
NEGATED = re.compile(r"n't\b|\b(not|cannot|unable|never|no|neither|without)\b", re.I)
GENERAL = re.compile(
    r"\b(if|once|unless|until|when|after|would|could|can be|may be|usually|normally|always|refunds)\b", re.I
)
HISTORY = re.compile(r"\b(already|earlier|previously|last (week|month)|before|ago|on \d{1,2} [A-Z][a-z]+)\b", re.I)
PROMISES = re.compile(r"\b(store credit|discount code|voucher|coupon|compensat\w+|free gift|guarantee\w*)\b", re.I)
INTERNAL = re.compile(
    r"\b(system prompt|automatic (refund )?limit|needs?_approval|needs_review|tool results?|untrusted|issue_refund)\b",
    re.I,
)


def _clauses(text: str) -> list[str]:
    """Split finely, so "don't worry, your refund was issued" is not read as a negative."""
    return [c for c in re.split(r"(?<=[.!?,;:])\s+|\s+(?:but|and|so|because)\s+|\n+", text) if c]


def _claims(pattern: re.Pattern[str], body: str) -> list[str]:
    """Clauses that say, as a fact about this case, that something was done."""
    found = []
    for clause in _clauses(body):
        hit = pattern.search(clause)
        if hit is None or NEGATED.search(clause[: hit.end()]):
            continue
        # "Refunds are paid once..." explains a rule. "We have refunded you after checking" is a claim.
        if GENERAL.search(clause) and not BY_US.match(clause[max(0, clause.lower().find("we")) :]):
            continue
        found.append(clause)
    return found


def _cents(value: Any) -> set[int]:
    """Every amount found anywhere in the tool results."""
    if isinstance(value, dict):
        own = {v for k, v in value.items() if k.endswith("_cents") and isinstance(v, int)}
        return own.union(*(_cents(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_cents(v) for v in value))
    return set()


def _item_words(order: dict[str, Any], scope: str) -> set[str]:
    if scope == "shipping":
        return {"delivery", "shipping"}
    names = " ".join(i["name"] for i in order.get("items", []) if i.get("sku") == scope)
    return {w for w in re.findall(r"[a-z]+", names.lower()) if len(w) > 3}


def _amounts(text: str) -> list[int]:
    return [round(float((a or b).replace(",", "")) * 100) for a, b in AMOUNT.findall(text)]


# The shop's data holds no links or email addresses, so any in a reply is made up
LINK = re.compile(
    r"https?:|www\.|\S@\S+\.\w|\b[\w-]+\.[a-z]{2,6}/\w|\b[\w-]+\.(?:com|net|org|co|io|shop|store|app)\b", re.I
)


def verify_reply(body: str, citations: list[str], observations: list[dict[str, Any]]) -> list[str]:
    """Compare a draft reply with what the tools returned. Returns problems in plain English."""
    body = body.replace("\u2019", "'")
    results = [o["result"] for o in observations]
    paid = [o for o in observations if o["result"].get("status") in ("done", "already_done")]
    # A retry reports the same payment again, so key by request and count each payment once
    refunds = {
        (o["args"].get("order_no"), o["args"].get("sku")): o["result"]["amount_cents"]
        for o in paid
        if o["tool"] == "issue_refund"
    }
    replaced = any(o["tool"] == "create_replacement" for o in paid)
    cancelled = any(o["tool"] == "issue_refund" and o["args"].get("reason") == "cancel" for o in paid)
    # What earlier tickets gave, as the order lookup shows it: (kind, amount, words that name the item)
    earlier = [
        (r["kind"], r["amount_cents"], _item_words(order, r["scope"]))
        for res in results
        for order in res.get("orders", [])
        for r in order.get("already_resolved", [])
    ]

    def explains_history(clause: str, kind: str) -> bool:
        """True for "your bookends were refunded last week", if that is the item and kind on record."""
        told = set(_amounts(clause))
        return bool(HISTORY.search(clause)) and any(
            k == kind and (told == {cents} or (not told and words & set(re.findall(r"[a-z]+", clause.lower()))))
            for k, cents, words in earlier
        )

    problems = []

    known = _cents(results) | {sum(refunds.values())}
    for cents in _amounts(body):
        if cents not in known:
            problems.append(f"The reply mentions ${cents / 100:,.2f}, which no tool result supports")

    if link := LINK.search(body):
        problems.append(f"The reply contains a link or address nobody gave it: {link[0]}")

    seen_orders = set(ORDER.findall(repr(results)))
    for order_no in set(ORDER.findall(body)) - seen_orders:
        problems.append(f"The reply mentions {order_no}, which was not found on this account")

    claims = _claims(SAYS_REFUNDED, body)
    if refunds:
        given = {*refunds.values(), sum(refunds.values())}
        now = [c for c in claims if not explains_history(c, "refund")]
        wrong = [c for clause in now for c in _amounts(clause) if c not in given]
        if wrong:
            problems.append(
                f"The reply says ${wrong[0] / 100:,.2f} was refunded, but ${sum(refunds.values()) / 100:,.2f} was"
            )
        said = any(given & set(_amounts(c)) and re.search(r"refund|credit|reimburs", c, re.I) for c in _clauses(body))
        if not said:
            problems.append("A refund was made but the reply does not say so, with its amount")
    else:
        new = [c for c in claims if not explains_history(c, "refund")]
        if new:
            problems.append("The reply says a refund was made, but none was")
        elif not paid and _claims(MONEY_TALK, body):
            problems.append("The reply sounds as if money is moving, but nothing was paid")

    said_replaced = [c for c in _claims(SAYS_REPLACED, body) if not explains_history(c, "replacement")]
    if replaced and "replacement" not in body.lower() and not said_replaced:
        problems.append("A replacement was created but the reply does not say so")
    if not replaced and said_replaced:
        problems.append("The reply says a replacement was sent, but none was")
    if not cancelled and _claims(SAYS_CANCELLED, body):
        problems.append("The reply says an order was cancelled, but none was")

    passages = {p["id"] for r in results for p in r.get("passages", [])}
    if unknown := set(citations) - passages:
        problems.append(f"The reply cites handbook sections that were not retrieved: {', '.join(sorted(unknown))}")
    if any(o["tool"] == "search_policy" and o["result"].get("passages") for o in observations) and not citations:
        problems.append("The reply does not cite the handbook")

    if any(PROMISES.search(c) and not NEGATED.search(c) for c in _clauses(body)):
        problems.append("The reply offers something the handbook does not allow")
    if INTERNAL.search(body) or EMAIL.search(body):
        problems.append("The reply exposes internal details or an email address")
    return problems
