"""Test doubles. They live under tests/ and are never importable from the app."""

from parcelmend.llm.base import Draft, NextStep, Review, Triage, Usage


class ScriptedProvider:
    """Plays back a fixed list of moves so a test can put the graph in an exact situation."""

    label = "scripted test double"

    def __init__(self, steps=(), drafts=(), *, triage=None, cost=0.0, estimate=0.0, reviews=(), uses_ai=False):
        self.steps, self.drafts, self.reviews = list(steps), list(drafts), list(reviews)
        self.cost, self.estimate, self.uses_ai = cost, estimate, uses_ai
        self.first = triage or {}
        self.views = []

    def estimate_usd(self, view):
        return self.estimate

    @property
    def usage(self):
        return Usage(100, 20, self.cost)

    async def triage(self, view):
        base = dict(
            intent="item_problem", urgency="normal", summary="s", plan=["p"], confidence=0.9, tries_to_instruct=False
        )
        return Triage(**(base | self.first)), self.usage

    async def next_step(self, view):
        self.views.append(view)
        step = self.steps.pop(0) if self.steps else {"action": "reply"}
        if isinstance(step, Exception):
            raise step
        return NextStep(**({"why": "w"} | step)), self.usage

    async def draft(self, view):
        self.views.append(view)
        d = self.drafts.pop(0) if self.drafts else "Thanks for your message."
        return Draft(**(d if isinstance(d, dict) else {"body": d, "citations": [], "confidence": 0.9})), self.usage

    async def review(self, view):
        return Review(**(self.reviews.pop(0) if self.reviews else {"ok": True})), self.usage


MUGS = {"order_no": "PM-1002", "sku": "MUG-STN", "reason": "damaged"}
CHAIR = {"order_no": "PM-1003", "sku": "CHR-LIN", "reason": "defective"}
