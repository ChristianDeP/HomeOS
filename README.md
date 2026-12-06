# HomeOS

A self-hosted family operating system for a kitchen touchscreen. Manages household tasks, shopping lists, notes, prayer times, bin collections, and birthdays from a single shared display.

## Screenshots

<p align="center">
  <img src="docs/screenshots/dashboard.jpeg" width="380" alt="Dashboard with weather, calendar, prayer times and bin collection" />
  <img src="docs/screenshots/dashboard-scrolled.jpeg" width="380" alt="Dashboard scrolled to tasks, shopping list and notes" />
</p>

<p align="center">
  <img src="docs/screenshots/calendar.jpeg" width="380" alt="Calendar" />
  <img src="docs/screenshots/tasks.jpeg" width="380" alt="Tasks" />
</p>

<p align="center">
  <img src="docs/screenshots/shopping.jpeg" width="380" alt="Shopping" />
  <img src="docs/screenshots/settings.jpeg" width="380" alt="Settings with household members and stores" />
</p>

<p align="center">
  <img src="docs/screenshots/settings-1.jpeg" width="380" alt="Bin collection settings" />
  <img src="docs/screenshots/settings-2.jpeg" width="380" alt="Quick-add items settings" />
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

## World clocks

The header shows four clocks, in this order: **UK**, **New York**, **China**, and **Australia**. Each clock uses that region's time zone, so daylight saving changes on its own. The date, prayer highlight, and schedule stay on UK time (`Europe/London`).

## Weather

The default location is **St Peter Port, Guernsey** (latitude `49.4542`, longitude `-2.5361`). The dashboard labels it Guernsey. Change `WEATHER_LATITUDE`, `WEATHER_LONGITUDE`, and `WEATHER_LOCATION_NAME` in `.env` if you need somewhere else. Prayer times use the same coordinates.

## Email connector

Optional. HomeOS runs fully with no inbox connected.

When you connect Gmail or Outlook, HomeOS reads new mail every 15 minutes and adds **confirmed** events to that day's schedule:

- a booking or reservation confirmation
- an appointment confirmation
- an accepted calendar invite
- a ticket or a flight

Newsletters, marketing, and anything unconfirmed or tentative are skipped. Each event shows its title, the date and time in UK time, the location when the email gives one, and a link back to the message. The same event is never added twice. If the date or time is not explicit, that mail shows up as **Check email: &lt;subject&gt;** on the day it arrived, instead of a guessed time. A clock time with no time zone is read as UK time. A time that names a zone is converted to UK time.

Connecting reads recent mail straight away, then checks again every 15 minutes. Tokens stay in the local SQLite database on this machine. They are not sent to any other service.

### Gmail

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project and an OAuth consent screen. Add your Google account as a test user while the app is in testing.
2. Create an OAuth client ID of type **Web application**.
3. Add this authorised redirect URI (change the host if you do not open HomeOS at `http://localhost`):

   `http://localhost/api/v1/email/callback/gmail`

4. Put the client id and secret in `.env`:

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
MICROSOFT_CLIENT_ID=your-application-id
MICROSOFT_CLIENT_SECRET=your-client-secret
```

The redirect URI must be `{APP_PUBLIC_URL}/api/v1/email/callback/outlook`.

5. Restart, then press **Connect** next to Outlook.

### Disconnect and remove

**Disconnect** forgets the mailbox tokens. Events already on the schedule stay until you press **Remove** on each one. Removing an event keeps it from being added again.

## Documentation

- [Deployment Guide](docs/DEPLOYMENT.md)
- [Development Guide](docs/DEVELOPMENT.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## License

MIT
