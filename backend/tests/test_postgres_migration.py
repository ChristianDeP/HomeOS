"""Postgres-only: Alembic from empty, row level security, and the SQLite import script.

Skipped unless DATABASE_URL points at Postgres. Run against a throwaway container:

    docker run -d --name pg -e POSTGRES_PASSWORD=test postgres:17
    DATABASE_URL=postgres://postgres:test@pg/postgres pytest tests/test_postgres_migration.py
"""

import asyncio
import sqlite3
import sys
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.core.config import settings
from app.core.database import Base, build_engine, normalise_database_url
from app.core.storage import SupabaseAvatarStore

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND.parent / "scripts"))

import migrate_sqlite_to_postgres as script

PG_URL = settings.DATABASE_URL
IS_POSTGRES = normalise_database_url(PG_URL)[0].get_backend_name() == "postgresql"
needs_postgres = pytest.mark.skipif(not IS_POSTGRES, reason="DATABASE_URL is not Postgres")

PRE_PORT_REVISION = "d1a8f3e62c40"  # what a self-hosted Docker install is on today


def _alembic(url: str, monkeypatch) -> Config:
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    return config


def _pg(sql: str, params: dict | None = None) -> list:
    async def run():
        engine = build_engine(PG_URL)
        try:
            async with engine.begin() as conn:
                result = await conn.execute(text(sql), params or {})
                return list(result.all()) if result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _reset_schema() -> None:
    _pg("DROP SCHEMA public CASCADE")
    _pg("CREATE SCHEMA public")


@pytest.fixture
def empty_postgres():
    _reset_schema()
    yield
    _reset_schema()


@pytest.fixture
def old_sqlite(tmp_path, monkeypatch) -> Path:
    """A SQLite file at the pre-port revision, filled the way the Docker app fills it."""
    path = tmp_path / "homeos.db"
    command.upgrade(_alembic(f"sqlite+aiosqlite:///{path}", monkeypatch), PRE_PORT_REVISION)
    db = sqlite3.connect(path)
    db.executescript(
        """
        INSERT INTO members (id, name, colour, created_at) VALUES
            (2, 'Ada', '#111111', '2026-08-07 10:00:00'),
            (5, 'Bea', '#222222', '2026-08-08 11:30:00.123456'),
            (9, 'Cy',  '#333333', '2026-09-01 09:00:00');
        INSERT INTO tasks (id, title, assigned_to, is_completed, completed_at, created_at,
                           sort_order, reminder_at, recurrence) VALUES
            (3, 'Bins', 5, 1, '2026-12-01 08:15:00.000000', '2026-08-09 12:00:00', 2, NULL, 'weekly'),
            (7, 'Dishes', NULL, 0, NULL, '2026-08-10 12:00:00', 0, '2026-12-24 18:00:00.000000', 'none'),
            (40, 'Hoover', 9, 0, NULL, '2026-08-11 12:00:00', 1, NULL, 'daily');
        INSERT INTO notes (id, content, author_id, created_at) VALUES
            (11, 'Milk — 2 pints, “semi”', 2, '2026-12-05 07:00:00'),
            (12, 'No author', NULL, '2026-12-06 07:00:00');
        INSERT INTO birthdays (id, name, month, day, created_at) VALUES (4, 'Gran', 2, 29, '2026-08-13 12:00:00');
        INSERT INTO bins (id, name, colour, icon, schedule, put_out_date, created_at) VALUES
            (1, 'Recycling', '#0000ff', 'recycle', 'week_a', '2026-12-08', '2026-10-20 22:30:00');
        INSERT INTO bin_settings (id, collection_weekday, week_a_date) VALUES (1, 2, '2026-10-20');
        INSERT INTO email_connections (id, provider, email_address, access_token, refresh_token,
                                       token_expiry, last_synced_at, last_error, connected_at) VALUES
            (1, 'gmail', 'home@example.com', 'access', 'refresh', '2026-12-07 12:00:00.000000',
             NULL, NULL, '2026-12-06 18:30:00.000000');
        INSERT INTO email_oauth_states (state, provider, created_at, public_base) VALUES
            ('abc', 'gmail', '2026-12-06 18:29:00.000000', 'http://localhost');
        INSERT INTO email_events (id, dedup_key, fingerprint, provider, message_id, title, event_date,
                                  event_time, location, source_url, needs_review, subject, removed,
                                  created_at) VALUES
            (6, 'k1', NULL, 'gmail', 'm1', 'Dentist', '2026-12-15', '09:30', NULL,
             'https://mail.example/m1', 0, 'Appointment', 0, '2026-12-06 19:00:00.000000'),
            (8, 'k2', 'fp2', 'gmail', 'm2', 'Dinner', '2026-12-20', NULL, 'Harbour Cafe',
             'https://mail.example/m2', 1, 'Booking', 1, '2026-12-06 19:05:00.000000');
        """
    )
    db.commit()
    db.close()
    return path


@pytest.fixture
def avatar_dir(tmp_path) -> Path:
    directory = tmp_path / "avatars"
    directory.mkdir()
    (directory / "2.jpg").write_bytes(b"jpeg-two")
    (directory / "9.jpg").write_bytes(b"jpeg-nine")
    (directory / "77.jpg").write_bytes(b"no such member")
    (directory / "notes.txt").write_text("ignore me")
    return directory


class Bucket:
    def __init__(self, fail_uploads: bool = False) -> None:
        self.objects: dict[str, bytes] = {}
        self.created = 0
        self.fail_uploads = fail_uploads

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/storage/v1/bucket":
            self.created += 1
            if self.created > 1:
                return httpx.Response(409, json={"message": "The resource already exists"})
            return httpx.Response(200, json={"name": "avatars"})
        if self.fail_uploads:
            return httpx.Response(500, json={"message": "boom"})
        self.objects[request.url.path.rsplit("/", 1)[-1]] = request.content
        return httpx.Response(200, json={})

    def store(self) -> SupabaseAvatarStore:
        return SupabaseAvatarStore(
            "https://ref.supabase.co", "key", "avatars", transport=httpx.MockTransport(self)
        )


def _run(sqlite_path: Path, **kwargs) -> script.Report:
    return asyncio.run(script.migrate(sqlite_path, PG_URL, **kwargs))


# --- Alembic on Postgres ------------------------------------------------------


@needs_postgres
def test_migrations_run_from_empty_and_enable_rls_on_every_table(empty_postgres, monkeypatch):
    config = _alembic(PG_URL, monkeypatch)
    command.upgrade(config, "head")

    rows = _pg(
        "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind = 'r' ORDER BY 1"
    )
    tables = {name for name, _, _ in rows}
    assert tables == set(Base.metadata.tables) | {"alembic_version"}
    assert all(enabled for _, enabled, _ in rows), rows
    # Not FORCEd: the owning role (the app) must keep access.
    assert not any(forced for _, _, forced in rows)
    assert _pg("SELECT count(*) FROM pg_policies WHERE schemaname = 'public'")[0][0] == 0


@needs_postgres
def test_rls_blocks_other_roles_but_not_the_owner(empty_postgres, monkeypatch):
    command.upgrade(_alembic(PG_URL, monkeypatch), "head")
    _pg("INSERT INTO members (name, colour) VALUES ('Ada', '#111111')")
    assert _pg("SELECT count(*) FROM members")[0][0] == 1  # owner

    _pg("DROP ROLE IF EXISTS rls_probe")
    _pg("CREATE ROLE rls_probe NOLOGIN")
    try:
        _pg("GRANT USAGE ON SCHEMA public TO rls_probe")
        _pg("GRANT ALL ON ALL TABLES IN SCHEMA public TO rls_probe")

        async def as_probe() -> tuple[int, int]:
            engine = build_engine(PG_URL)
            try:
                async with engine.begin() as conn:
                    await conn.execute(text("SET LOCAL ROLE rls_probe"))
                    seen = await conn.scalar(text("SELECT count(*) FROM members"))
                    updated = await conn.execute(text("UPDATE members SET name = 'x'"))
                    return seen, updated.rowcount
            finally:
                await engine.dispose()

        assert asyncio.run(as_probe()) == (0, 0)
    finally:
        _pg("DROP OWNED BY rls_probe")
        _pg("DROP ROLE rls_probe")


@needs_postgres
def test_downgrade_and_upgrade_round_trip(empty_postgres, monkeypatch):
    config = _alembic(PG_URL, monkeypatch)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    assert _pg("SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")[0][0] == 0
    command.upgrade(config, "head")


# --- the import script ---------------------------------------------------------


@needs_postgres
def test_copies_rows_preserves_ids_resets_sequences_and_uploads_avatars(
    empty_postgres, old_sqlite, avatar_dir, monkeypatch
):
    command.upgrade(_alembic(PG_URL, monkeypatch), "head")
    bucket = Bucket()

    report = _run(old_sqlite, avatar_dir=avatar_dir, avatar_store=bucket.store())

    assert report.committed
    counts = {table.name: (table.source_rows, table.target_rows) for table in report.tables}
    assert counts == {
        "members": (3, 3),
        "tasks": (3, 3),
        "notes": (2, 2),
        "birthdays": (1, 1),
        "bins": (1, 1),
        "bin_settings": (1, 1),
        "email_connections": (1, 1),
        "email_oauth_states": (1, 1),
        "email_events": (2, 2),
        "cron_runs": (0, 0),
    }
    assert "api_cache" not in counts

    assert _pg("SELECT id, name, avatar_key FROM members ORDER BY id") == [
        (2, "Ada", "2.jpg"),
        (5, "Bea", None),
        (9, "Cy", "9.jpg"),
    ]
    task = _pg("SELECT assigned_to, is_completed, completed_at::text, recurrence FROM tasks WHERE id = 3")[0]
    assert task == (5, True, "2026-12-01 08:15:00", "weekly")
    assert _pg("SELECT reminder_at::text FROM tasks WHERE id = 7")[0][0] == "2026-12-24 18:00:00"
    assert _pg("SELECT content FROM notes WHERE id = 11")[0][0] == "Milk — 2 pints, “semi”"
    assert _pg("SELECT put_out_date::text FROM bins")[0][0] == "2026-12-08"
    assert _pg("SELECT needs_review, removed, fingerprint FROM email_events ORDER BY id") == [
        (False, False, None),
        (True, True, "fp2"),
    ]
    assert _pg("SELECT refresh_token FROM email_connections")[0][0] == "refresh"

    # Sequences continue after the highest imported id.
    assert _pg("INSERT INTO members (name, colour) VALUES ('New', '#444444') RETURNING id")[0][0] == 10
    assert _pg("INSERT INTO tasks (title, is_completed) VALUES ('t', false) RETURNING id")[0][0] == 41
    assert _pg("INSERT INTO email_events (dedup_key, provider, message_id, title, event_date, source_url, "
               "needs_review, subject, removed, created_at) VALUES ('k3','gmail','m3','x','2026-12-25','u',"
               "false,'s',false, now()) RETURNING id")[0][0] == 9
    # An empty table's sequence still starts at 1.
    assert _pg("INSERT INTO cron_runs (job, slot, status, claimed_at) VALUES ('j','s','done', now()) RETURNING id")[0][0] == 1

    assert bucket.objects == {"2.jpg": b"jpeg-two", "9.jpg": b"jpeg-nine"}
    assert report.avatars_uploaded == ["2.jpg", "9.jpg"]
    assert report.avatars_orphaned == ["77.jpg"]
    rendered = report.render()
    assert "Committed." in rendered
    assert "postgres" not in rendered.lower().replace("postgresql", "")


@needs_postgres
def test_dry_run_writes_nothing(empty_postgres, old_sqlite, avatar_dir, monkeypatch):
    command.upgrade(_alembic(PG_URL, monkeypatch), "head")
    bucket = Bucket()

    report = _run(old_sqlite, avatar_dir=avatar_dir, avatar_store=bucket.store(), dry_run=True)

    assert not report.committed
    assert {t.name: (t.source_rows, t.target_rows) for t in report.tables}["members"] == (3, 0)
    assert report.avatars_found == ["2.jpg", "9.jpg"]
    assert report.avatars_uploaded == []
    assert "DRY RUN" in report.render()
    assert _pg("SELECT count(*) FROM members")[0][0] == 0
    assert bucket.objects == {} and bucket.created == 0


@needs_postgres
def test_refuses_a_populated_target_unless_truncate(empty_postgres, old_sqlite, monkeypatch):
    command.upgrade(_alembic(PG_URL, monkeypatch), "head")
    _run(old_sqlite)

    with pytest.raises(script.MigrationError, match="already contain rows"):
        _run(old_sqlite)
    with pytest.raises(script.MigrationError, match="already contain rows"):
        _run(old_sqlite, dry_run=True)

    _pg("INSERT INTO members (name, colour) VALUES ('Extra', '#555555')")
    report = _run(old_sqlite, truncate=True)
    assert report.committed
    assert _pg("SELECT array_agg(id ORDER BY id) FROM members")[0][0] == [2, 5, 9]


@needs_postgres
def test_requires_the_schema_to_exist(empty_postgres, old_sqlite):
    with pytest.raises(script.MigrationError, match="alembic upgrade head"):
        _run(old_sqlite)


@needs_postgres
def test_failed_avatar_upload_rolls_the_database_back(empty_postgres, old_sqlite, avatar_dir, monkeypatch):
    command.upgrade(_alembic(PG_URL, monkeypatch), "head")
    from app.core.storage import AvatarStorageError

    with pytest.raises(AvatarStorageError):
        _run(old_sqlite, avatar_dir=avatar_dir, avatar_store=Bucket(fail_uploads=True).store())
    assert _pg("SELECT count(*) FROM members")[0][0] == 0


@needs_postgres
def test_avatars_without_storage_configured_is_an_error(empty_postgres, old_sqlite, avatar_dir, monkeypatch):
    command.upgrade(_alembic(PG_URL, monkeypatch), "head")
    with pytest.raises(script.MigrationError, match="SUPABASE_URL"):
        _run(old_sqlite, avatar_dir=avatar_dir)
    assert _pg("SELECT count(*) FROM members")[0][0] == 0


# --- parts that need no Postgres -------------------------------------------------


def test_dry_run_without_a_target_reports_the_source(old_sqlite, avatar_dir):
    report = asyncio.run(script.migrate(old_sqlite, None, avatar_dir=avatar_dir, dry_run=True))
    assert {t.name: t.source_rows for t in report.tables}["tasks"] == 3
    assert report.avatars_found == ["2.jpg", "9.jpg"]
    members = next(t for t in report.tables if t.name == "members")
    assert members.max_id == 9
    assert "avatar_key" in members.note


def test_over_long_values_are_reported_before_anything_is_written(old_sqlite):
    db = sqlite3.connect(old_sqlite)
    db.execute("UPDATE members SET name = ? WHERE id = 5", ("x" * 101,))
    db.commit()
    db.close()
    with pytest.raises(script.MigrationError, match=r"members\.name \(row 5\) is 101 characters"):
        asyncio.run(script.migrate(old_sqlite, None, dry_run=True))


def test_rejects_missing_file_and_non_postgres_target(tmp_path, old_sqlite):
    with pytest.raises(script.MigrationError, match="not found"):
        asyncio.run(script.migrate(tmp_path / "nope.db", None, dry_run=True))
    with pytest.raises(script.MigrationError, match="must point at Postgres"):
        asyncio.run(script.migrate(old_sqlite, "sqlite+aiosqlite:///x.db"))
    with pytest.raises(script.MigrationError, match="DATABASE_URL is not set"):
        asyncio.run(script.migrate(old_sqlite, None))


def test_cli_dry_run_prints_a_report_and_no_secrets(old_sqlite, avatar_dir, monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "super-secret-key")
    monkeypatch.setenv("SUPABASE_URL", "https://ref.supabase.co")
    code = script.main(["--sqlite", str(old_sqlite), "--avatars", str(avatar_dir), "--dry-run"])
    out = capsys.readouterr().out
    assert code == 0
    assert "members" in out and "DRY RUN" in out
    assert "super-secret-key" not in out
