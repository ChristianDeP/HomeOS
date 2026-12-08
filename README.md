# HomeOS

A self-hosted family operating system for a kitchen touchscreen. Manages household tasks, notes, weather, news, prayer times, bin collections, birthdays, and an optional email schedule from a single shared display.

## Screenshots

<p align="center">
  <img src="docs/screenshots/dashboard.jpeg" width="380" alt="Dashboard with weather, news headlines, schedule and calendar" />
  <img src="docs/screenshots/dashboard-scrolled.jpeg" width="380" alt="Dashboard scrolled to tasks and notes" />
</p>

<p align="center">
  <img src="docs/screenshots/calendar.jpeg" width="380" alt="Calendar" />
  <img src="docs/screenshots/tasks.jpeg" width="380" alt="Tasks" />
</p>

<p align="center">
  <img src="docs/screenshots/settings.jpeg" width="380" alt="Settings with household members and email" />
</p>

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS
- **Backend:** Python 3.12, FastAPI, SQLAlchemy, SQLite
- **Infrastructure:** Docker, Docker Compose
- **Target Device:** Linux Mini PC + touchscreen display

## Quick Start

```bash
git clone https://github.com/danialkhilji/HomeOS.git
cd HomeOS
cp .env.example .env
docker compose up --build
```

Open `http://localhost`.

## Time

The header shows **UK time only** (`Europe/London`). The date, prayer highlight, schedule, weather hours, and tides all use UK time.

## Weather

The default location is **Woodcote, Guernsey** (St Martin, GY4 6SA; latitude `49.4371`, longitude `-2.5561`). The dashboard and Weather tab label it "Woodcote, Guernsey". Change `WEATHER_LATITUDE`, `WEATHER_LONGITUDE`, and `WEATHER_LOCATION_NAME` in `.env` if you need somewhere else. Prayer times use the same coordinates.

The Weather tab shows outside temperature, wind strength and direction, hourly chance of rain, and tide times/heights. Forecast data comes from the **Open-Meteo Forecast API**. Tide extrema are derived from the **Open-Meteo Marine API** (`sea_level_height_msl`, Meteo-France SMOC). Neither needs an API key. Tap the weather box on the dashboard, or swipe from News, to open the Weather tab.

## News

The News tab and the dashboard news box pull real headlines from:

- BBC News top stories RSS: `https://feeds.bbci.co.uk/news/rss.xml`
- The Guardian UK RSS: `https://www.theguardian.com/uk/rss`

No API key. Matching stories are clustered so one card can list both sources. Short summaries are taken from the publishers' own feed descriptions — nothing is invented. Tap the news box, or swipe from Weather, to open the News tab.

## Email connector

Optional. HomeOS runs fully with no inbox connected.

When you connect Gmail or Outlook, HomeOS reads new mail every 15 minutes and adds **confirmed** events to that day's schedule:

- a booking or reservation confirmation
- an appointment confirmation
- an accepted calendar invite
- a ticket or a flight

Newsletters, marketing, and anything unconfirmed or tentative are skipped. Each event shows its title, the date and time in UK time, the location when the email gives one, and a link back to the message. The same event is never added twice. If the date or time is not explicit, that mail shows up as **Check email: &lt;subject&gt;** on the day it arrived, instead of a guessed time. A clock time with no time zone is read as UK time. A time that names a zone is converted to UK time.

Connecting reads recent mail straight away, then checks again every 15 minutes. Tokens stay in the local SQLite database on this machine. They are not sent to any other service.

### Localhost OAuth (Docker on port 80)

`docker-compose.yml` loads OAuth secrets from your host `.env` via `env_file`. Do not put blank `GOOGLE_*` / `MICROSOFT_*` defaults in the Compose `environment:` block — empty substitutions wipe real values from `.env`.

`APP_PUBLIC_URL` must match the origin you open in the browser (for Docker: `http://localhost`, no path and no trailing slash). The redirect URI Google or Microsoft receives is built from that origin and must match the provider console exactly.

### Gmail

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project and an OAuth consent screen. Add your Google account as a test user while the app is in testing.
2. Create an OAuth client ID of type **Web application**.
3. Add this authorised redirect URI (change the host if you do not open HomeOS at `http://localhost`):

   `http://localhost/api/v1/email/callback/gmail`

4. Put the client id and secret in `.env` (never commit real secrets):

```
APP_PUBLIC_URL=http://localhost
GOOGLE_CLIENT_ID=your-client-id
GOOGLE_CLIENT_SECRET=your-client-secret
```

`APP_PUBLIC_URL` is the address you type in the browser, with no path. Use `http://localhost:5173` when you run the Vite dev server. The redirect URI you register must be `{APP_PUBLIC_URL}/api/v1/email/callback/gmail`.

5. Restart with `docker compose up --build`.
6. Open **Settings → Email** and press **Connect** next to Gmail. Approve read-only access.

### Outlook

1. In [Microsoft Entra](https://entra.microsoft.com/), register an application. Supported accounts can include personal Microsoft accounts.
2. Add a **Web** redirect URI:

   `http://localhost/api/v1/email/callback/outlook`

3. Add a delegated Microsoft Graph permission: **Mail.Read**. Create a client secret.
4. Add it to `.env`:

```
APP_PUBLIC_URL=http://localhost
MICROSOFT_CLIENT_ID=your-application-id
MICROSOFT_CLIENT_SECRET=your-client-secret
```

The redirect URI must be `{APP_PUBLIC_URL}/api/v1/email/callback/outlook`.

5. Restart, then press **Connect** next to Outlook.

### Disconnect and remove

**Disconnect** forgets the mailbox tokens. Events already on the schedule stay until you press **Remove** on each one. Removing an event keeps it from being added again.

## Idle screen

For a wall-mounted kitchen display, HomeOS can take over the full screen after a period of
inactivity (default **4 minutes**). Built-in nature scenes rotate every **5 minutes** with a
crossfade and a gentle pan/zoom; the timer **pauses** when the browser tab is hidden. Tap,
press a key, or scroll to return.

Configure in **Settings → Idle screen**: timeout, upload your own JPG/PNG/WebP images, mix them
with the defaults or use only yours, reorder, remove, or reset. Preferences live in
`localStorage`; uploads are stored in IndexedDB on the device. Credits for bundled photos:
[`frontend/public/idle/CREDITS.md`](frontend/public/idle/CREDITS.md).

## Documentation

- [Deployment Guide](docs/DEPLOYMENT.md) (self-hosted, Docker)
- [Cloud Deployment](docs/cloud-deploy.md) (Vercel + Supabase)
- [Development Guide](docs/DEVELOPMENT.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## License

MIT
