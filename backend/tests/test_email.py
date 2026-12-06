from datetime import datetime, timezone
from email.message import EmailMessage

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.database import Base, async_session_factory, engine
from app.main import app
from app.modules.email import gmail, outlook
from app.modules.email.parser import InboundEmail, extract_events, inbound_from_rfc822
from app.modules.email.service import ingest_emails

HARBOUR_BODY = """Your reservation is confirmed.

Date: 15 December 2026
Time: 19:30
Location: Harbour Cafe, St Peter Port
"""

DENTIST_ICS = """BEGIN:VCALENDAR
METHOD:REPLY
BEGIN:VEVENT
UID:dentist-1@example.com
DTSTART:20260815T140000Z
SUMMARY:Dentist
  appointment
LOCATION:High Street
STATUS:CONFIRMED
ATTENDEE;PARTSTAT=ACCEPTED:mailto:me@example.com
END:VEVENT
END:VCALENDAR
"""

TENTATIVE_ICS = """BEGIN:VCALENDAR
METHOD:REQUEST
BEGIN:VEVENT
UID:maybe-1@example.com
DTSTART:20261215T190000Z
SUMMARY:Maybe dinner
STATUS:CONFIRMED
ATTENDEE;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:me@example.com
END:VEVENT
END:VCALENDAR
"""

FLIGHT_ICS = """BEGIN:VCALENDAR
METHOD:PUBLISH
BEGIN:VEVENT
UID:flight-ba123@example.com
DTSTART;TZID=America/New_York:20261215T200000
SUMMARY:Flight BA123
LOCATION:JFK
STATUS:CONFIRMED
END:VEVENT
END:VCALENDAR
"""


def _email(**overrides) -> InboundEmail:
    base = dict(
        provider="gmail",
        message_id="msg-1",
        subject="Booking confirmation — Harbour Cafe",
        from_address="bookings@harbour.example",
        received_at=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
        body_text=HARBOUR_BODY,
        ics_parts=[],
        headers={},
        source_url="https://mail.google.com/mail/u/0/#all/msg-1",
    )
    base.update(overrides)
    return InboundEmail(**base)


@pytest.fixture(autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


def test_booking_confirmation_lands_on_the_stated_uk_time():
    events = extract_events(_email())
    assert len(events) == 1
    event = events[0]
    assert event.needs_review is False
    assert event.event_date.isoformat() == "2026-12-15"
    assert event.event_time == "19:30"
    assert event.title == "Booking confirmation — Harbour Cafe"
    assert event.location == "Harbour Cafe, St Peter Port"
    assert event.source_url.endswith("msg-1")


def test_same_confirmation_parsed_twice_has_one_dedup_key():
    first = extract_events(_email())
    second = extract_events(_email(message_id="msg-2", source_url="https://mail.google.com/mail/u/0/#all/msg-2"))
    assert first[0].dedup_key == second[0].dedup_key
    assert first[0].fingerprint == second[0].fingerprint


def test_est_departure_converts_to_london():
    events = extract_events(
        _email(
            message_id="flight-text",
            subject="Flight confirmation BA456",
            body_text="Your flight is confirmed.\nDeparture: 15 December 2026 at 8:00 PM EST\n",
            source_url="https://mail.google.com/mail/u/0/#all/flight-text",
        )
    )
    assert len(events) == 1
    assert events[0].event_date.isoformat() == "2026-12-16"
    assert events[0].event_time == "01:00"


def test_edt_converts_across_british_summer_time():
    events = extract_events(
        _email(
            message_id="summer",
            subject="Appointment confirmation",
            body_text="Your appointment is confirmed for 15 July 2026 at 2:30 PM EDT.\n",
        )
    )
    assert len(events) == 1
    assert events[0].event_date.isoformat() == "2026-07-15"
    assert events[0].event_time == "19:30"


def test_unclear_confirmation_becomes_a_check_email_item_on_the_london_day():
    events = extract_events(
        _email(
            message_id="unclear",
            subject="Booking confirmation",
            body_text="Your booking is confirmed. We will send the time later.",
            received_at=datetime(2026, 7, 6, 23, 30, tzinfo=timezone.utc),
        )
    )
    assert len(events) == 1
    assert events[0].needs_review is True
    assert events[0].title == "Check email: Booking confirmation"
    assert events[0].event_time is None
    assert events[0].event_date.isoformat() == "2026-07-07"


def test_ambiguous_timezone_is_not_guessed():
    events = extract_events(
        _email(
            subject="Reservation confirmed",
            body_text="Your reservation is confirmed for 15 December 2026 at 7:30 PM CST.",
        )
    )
    assert len(events) == 1
    assert events[0].needs_review is True
    assert events[0].title.startswith("Check email:")
    assert events[0].event_time is None


def test_two_different_times_are_not_guessed():
    events = extract_events(
        _email(
            subject="Booking confirmation",
            body_text=(
                "Your booking is confirmed.\n"
                "Date: 15 December 2026\n"
                "Time: 19:30\n"
                "Also mentioned 16 December 2026 at 09:00.\n"
            ),
        )
    )
    assert len(events) == 1
    assert events[0].needs_review is True


def test_newsletter_is_skipped():
    events = extract_events(
        _email(
            subject="Weekly newsletter: 20% off flights",
            body_text="Your flight deals are here. Unsubscribe any time.",
            headers={"List-Unsubscribe": "<mailto:bye@example.com>", "Precedence": "bulk"},
        )
    )
    assert events == []


def test_pending_reservation_is_skipped():
    events = extract_events(
        _email(
            subject="Reservation pending confirmation",
            body_text="Your reservation is awaiting confirmation for 15 December 2026 at 19:30.",
        )
    )
    assert events == []


def test_unaccepted_invite_is_skipped():
    events = extract_events(
        _email(
            subject="Invitation: Maybe dinner",
            body_text="You have been invited.",
            ics_parts=[TENTATIVE_ICS],
        )
    )
    assert events == []


def test_accepted_invite_converts_utc_to_london_summer_time():
    events = extract_events(
        _email(
            subject="Accepted: Dentist",
            body_text="You accepted this invitation.",
            ics_parts=[DENTIST_ICS],
        )
    )
    assert len(events) == 1
    assert events[0].title == "Dentist appointment"
    assert events[0].event_date.isoformat() == "2026-08-15"
    assert events[0].event_time == "15:00"
    assert events[0].location == "High Street"
    assert events[0].dedup_key == "ics:dentist-1@example.com"


def test_published_flight_uses_the_airports_zone():
    events = extract_events(
        _email(
            subject="Flight confirmation BA123",
            body_text="Your flight is confirmed. See the attached ticket.",
            ics_parts=[FLIGHT_ICS],
        )
    )
    assert len(events) == 1
    assert events[0].title == "Flight BA123"
    assert events[0].event_date.isoformat() == "2026-12-16"
    assert events[0].event_time == "01:00"
    assert events[0].location == "JFK"


def test_rfc822_confirmation_is_read_from_the_message():
    message = EmailMessage()
    message["Subject"] = "Booking confirmation — Harbour Cafe"
    message["From"] = "Bookings <bookings@harbour.example>"
    message["Date"] = "Tue, 01 Dec 2026 10:00:00 +0000"
    message.set_content(HARBOUR_BODY)
    inbound = inbound_from_rfc822(
        provider="gmail",
        message_id="raw-1",
        raw=message.as_bytes(),
        source_url="https://mail.google.com/mail/u/0/#all/raw-1",
        received_fallback=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )
    events = extract_events(inbound)
    assert len(events) == 1
    assert events[0].event_date.isoformat() == "2026-12-15"
    assert events[0].event_time == "19:30"


def test_gmail_and_outlook_scopes_are_read_only(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "google-client")
    monkeypatch.setattr(settings, "MICROSOFT_CLIENT_ID", "ms-client")
    monkeypatch.setattr(settings, "APP_PUBLIC_URL", "http://localhost")

    gmail_url = gmail.authorize_url("state-1")
    assert "gmail.readonly" in gmail_url
    assert "gmail.modify" not in gmail_url
    assert "gmail.send" not in gmail_url
    assert "callback%2Fgmail" in gmail_url

    outlook_url = outlook.authorize_url("state-2")
    assert "Mail.Read" in outlook_url
    assert "Mail.ReadWrite" not in outlook_url
    assert "Mail.Send" not in outlook_url
    assert "callback%2Foutlook" in outlook_url


@pytest.mark.asyncio
async def test_confirmation_is_added_to_the_right_day_exactly_once(client):
    message = _email()
    async with async_session_factory() as session:
        assert await ingest_emails(session, [message]) == 1
        assert await ingest_emails(session, [message]) == 0
        duplicate = _email(message_id="forwarded-copy")
        assert await ingest_emails(session, [duplicate]) == 0
        await session.commit()

    response = await client.get("/api/v1/calendar/by-date?date=2026-12-15")
    assert response.status_code == 200
    events = response.json()["events"]
    assert len(events) == 1
    assert events[0]["title"] == "Booking confirmation — Harbour Cafe"
    assert events[0]["time"] == "19:30"
    assert events[0]["location"] == "Harbour Cafe, St Peter Port"
    assert events[0]["source_url"].endswith("msg-1")

    other_day = await client.get("/api/v1/calendar/by-date?date=2026-12-16")
    assert other_day.json()["events"] == []

    listed = await client.get("/api/v1/email/events")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    removed = await client.delete(f"/api/v1/email/events/{events[0]['id']}")
    assert removed.status_code == 200

    after = await client.get("/api/v1/calendar/by-date?date=2026-12-15")
    assert after.json()["events"] == []

    async with async_session_factory() as session:
        assert await ingest_emails(session, [message]) == 0
        await session.commit()
    still_gone = await client.get("/api/v1/calendar/by-date?date=2026-12-15")
    assert still_gone.json()["events"] == []
    recent = await client.get("/api/v1/email/events")
    assert recent.json() == []


@pytest.mark.asyncio
async def test_app_works_with_no_email_connected(client):
    status = await client.get("/api/v1/email/status")
    assert status.status_code == 200
    body = status.json()
    assert body["gmail"]["connected"] is False
    assert body["outlook"]["connected"] is False
    assert body["gmail"]["configured"] is False
    assert body["outlook"]["configured"] is False
    lowered = status.text.lower()
    assert "access_token" not in lowered
    assert "refresh_token" not in lowered
    assert "client_secret" not in lowered

    health = await client.get("/api/v1/health")
    assert health.status_code == 200
    calendar = await client.get("/api/v1/calendar/by-date?date=2026-12-15")
    assert calendar.status_code == 200
    assert calendar.json()["events"] == []

    connect = await client.get("/api/v1/email/connect/gmail", follow_redirects=False)
    assert connect.status_code in {302, 307}
    assert "email=setup" in connect.headers.get("location", "")
