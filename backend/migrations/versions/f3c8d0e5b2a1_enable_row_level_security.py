"""enable row level security on every table (Postgres only)

Supabase exposes the public schema through its auto-generated REST API to the
``anon`` and ``authenticated`` roles. Enabling RLS with NO policies means those
roles can read and write nothing. The application connects as the role that owns
the tables, and a table owner is not subject to RLS (it is not FORCEd), so the
app keeps full access.

Any table created by a later migration must enable RLS in that migration too;
tests/test_postgres_schema.py fails if one is missed.

Revision ID: f3c8d0e5b2a1
Revises: e2b7c9d4a1f0
Create Date: 2026-12-07 12:05:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3c8d0e5b2a1"
down_revision: Union[str, None] = "e2b7c9d4a1f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> list[str]:
    # Every table in the schema being migrated, including alembic_version.
    return sorted(sa.inspect(op.get_bind()).get_table_names())


def _quote(name: str) -> str:
    return op.get_bind().dialect.identifier_preparer.quote(name)


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in _tables():
        op.execute(f"ALTER TABLE {_quote(table)} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in _tables():
        op.execute(f"ALTER TABLE {_quote(table)} DISABLE ROW LEVEL SECURITY")
