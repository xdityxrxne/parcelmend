import os
import uuid
from datetime import date

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://parcelmend:parcelmend@localhost:5432/parcelmend_test"
)
os.environ["LLM_MODEL"] = "rules"

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from parcelmend import db, rag
from parcelmend.config import get_settings
from parcelmend.models import Run, Session, Ticket
from parcelmend.seed import seed_store


@pytest.fixture(scope="session", autouse=True)
def schema():
    engine = create_engine(get_settings().sqlalchemy_url)
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")
    engine.dispose()


@pytest.fixture(scope="session", autouse=True)
async def index(schema):
    await rag.index_policies()
    yield
    await db.dispose()


@pytest.fixture
def settings():
    """Real settings object whose changes are undone after the test."""
    s = get_settings()
    before = s.model_dump()
    yield s
    for k, v in before.items():
        setattr(s, k, v)


@pytest.fixture
async def shop():
    """A fresh isolated shop. Call it to open a run for a customer."""
    sid = uuid.uuid4()
    async with db.tx() as s:
        s.add(Session(id=sid, as_of=date(2026, 6, 15), ip_hash="test"))
        await s.flush()
        await seed_store(s, sid, date(2026, 6, 15))

    async def open_run(customer: str, *, needs_review: str | None = None, message: str = "hi") -> uuid.UUID:
        async with db.tx() as s:
            run = Run(
                id=uuid.uuid4(),
                session_id=sid,
                customer_id=customer,
                message=message,
                engine="rules",
                needs_review=needs_review,
            )
            s.add(run)
            await s.flush()
            s.add(Ticket(run_id=run.id, session_id=sid))
            return run.id

    open_run.session_id = sid
    return open_run
