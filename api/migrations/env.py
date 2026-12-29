from typing import Any

from alembic import context
from sqlalchemy import create_engine

from parcelmend.config import get_settings
from parcelmend.models import Base


def include(obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any) -> bool:
    # The LangGraph checkpointer creates and migrates its own tables
    return not (type_ == "table" and (name or "").startswith("checkpoint"))


with create_engine(get_settings().sqlalchemy_url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, include_object=include)
    with context.begin_transaction():
        context.run_migrations()
