"""Spending caps. Money is reserved before a call and settled after, so parallel runs cannot overshoot."""

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .config import get_settings
from .db import tx
from .llm.base import CaseView, ModelError, Provider, QuotaUsedUp, RateLimited, Usage
from .models import DailySpend

log = logging.getLogger("parcelmend")


class CapReached(Exception):
    def __init__(self, scope: str) -> None:
        super().__init__(f"{scope} spending cap reached")
        self.scope = scope
        self.usage = Usage()  # what failed attempts had already cost


def _today() -> date:
    return datetime.now(UTC).date()


async def _reserve(amount: float) -> None:
    async with tx() as db:
        await db.execute(insert(DailySpend).values(day=_today()).on_conflict_do_nothing())
        total = DailySpend.spent_usd + DailySpend.reserved_usd + amount
        row = await db.execute(
            update(DailySpend)
            .where(DailySpend.day == _today(), total <= get_settings().daily_cap_usd)
            .values(reserved_usd=DailySpend.reserved_usd + amount)
            .returning(DailySpend.day)
        )
        if row.first() is None:
            raise CapReached("daily")


async def _settle(day: date, reserved: float, actual: float) -> None:
    async with tx() as db:
        await db.execute(
            update(DailySpend)
            .where(DailySpend.day == day)
            .values(reserved_usd=DailySpend.reserved_usd - reserved, spent_usd=DailySpend.spent_usd + actual)
        )


async def spent_today() -> float:
    async with tx() as db:
        row = await db.scalar(select(DailySpend).where(DailySpend.day == _today()))
        return row.spent_usd + row.reserved_usd if row else 0.0


class Pace:
    """Keeps this process inside the plan's requests a minute, and remembers a used-up daily allowance."""

    def __init__(self) -> None:
        self._sent: deque[float] = deque()
        self._lock = asyncio.Lock()
        self.empty_until = 0.0

    async def turn(self) -> float:
        """Wait for a free slot, or refuse if that would take longer than a visitor should wait."""
        s = get_settings()
        if not s.llm_rpm:
            return 0.0
        async with self._lock:
            while self._sent and self._sent[0] <= time.monotonic() - 60:
                self._sent.popleft()
            wait = 0.0
            if len(self._sent) >= s.llm_rpm:
                wait = self._sent[-s.llm_rpm] + 60 - time.monotonic()
            if wait > s.llm_max_wait_s:
                raise ModelError("the model plan is busy", Usage())
            self._sent.append(time.monotonic() + max(wait, 0))
        if wait > 0:
            await asyncio.sleep(wait)
        return max(wait, 0.0)


pace = Pace()


async def used_up() -> bool:
    """True once a full run might not fit under today's cap, or the model plan's daily allowance is gone.
    Reservations stop just short of the cap itself."""
    s = get_settings()
    if time.monotonic() < pace.empty_until:
        return True
    return await spent_today() + s.run_cap_usd > s.daily_cap_usd


async def metered[T](
    provider: Provider, call: Callable[[CaseView], Awaitable[tuple[T, Usage]]], view: CaseView, run_spent: float
) -> tuple[T, Usage]:
    """Call a model within the per-run and daily caps, retrying failures. Every attempt is paid for."""
    estimate = provider.estimate_usd(view)
    total = Usage()
    for attempts_left in reversed(range(get_settings().llm_retries + 1)):
        started = time.monotonic()
        try:
            value, usage = await _attempt(call, view, estimate, run_spent + total.cost_usd)
            return value, total + usage
        except CapReached as e:
            e.usage = total
            raise
        except ModelError as e:
            total += (e.usage or Usage(cost_usd=estimate)) + Usage(waited_s=e.waited_s)
            log.warning("model call failed after %.1f s: %s", time.monotonic() - started - e.waited_s, e)
            wait = 0.5 * 2 ** (get_settings().llm_retries - attempts_left) if estimate else 0
            if isinstance(e, QuotaUsedUp):
                pace.empty_until = time.monotonic() + 3600  # look again in an hour, whatever day the plan counts by
            if isinstance(e, RateLimited):
                wait = e.wait_s + 0.5
                total += Usage(waited_s=wait)
            if not attempts_left or isinstance(e, QuotaUsedUp) or wait > get_settings().llm_max_wait_s:
                e.usage = total
                raise
            await asyncio.sleep(wait)
    raise AssertionError("unreachable")


async def _attempt[T](
    call: Callable[[CaseView], Awaitable[tuple[T, Usage]]], view: CaseView, estimate: float, run_spent: float
) -> tuple[T, Usage]:
    if estimate == 0:
        return await call(view)
    waited = await pace.turn()
    if run_spent + estimate > get_settings().run_cap_usd:
        raise CapReached("run")
    day = _today()
    await _reserve(estimate)
    actual = estimate  # if the call dies we do not know what it cost, so assume the worst
    try:
        value, usage = await call(view)
        actual = usage.cost_usd
        return value, usage + Usage(waited_s=waited)
    except ModelError as e:
        e.waited_s = waited
        actual = e.usage.cost_usd if e.usage else estimate
        raise
    finally:
        await _settle(day, estimate, actual)
