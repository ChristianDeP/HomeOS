"""cloud port: avatar key, api cache and cron run ledger

Revision ID: e2b7c9d4a1f0
Revises: d1a8f3e62c40
Create Date: 2026-12-07 12:00:00.000000
"""
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e2b7c9d4a1f0"
down_revision: Union[str, None] = "d1a8f3e62c40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("members", sa.Column("avatar_key", sa.String(length=200), nullable=True))

    # Existing self-hosted installs keep avatars as data/avatars/<id>.jpg and
    # inferred "has an avatar" from the file. Record that in the new column.
    avatar_dir = Path("data/avatars")
    if avatar_dir.is_dir():
        members = sa.table("members", sa.column("id", sa.Integer), sa.column("avatar_key", sa.String))
        bind = op.get_bind()
        for (member_id,) in bind.execute(sa.select(members.c.id)).all():
            if (avatar_dir / f"{member_id}.jpg").is_file():
                bind.execute(
                    members.update()
                    .where(members.c.id == member_id)
                    .values(avatar_key=f"{member_id}.jpg")
                )

    op.create_table(
        "api_cache",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "cron_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job", sa.String(length=50), nullable=False),
        sa.Column("slot", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("claimed_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job", "slot", name="uq_cron_runs_job_slot"),
    )


def downgrade() -> None:
    op.drop_table("cron_runs")
    op.drop_table("api_cache")
    with op.batch_alter_table("members") as batch:
        batch.drop_column("avatar_key")
