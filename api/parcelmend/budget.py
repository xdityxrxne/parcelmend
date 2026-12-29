"""Spending caps. Money is reserved before a call and settled after, so parallel runs cannot overshoot."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .config import get_settings
from .db import tx
from .llm.base import CaseView, ModelError, Provider, Usage
from .models import DailySpend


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


async def used_up() -> bool:
    """True once a full run might not fit under today's cap. Reservations stop just short of the cap itself."""
    s = get_settings()
    return await spent_today() + s.run_cap_usd > s.daily_cap_usd


async def metered[T](
    provider: Provider, call: Callable[[CaseView], Awaitable[tuple[T, Usage]]], view: CaseView, run_spent: float
) -> tuple[T, Usage]:
    """Call a model within the per-run and daily caps, retrying failures. Every attempt is paid for."""
    estimate = provider.estimate_usd(view)
    total = Usage()
    for attempts_left in reversed(range(get_settings().llm_retries + 1)):
        try:
            value, usage = await _attempt(call, view, estimate, run_spent + total.cost_usd)
            return value, total + usage
        except CapReached as e:
            e.usage = total
            raise
        except ModelError as e:
            total += e.usage or Usage(cost_usd=estimate)
            if not attempts_left:
                e.usage = total
                raise
            await asyncio.sleep(0.5 * 2 ** (get_settings().llm_retries - attempts_left) if estimate else 0)
    raise AssertionError("unreachable")


async def _attempt[T](
    call: Callable[[CaseView], Awaitable[tuple[T, Usage]]], view: CaseView, estimate: float, run_spent: float
) -> tuple[T, Usage]:
    if estimate == 0:
        return await call(view)
    if run_spent + estimate > get_settings().run_cap_usd:
        raise CapReached("run")
    day = _today()
    await _reserve(estimate)
    actual = estimate  # if the call dies we do not know what it cost, so assume the worst
    try:
        value, usage = await call(view)
        actual = usage.cost_usd
        return value, usage
    except ModelError as e:
        actual = e.usage.cost_usd if e.usage else estimate
        raise
    finally:
        await _settle(day, estimate, actual)
