#!/usr/bin/env python3
"""Copy a HomeOS SQLite database and its avatar files into Postgres + Supabase Storage.

    DATABASE_URL=postgres://... \\
    SUPABASE_URL=https://<ref>.supabase.co SUPABASE_SERVICE_ROLE_KEY=... \\
    python scripts/migrate_sqlite_to_postgres.py \\
        --sqlite ./homeos.db --avatars ./avatars [--dry-run] [--truncate] [--skip-avatars]

What it does, in one target transaction:

1. Reads every application table from the SQLite file (ids preserved).
2. Refuses to continue if the target tables already hold rows (unless --truncate).
3. Inserts the rows in foreign-key order, then resets each id sequence to MAX(id).
4. Verifies the row count of every table, source against target.
5. Uploads ``<member id>.jpg`` avatar files to the private storage bucket and
   records the object key on the member.
6. Commits. Any failure rolls the database back, so a re-run starts clean.

The target schema must already exist: run ``alembic upgrade head`` against it
first. ``--dry-run`` reads both sides and prints the plan without writing.

Run from the repository root with the backend dependencies installed, e.g.

    docker run --rm -v "$PWD":/w -w /w --env-file <env file> python:3.12-slim \\
        sh -c "pip install -q ./backend && python scripts/migrate_sqlite_to_postgres.py ..."

Connection strings and keys are read from the environment and never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

from sqlalchemy import String, Table, func, inspect, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

import app.core.models
import app.modules.bins.models
import app.modules.calendar.birthday_models
import app.modules.email.models
import app.modules.members.models
import app.modules.notes.models
import app.modules.tasks.models  # noqa: F401
from app.core.database import Base, build_engine, normalise_database_url
from app.core.storage import AvatarStore, SupabaseAvatarStore

# Derived data that is cheaper to refetch than to carry across.
SKIP_TABLES = frozenset({"api_cache"})
CHUNK = 500
AVATAR_FILE = re.compile(r"^(\d+)\.jpg$")


class MigrationError(Exception):
    """A problem the operator has to fix; reported without a traceback."""


@dataclass
class TableReport:
    name: str
    source_rows: int = 0
    target_rows: int | None = None
    max_id: int | None = None
    sequence_reset_to: int | None = None
    note: str = ""


@dataclass
class Report:
    dry_run: bool
    tables: list[TableReport] = field(default_factory=list)
    ignored_source_tables: list[str] = field(default_factory=list)
    avatars_found: list[str] = field(default_factory=list)
    avatars_uploaded: list[str] = field(default_factory=list)
    avatars_orphaned: list[str] = field(default_factory=list)
    committed: bool = False

    def render(self) -> str:
        lines = [
            f"{'table':<22}{'source':>8}{'target':>8}{'max id':>8}{'sequence':>10}  note",
            "-" * 70,
        ]
        for table in self.tables:
            lines.append(
                f"{table.name:<22}{table.source_rows:>8}"
                f"{'-' if table.target_rows is None else table.target_rows:>8}"
                f"{'-' if table.max_id is None else table.max_id:>8}"
                f"{'-' if table.sequence_reset_to is None else table.sequence_reset_to:>10}"
                f"  {table.note}"
            )
        lines.append("")
        if self.ignored_source_tables:
            lines.append("Source tables not copied: " + ", ".join(self.ignored_source_tables))
        verb = "would upload" if self.dry_run else "uploaded"
        count = len(self.avatars_found if self.dry_run else self.avatars_uploaded)
        lines.append(f"Avatars: {len(self.avatars_found)} found, {count} {verb}")
        if self.avatars_orphaned:
            lines.append(
                "Avatar files with no matching member (skipped): " + ", ".join(self.avatars_orphaned)
            )
        if self.dry_run:
            lines.append("DRY RUN: nothing was written.")
        else:
            lines.append("Committed." if self.committed else "NOT committed.")
        return "\n".join(lines)


def _copy_tables() -> list[Table]:
    return [table for table in Base.metadata.sorted_tables if table.name not in SKIP_TABLES]


async def _source_layout(conn: AsyncConnection) -> dict[str, set[str]]:
    def read(sync_conn) -> dict[str, set[str]]:
        inspector = inspect(sync_conn)
        return {
            name: {column["name"] for column in inspector.get_columns(name)}
            for name in inspector.get_table_names()
        }

    return await conn.run_sync(read)


def _check_lengths(table: Table, rows: list[dict]) -> None:
    """SQLite ignores VARCHAR(n); Postgres does not. Fail early with a useful message."""
    limits = {
        column.name: column.type.length
        for column in table.columns
        if isinstance(column.type, String) and column.type.length
    }
    for row in rows:
        for name, limit in limits.items():
            value = row.get(name)
            if isinstance(value, str) and len(value) > limit:
                ident = row.get("id", row.get("key", row.get("state", "?")))
                raise MigrationError(
                    f"{table.name}.{name} (row {ident}) is {len(value)} characters; "
                    f"the column allows {limit}. Shorten it in the source and re-run."
                )


async def _read_source(
    source: AsyncEngine, report: Report
) -> dict[str, list[dict]]:
    rows_by_table: dict[str, list[dict]] = {}
    async with source.connect() as conn:
        layout = await _source_layout(conn)
        known = {table.name for table in Base.metadata.sorted_tables}
        report.ignored_source_tables = sorted(
            name for name in layout if name not in known or name in SKIP_TABLES
        )
        for table in _copy_tables():
            entry = TableReport(table.name)
            report.tables.append(entry)
            if table.name not in layout:
                entry.note = "not in source"
                rows_by_table[table.name] = []
                continue
            shared = [column for column in table.columns if column.name in layout[table.name]]
            missing = [column.name for column in table.columns if column.name not in layout[table.name]]
            if missing:
                entry.note = "source lacks: " + ", ".join(missing)
            order = [column for column in table.primary_key.columns if column in shared]
            result = await conn.execute(select(*shared).order_by(*order))
            rows = [dict(row._mapping) for row in result]
            _check_lengths(table, rows)
            rows_by_table[table.name] = rows
            entry.source_rows = len(rows)
            if rows and any(column.name == "id" for column in shared):
                entry.max_id = max(row["id"] for row in rows)
    return rows_by_table


def _find_avatars(avatar_dir: Path | None, member_ids: set[int], report: Report) -> dict[int, Path]:
    found: dict[int, Path] = {}
    if avatar_dir is None:
        return found
    if not avatar_dir.is_dir():
        raise MigrationError(f"Avatar directory not found: {avatar_dir}")
    for path in sorted(avatar_dir.iterdir()):
        match = AVATAR_FILE.match(path.name)
        if not match:
            continue
        member_id = int(match.group(1))
        if member_id in member_ids:
            found[member_id] = path
            report.avatars_found.append(path.name)
        else:
            report.avatars_orphaned.append(path.name)
    return found


async def _target_tables(conn: AsyncConnection) -> set[str]:
    return set(await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names()))


async def _count(conn: AsyncConnection, table: Table) -> int:
    return int(await conn.scalar(select(func.count()).select_from(table)) or 0)


async def _check_target(conn: AsyncConnection, truncate: bool) -> None:
    existing = await _target_tables(conn)
    missing = [table.name for table in _copy_tables() if table.name not in existing]
    if missing:
        raise MigrationError(
            "Target is missing tables (" + ", ".join(missing) + "). "
            "Run `alembic upgrade head` against it first."
        )
    if truncate:
        return
    populated = [table.name for table in _copy_tables() if await _count(conn, table) > 0]
    if populated:
        raise MigrationError(
            "Target tables already contain rows (" + ", ".join(populated) + "). "
            "Re-run with --truncate to replace them."
        )


async def _reset_sequence(conn: AsyncConnection, table: Table) -> int | None:
    """Point the id sequence at MAX(id) so the next insert does not collide."""
    pk = list(table.primary_key.columns)
    if len(pk) != 1 or pk[0].name != "id":
        return None
    quoted = conn.dialect.identifier_preparer.quote(table.name)
    sequence = await conn.scalar(
        text("SELECT pg_get_serial_sequence(:table, 'id')"), {"table": quoted}
    )
    if not sequence:
        return None
    return await conn.scalar(
        text(
            f"SELECT setval(CAST(:seq AS regclass), COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) "
            f"FROM {quoted}"
        ),
        {"seq": sequence},
    )


async def migrate(
    sqlite_path: Path,
    database_url: str | None,
    *,
    avatar_dir: Path | None = None,
    avatar_store: AvatarStore | None = None,
    dry_run: bool = False,
    truncate: bool = False,
) -> Report:
    """Run the migration. Raises MigrationError for anything the operator must fix."""
    if not sqlite_path.is_file():
        raise MigrationError(f"SQLite file not found: {sqlite_path}")

    report = Report(dry_run=dry_run)
    source = create_async_engine(f"sqlite+aiosqlite:///{sqlite_path}")
    try:
        rows_by_table = await _read_source(source, report)
    finally:
        await source.dispose()

    member_ids = {row["id"] for row in rows_by_table.get("members", [])}
    avatars = _find_avatars(avatar_dir, member_ids, report)

    if not database_url:
        if dry_run:
            return report
        raise MigrationError("DATABASE_URL is not set.")
    url, _ = normalise_database_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise MigrationError("DATABASE_URL must point at Postgres.")
    if avatars and avatar_store is None and not dry_run:
        raise MigrationError(
            "Avatar files were found but storage is not configured. Set SUPABASE_URL and "
            "SUPABASE_SERVICE_ROLE_KEY, or pass --skip-avatars."
        )

    target = build_engine(database_url)
    try:
        if dry_run:
            async with target.connect() as conn:
                await _check_target(conn, truncate)
                for entry, table in zip(report.tables, _copy_tables(), strict=True):
                    entry.target_rows = await _count(conn, table)
            return report

        if avatars and isinstance(avatar_store, SupabaseAvatarStore):
            await avatar_store.ensure_bucket()

        async with target.begin() as conn:
            await _check_target(conn, truncate)
            tables = _copy_tables()
            if truncate:
                names = ", ".join(conn.dialect.identifier_preparer.quote(t.name) for t in tables)
                await conn.execute(text(f"TRUNCATE TABLE {names} RESTART IDENTITY CASCADE"))

            for entry, table in zip(report.tables, tables, strict=True):
                rows = rows_by_table[table.name]
                for start in range(0, len(rows), CHUNK):
                    await conn.execute(table.insert(), rows[start : start + CHUNK])
                entry.sequence_reset_to = await _reset_sequence(conn, table)

            # Verify before anything is committed.
            for entry, table in zip(report.tables, tables, strict=True):
                entry.target_rows = await _count(conn, table)
                if entry.target_rows != entry.source_rows:
                    raise MigrationError(
                        f"Row count mismatch in {table.name}: source {entry.source_rows}, "
                        f"target {entry.target_rows}. Rolled back."
                    )
                if entry.max_id is not None:
                    target_max = await conn.scalar(select(func.max(table.c.id)))
                    if target_max != entry.max_id:
                        raise MigrationError(f"Ids were not preserved in {table.name}. Rolled back.")

            members = Base.metadata.tables["members"]
            for member_id, path in avatars.items():
                key = f"{member_id}.jpg"
                await avatar_store.save(key, path.read_bytes())  # type: ignore[union-attr]
                await conn.execute(
                    members.update().where(members.c.id == member_id).values(avatar_key=key)
                )
                report.avatars_uploaded.append(key)
        report.committed = True
        return report
    finally:
        await target.dispose()


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--sqlite", required=True, type=Path, help="path to homeos.db")
    parser.add_argument("--avatars", type=Path, help="directory holding <member id>.jpg files")
    parser.add_argument("--dry-run", action="store_true", help="read and report; write nothing")
    parser.add_argument("--truncate", action="store_true", help="empty the target tables first")
    parser.add_argument("--skip-avatars", action="store_true", help="copy the database only")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    store: AvatarStore | None = None
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if supabase_url and service_key and not args.skip_avatars:
        store = SupabaseAvatarStore(
            supabase_url, service_key, os.environ.get("AVATAR_BUCKET", "avatars")
        )
    try:
        report = asyncio.run(
            migrate(
                args.sqlite,
                os.environ.get("DATABASE_URL", "").strip() or None,
                avatar_dir=None if args.skip_avatars else args.avatars,
                avatar_store=store,
                dry_run=args.dry_run,
                truncate=args.truncate,
            )
        )
    except MigrationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(report.render())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
