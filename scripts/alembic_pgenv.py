#!/usr/bin/env python3
"""Run Alembic with DATABASE_URL built from libpq-style PG* variables.

    PGHOST=... PGPORT=5432 PGUSER=... PGPASSWORD=... PGDATABASE=... PGSSLMODE=require \\
    python scripts/alembic_pgenv.py upgrade head

Lets an env file hold PGUSER / PGPASSWORD / PGDATABASE / PGSSLMODE without a
ready-made connection string. The URL is assembled in memory, handed to Alembic
through the environment of this process only, and never printed.

Use the *session* pooler (port 5432) for migrations, not the transaction pooler.
"""

import os
import sys
from pathlib import Path
from urllib.parse import quote

BACKEND = Path(__file__).resolve().parent.parent / "backend"
REQUIRED = ("PGHOST", "PGUSER", "PGPASSWORD", "PGDATABASE")


def main() -> int:
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        print("error: missing environment variables: " + ", ".join(missing), file=sys.stderr)
        return 2
    env = os.environ
    os.environ["DATABASE_URL"] = (
        f"postgresql://{quote(env['PGUSER'], safe='')}:{quote(env['PGPASSWORD'], safe='')}"
        f"@{env['PGHOST']}:{env.get('PGPORT', '5432')}/{quote(env['PGDATABASE'], safe='')}"
        f"?sslmode={env.get('PGSSLMODE', 'require')}"
    )
    os.environ.setdefault("DEBUG", "False")  # no SQL echo

    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    from alembic.config import main as alembic_main

    return alembic_main(argv=sys.argv[1:] or ["current"]) or 0


if __name__ == "__main__":
    raise SystemExit(main())
