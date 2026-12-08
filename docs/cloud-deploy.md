# Cloud deployment: Vercel + Supabase

This runs Woodcote/HomeOS without a home server:

| Part | Where | Notes |
| --- | --- | --- |
| Frontend (Vite build) | Vercel static files | built from `frontend/` |
| API (FastAPI) | one Vercel Python function, `api/index.py` | handles every `/api/*` path |
| Access gate | Vercel Routing Middleware, `middleware.ts` | signed device cookie |
| Database | Supabase Postgres via the Supavisor pooler | transaction mode, port 6543 |
| Avatars | Supabase Storage, private bucket `avatars` | proxied through the API |
| Scheduled jobs | Supabase `pg_cron` + `pg_net` → `POST /api/cron/tick` | every 15 minutes |
| Keep-alive / health | Vercel cron → `GET /api/health` | once a day |

The Docker Compose setup still works and is unchanged in spirit; see
[Running locally](#running-locally).

## How the pieces fit

```
browser ──► Vercel edge ──► middleware.ts ──► static files (frontend/dist)
                                 │
                                 └──────────► /api/*  ──rewrite──► api/index.py (FastAPI)
                                                                        │
Supabase pg_cron ── POST /api/cron/tick (Bearer CRON_SECRET) ───────────┤
Vercel cron ─────── GET  /api/health    (Bearer CRON_SECRET) ───────────┤
                                                                        ▼
                                                     Supabase Postgres + Storage
```

- `vercel.json` sets the build (`npm ci && npm ci --prefix frontend`, then
  `npm run build --prefix frontend`, output `frontend/dist`), rewrites `/api/(.*)`
  to the function and everything else to `index.html`, adds
  `X-Robots-Tag: noindex, nofollow` to every response, serves `index.html` with
  `Cache-Control: no-cache`, pins the function to London (`lhr1`, next to the
  database) and declares the daily cron.
- `api/index.py` puts `backend/` on the import path and exposes the FastAPI
  `app`. Its dependencies are the root `requirements.txt`, which a test keeps in
  step with `backend/pyproject.toml`.
- There is no in-process scheduler any more. Weather, news and prayer times are
  fetched on request and cached in the `api_cache` table.

> **Why not Vercel "Services"?** Vercel's docs now point multi-service projects
> at the `services` key in `vercel.json`. At the time of writing it is in Beta
> and its docs do not say how it interacts with root Routing Middleware or
> `crons`, both of which this deployment depends on. The `api/` directory
> function plus rewrites is long-standing documented behaviour, so that is what
> is used here.

## Environment variables

Set these in Vercel → Project → Settings → Environment Variables. None of them
is prefixed `VITE_`, so none reaches the browser bundle; the frontend only calls
relative `/api` paths.

| Variable | Required | Read by | What it is |
| --- | --- | --- | --- |
| `DATABASE_URL` | yes | API | Supabase pooler URL, **transaction mode, port 6543**. `postgres://` or `postgresql://`; `?sslmode=require` is understood. |
| `DEVICE_COOKIE_SECRET` | yes | middleware + API | HMAC key for the device cookie. Without it the deployment refuses every request (503). |
| `PAIRING_TOKEN` | yes | middleware | Token for `/pair?token=…`. Without it nobody can pair. |
| `CRON_SECRET` | yes | middleware + API | Bearer secret for `/api/cron/tick` and `/api/health`. Vercel cron sends it automatically. |
| `SUPABASE_URL` | for avatars | API | `https://<project-ref>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | for avatars | API | Service-role (secret) key. Server-side only. |
| `APP_PUBLIC_URL` | yes | API | Public origin with no path or trailing slash, e.g. `https://woodcote.example`. Used for OAuth redirects. |
| `WEATHER_LATITUDE` | optional | API | Default `49.4371` (Woodcote, St Martin, Guernsey). Also used for prayer times. |
| `WEATHER_LONGITUDE` | optional | API | Default `-2.5561`. |
| `WEATHER_LOCATION_NAME` | optional | API | Label shown on the weather card and Weather tab. Default `Woodcote, Guernsey`. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | optional | API | Gmail connector. |
| `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET` | optional | API | Outlook connector. |

Less common: `AVATAR_BUCKET` (default `avatars`), `WEATHER_CACHE_MINUTES`
(default 30), `NEWS_CACHE_MINUTES` (default 15), `DEBUG` (defaults to off on
Vercel).

Generate the three secrets separately; do not reuse one value:

```bash
openssl rand -hex 32   # DEVICE_COOKIE_SECRET
openssl rand -hex 32   # PAIRING_TOKEN  (hex, so it is safe in a URL)
openssl rand -hex 32   # CRON_SECRET
```

Vercel bakes environment variables into a deployment when it is built, so
**changing a variable needs a redeploy** before it takes effect.

### `DATABASE_URL` format

```
postgres://woodcote_app.<project-ref>:<password>@aws-1-eu-west-2.pooler.supabase.com:6543/postgres?sslmode=require
```

- Port **6543** is the transaction pooler: right for serverless, where each
  invocation opens a short-lived connection. The app therefore connects with
  asyncpg's statement cache off (`statement_cache_size=0`,
  `prepared_statement_cache_size=0`, unique prepared statement names) and
  SQLAlchemy's `NullPool`.
- URL-encode special characters in the password (`@` → `%40`, `/` → `%2F`).
- Run migrations through the **session** pooler on port **5432** instead (DDL
  and transaction pooling do not mix well); see below.

### OAuth redirect URIs

Register these exactly, with your real origin:

| Provider | Console | Redirect URI |
| --- | --- | --- |
| Google | Google Cloud Console → OAuth client (Web application) | `{APP_PUBLIC_URL}/api/v1/email/callback/gmail` |
| Microsoft | Entra → App registration → Web redirect URI | `{APP_PUBLIC_URL}/api/v1/email/callback/outlook` |

The callback is behind the access gate like everything else, so connect a
mailbox from a device that is already paired. (This is why the cookie is
`SameSite=Lax` rather than `Strict`: the provider's redirect back is a
cross-site top-level navigation, and `Strict` would withhold the cookie.)

## Database

### Role and row level security

The app connects as `woodcote_app`, the role that **owns** the tables. The
migration `f3c8d0e5b2a1` enables row level security on every table in the schema
(including `alembic_version`) and creates **no policies**:

- Supabase's `anon` and `authenticated` roles (the auto-generated REST API) can
  therefore read and write nothing.
- A table owner is not subject to RLS unless it is forced, and it is not, so the
  app keeps full access.

A migration that adds a table later must enable RLS on it too. The Postgres test
suite fails if a table is missed.

### Running migrations

From the repository root, against the **session** pooler (port 5432).
`scripts/alembic_pgenv.py` assembles the connection string from `PG*` variables
in memory and never prints it:

```bash
docker run --rm --env-file ~/.config/woodcote/staging.env \
  -e PGHOST=aws-1-eu-west-2.pooler.supabase.com -e PGPORT=5432 \
  -v "$PWD":/w:ro python:3.12-slim sh -c '
    cp -r /w/backend /w/scripts /tmp/ && cd /tmp &&
    pip install -q --root-user-action=ignore ./backend &&
    python scripts/alembic_pgenv.py upgrade head'
```

The env file holds `PGUSER`, `PGPASSWORD`, `PGDATABASE` and `PGSSLMODE`. Keep it
outside the repository.

Verify:

```bash
docker run --rm --env-file ~/.config/woodcote/staging.env \
  -e PGHOST=aws-1-eu-west-2.pooler.supabase.com -e PGPORT=5432 postgres:17-alpine \
  psql -c "select tablename, tableowner, rowsecurity from pg_tables where schemaname = 'public' order by 1"
```

### Moving existing data across

`scripts/migrate_sqlite_to_postgres.py` copies a SQLite `homeos.db` and the
avatar files into an already-migrated Postgres database and the storage bucket.
It preserves ids, resets the id sequences, verifies the row count of every table
and commits only if everything matched. Start with `--dry-run`:

```bash
# Copy the data out of the running Docker volume first (read-only for the app):
docker compose cp backend:/app/data/homeos.db ./export/homeos.db
docker compose cp backend:/app/data/avatars   ./export/avatars

docker run --rm --env-file <env file with DATABASE_URL, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY> \
  -v "$PWD":/w -w /w python:3.12-slim sh -c '
    pip install -q --root-user-action=ignore ./backend &&
    python scripts/migrate_sqlite_to_postgres.py \
      --sqlite export/homeos.db --avatars export/avatars --dry-run'
```

Drop `--dry-run` to write. `--truncate` empties the target tables first (needed
for a re-run); `--skip-avatars` copies the database only. The cached weather and
news (`api_cache`) are not copied. The script creates the `avatars` bucket as a
private bucket if it does not exist.

## Avatars

Create a **private** bucket called `avatars` in Supabase Storage (or let the
migration script create it). Uploads are cropped and re-encoded to a 256px JPEG
by the API and stored as `<member id>.jpg`. Browsers never talk to Supabase:
`GET /api/v1/members/{id}/avatar` fetches the object server-side with the
service-role key and returns the bytes, so the bucket stays private and no
Supabase key or URL appears in the frontend.

If `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` are missing on Vercel, avatar
upload fails with a clear `503` and everything else keeps working. Locally and
in Docker, avatars stay on the filesystem under `data/avatars`.

## Access gate and pairing

Every request passes through `middleware.ts` first. Without a valid device
cookie a page request gets a minimal `401` page and an API request gets
`401 {"error": "Unauthorised"}`. FastAPI repeats the same check as defence in
depth.

The cookie:

- name `__Host-woodcote-device`, `HttpOnly; Secure; SameSite=Lax; Path=/`,
  `Max-Age` 400 days (the longest browsers allow);
- value `v1.<issued-at>.<HMAC-SHA256>` keyed with `DEVICE_COOKIE_SECRET`. It
  holds no personal data and cannot be forged without the secret.

Public without a cookie: `/robots.txt` (`Disallow: /`), `/manifest.json` and the
two app icons. Browsers fetch the manifest and icons without credentials when a
site is added to a home screen; they reveal only the app's name.

### Pairing a device

1. On the device, open `https://<your-host>/pair?token=<PAIRING_TOKEN>`.
2. The middleware checks the token in constant time, sets the cookie and
   redirects to `/`.
3. The device stays paired for 400 days, then needs pairing again.

A wrong or missing token gets a `401` page and no cookie. That page includes a
small form for typing the token, which is how you pair an installed home-screen
web app that has no address bar (iOS gives a home-screen app its own cookie jar,
separate from Safari's).

The token appears in the URL, so treat it as single-purpose: after pairing your
devices, rotate `PAIRING_TOKEN` (or blank it, which disables pairing entirely)
and redeploy.

### Rotating secrets

| To… | Do this |
| --- | --- |
| Sign **every** device out | Change `DEVICE_COOKIE_SECRET`, redeploy. All existing cookies stop verifying. Pair again. |
| Stop new pairings | Change or blank `PAIRING_TOKEN`, redeploy. Paired devices are unaffected. |
| Rotate the cron secret | Change `CRON_SECRET`, redeploy, **and** update the bearer in the `pg_cron` job (below). Until both match, ticks get `401`. |
| Rotate the service-role key | Rotate in Supabase, update `SUPABASE_SERVICE_ROLE_KEY`, redeploy. |
| Rotate the database password | Change the `woodcote_app` password, update `DATABASE_URL`, redeploy. |

There is no per-device revocation: the cookie carries no device identifier. To
remove one lost device, rotate `DEVICE_COOKIE_SECRET` and pair the others again.

## Scheduled jobs

### What the tick does

`POST /api/cron/tick` with `Authorization: Bearer <CRON_SECRET>` (anything else
gets `401`). In Europe/London time it runs whatever is due and not yet done:

| Job | Due from | Slot |
| --- | --- | --- |
| `weekly_task_rotation` | Monday 00:00 | the Monday's date |
| `daily_recurrence_reset` | 00:01 | the date |
| `daily_prayer_refresh` | 01:00 | the date |
| `daily_cleanup` | 02:00 | the date |
| `email_sync` | every tick | the minute |

Each run is recorded in `cron_runs` under a unique `(job, slot)`. A tick claims
a slot by inserting that row, so two ticks at once cannot both run a job, calling
it twice does nothing the second time, and a slot that was missed (an outage, a
paused project) is picked up by the next tick. The response lists what `ran`,
was `skipped` or `failed`; a failed job releases its slot and is retried on the
next tick.

Two details worth knowing:

- The **first tick ever** records the current week's rotation as a `baseline`
  instead of running it if Monday 00:00 was more than six hours ago, so going
  live mid-week does not shuffle the chores a second time.
- A late recurrence reset only un-ticks tasks completed *before* the start of
  the day/week/month, so catching up at 09:00 does not undo what was ticked at
  08:00.

### The 15-minute tick: Supabase `pg_cron` + `pg_net`

Vercel's Hobby plan runs a cron at most once a day, so the frequent tick comes
from the database. In the Supabase SQL editor (as `postgres`):

```sql
create extension if not exists pg_cron;
create extension if not exists pg_net;

-- Keep the secret in Vault rather than in the job text.
select vault.create_secret('<CRON_SECRET>', 'woodcote_cron_secret');

select cron.schedule(
  'woodcote-tick',
  '*/15 * * * *',
  $$
  select net.http_post(
    url := 'https://<YOUR-PRODUCTION-HOST>/api/cron/tick',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'Authorization', 'Bearer ' || (
        select decrypted_secret from vault.decrypted_secrets
        where name = 'woodcote_cron_secret'
      )
      -- Preview deployments only (they sit behind Vercel Deployment Protection):
      -- , 'x-vercel-protection-bypass', '<VERCEL_AUTOMATION_BYPASS_SECRET>'
    ),
    body := '{}'::jsonb,
    timeout_milliseconds := 60000
  );
  $$
);
```

Useful afterwards:

```sql
select jobname, schedule, active from cron.job;
select status, return_message, start_time from cron.job_run_details order by start_time desc limit 5;
select status_code, content::text, created from net._http_response order by created desc limit 5;
select cron.unschedule('woodcote-tick');           -- stop it
select vault.update_secret(id, '<NEW_CRON_SECRET>') -- after rotating CRON_SECRET
  from vault.secrets where name = 'woodcote_cron_secret';
```

`pg_cron` schedules are in UTC, which does not matter for `*/15`: the tick
itself decides what is due in London time, including across BST changes.

To point the job at a **preview** deployment, use that deployment's URL and
uncomment the `x-vercel-protection-bypass` header with the project's
"Protection Bypass for Automation" secret (Vercel → Project → Settings →
Deployment Protection). The header gets the request past Vercel's own
protection; the bearer is still required by the app.

### The daily Vercel cron

`vercel.json` schedules `GET /api/health` at `0 6 * * *` (UTC). Vercel sends
`Authorization: Bearer <CRON_SECRET>` automatically when that variable is set,
which the gate accepts on this path. The endpoint runs `SELECT 1` and returns
`{"status": "ok", "db": "ok"}` (or `503` with `"db": "error"`).

**Vercel cron jobs only run on production deployments.** Previews never trigger
them. On Hobby the run can land any time within the hour.

## Setting it up

1. **Supabase**: create the project; create the `woodcote_app` role and make it
   the owner of the `public` schema's tables (run the migrations *as* that
   role). Note the pooler host from *Connect*.
2. **Migrate** the empty database (above), then import data if you have any.
3. **Storage**: create the private `avatars` bucket.
4. **Vercel**: import the repository as one project with the **repository root**
   as its root directory. `vercel.json` supplies the framework, commands and
   output directory; leave the dashboard overrides empty.
5. Add the environment variables, deploy, then open `/pair?token=…` on each
   device.
6. Schedule the `pg_cron` tick.
7. Check: `curl -H "Authorization: Bearer $CRON_SECRET" https://<host>/api/health`
   returns `{"status":"ok","db":"ok"}`, and
   `curl -X POST -H "Authorization: Bearer $CRON_SECRET" https://<host>/api/cron/tick`
   returns the job list.

On the first deployment also confirm that a paired browser can load
`/api/v1/members` (i.e. the `/api/(.*)` rewrite hands FastAPI the original path)
before relying on it.

## Free-tier notes

Limits change; check the providers' pricing pages. At the time of writing:

- **Vercel Hobby** is for personal, non-commercial use. Cron jobs run at most
  once a day with roughly one-hour precision, and only on production. Functions
  may run for up to 300 seconds; this project caps its function at 60.
- **Supabase Free** pauses a project after about a week without activity. The
  daily health check queries the database, and the 15-minute tick does too, so a
  working deployment does not go idle. If the project *is* paused, the tick
  stops with it (it lives in the database); restore the project in the dashboard
  and the next tick catches up.
- Supabase Free has a modest database and storage allowance. This app's data is
  small: avatars are 256px JPEGs, cached feeds are purged after two days, and
  `cron_runs` rows after sixty.
- The pooler limits concurrent client connections. Each request opens and closes
  its own connection, so a dashboard or two is well within it.
- Every avatar image is served by the function (cached by the browser for five
  minutes), so avatars count towards function invocations.

## Running locally

Nothing about local use needs Vercel or Supabase.

```bash
docker compose up --build -d      # http://localhost
```

Compose still runs FastAPI + SQLite behind nginx. A small `ticker` service
replaces the old in-process scheduler by posting to `/api/cron/tick` every 15
minutes with `CRON_SECRET` (which defaults to a local value). With
`DEVICE_COOKIE_SECRET` unset, the API gate is off, as before.

Without Docker: `uvicorn app.main:app --reload` in `backend/` and `npm run dev`
in `frontend/` (see `docs/DEVELOPMENT.md`). Trigger jobs by hand with
`curl -X POST -H "Authorization: Bearer $CRON_SECRET" localhost:8000/api/cron/tick`.

To develop against Postgres, set `DATABASE_URL` to any Postgres URL and run
`alembic upgrade head`.

### Tests

```bash
# Backend, SQLite
docker run --rm -e TZ=Europe/London -v "$PWD":/w -w /w/backend python:3.12-slim \
  sh -c 'pip install -q ".[dev]" && pytest'

# Backend, Postgres (also runs the Alembic, RLS and data-migration tests)
docker network create woodcote-test-net
docker run -d --name woodcote-test-pg --network woodcote-test-net \
  -e POSTGRES_PASSWORD=test postgres:17
docker run --rm --network woodcote-test-net -e TZ=Europe/London \
  -e DATABASE_URL='postgres://postgres:test@woodcote-test-pg/postgres?sslmode=disable' \
  -v "$PWD":/w -w /w/backend python:3.12-slim sh -c 'pip install -q ".[dev]" && pytest'

# Routing Middleware
docker run --rm -v "$PWD":/w -w /w node:22 sh -c 'npm ci && npm run typecheck && npm test'

# Frontend
docker run --rm -v "$PWD":/w -w /w/frontend node:22 \
  sh -c 'npm ci && npm run lint && npx tsc -b && npm run build && npm test'
```

The Postgres run drops and recreates the `public` schema of the database it is
pointed at. Only ever aim it at a throwaway container.
