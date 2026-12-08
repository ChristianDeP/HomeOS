"""DATABASE_URL handling for Supabase (Supavisor transaction pooler) and SQLite."""

from sqlalchemy.pool import NullPool

from app.core.database import build_engine, normalise_database_url


def test_postgres_scheme_becomes_asyncpg():
    for raw in (
        "postgres://u:p@db.example.com:6543/postgres",
        "postgresql://u:p@db.example.com:6543/postgres",
        "postgresql+asyncpg://u:p@db.example.com:6543/postgres",
        "postgresql+psycopg2://u:p@db.example.com:6543/postgres",
    ):
        url, _ = normalise_database_url(raw)
        assert url.drivername == "postgresql+asyncpg"
        assert url.host == "db.example.com"
        assert url.port == 6543


def test_prepared_statement_caches_are_disabled_for_the_pooler():
    _, args = normalise_database_url("postgres://u:p@h:6543/postgres")
    assert args["statement_cache_size"] == 0
    assert args["prepared_statement_cache_size"] == 0
    names = {args["prepared_statement_name_func"]() for _ in range(50)}
    assert len(names) == 50


def test_sslmode_is_moved_out_of_the_query_string():
    url, args = normalise_database_url("postgres://u:p@h:6543/postgres?sslmode=require")
    assert "sslmode" not in url.query
    assert args["ssl"] == "require"

    url, args = normalise_database_url("postgres://u:p@h/db?sslmode=verify-full&pgbouncer=true")
    assert dict(url.query) == {}
    assert args["ssl"] == "verify-full"

    _, args = normalise_database_url("postgres://u:p@h/db?sslmode=disable")
    assert args["ssl"] is False

    _, args = normalise_database_url("postgres://u:p@h/db")
    assert "ssl" not in args


def test_password_with_special_characters_survives():
    url, _ = normalise_database_url("postgres://user.ref:p%40ss%2Fw%3Ard@h:6543/postgres")
    assert url.username == "user.ref"
    assert url.password == "p@ss/w:rd"


def test_postgres_engine_uses_nullpool():
    engine = build_engine("postgres://u:p@h:6543/postgres?sslmode=require")
    assert isinstance(engine.pool, NullPool)
    assert engine.dialect.name == "postgresql"


def test_sqlite_url_is_left_alone():
    url, args = normalise_database_url("sqlite+aiosqlite:///./homeos.db")
    assert url.drivername == "sqlite+aiosqlite"
    assert args == {}
