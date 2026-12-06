"""Idempotent, additive schema upgrade.

Runs at startup. It never drops or rewrites data:
  * creates tables that do not exist yet (e.g. vocabulary_terms),
  * adds any new nullable columns to existing tables with ALTER TABLE ... ADD COLUMN.
Databases created by v1 of this app therefore upgrade in place. Disable with AUTO_MIGRATE=false.
"""
import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from . import models  # noqa: F401  (register tables)
from .database import Base

log = logging.getLogger("migrate")


def ensure_schema(engine: Engine) -> list[str]:
    """Returns the list of columns it had to add."""
    Base.metadata.create_all(engine)  # only creates missing tables
    added: list[str] = []
    inspector = inspect(engine)
    for table in Base.metadata.sorted_tables:
        existing = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing:
                continue
            if not column.nullable and column.default is None and column.server_default is None:
                raise RuntimeError(
                    f"Cannot auto-add NOT NULL column {table.name}.{column.name} without a default"
                )
            ddl_type = column.type.compile(dialect=engine.dialect)
            with engine.begin() as conn:
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {ddl_type}'))
            added.append(f"{table.name}.{column.name}")
            log.info("added column", extra={"table": table.name, "column": column.name})
    # Index newly added ownership column on upgraded databases too.
    with engine.begin() as conn:
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_transcriptions_account_id ON transcriptions (account_id)"))
    return added
