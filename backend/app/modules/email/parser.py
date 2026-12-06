"""Turn a mailbox message into a confirmed schedule event, or nothing.

Only a booking, reservation, appointment, accepted invite, ticket, or flight is
kept. Newsletters, marketing, and anything tentative or unconfirmed are skipped.
A date or time that is not explicit becomes "Check email: <subject>" on the day
the message arrived in Europe/London. Times with a zone are converted to
Europe/London. A clock time with no zone is read as UK time.
"""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from email import message_from_bytes
from email.header import decode_header
from email.message import Message
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.time import HOME_TZ, to_london

MONTHS = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}
MONTH_PATTERN = "|".join(sorted(MONTHS, key=len, reverse=True))

# Offsets that mean one thing in an English booking email.
KNOWN_OFFSETS = {
    "Z": 0,
    "UTC": 0,
    "GMT": 0,
    "BST": 1,
    "EST": -5,
    "EDT": -4,
    "CDT": -5,
    "PST": -8,
    "PDT": -7,
    "CET": 1,
    "CEST": 2,
    "AEST": 10,
    "AEDT": 11,
    "HKT": 8,
    "SGT": 8,
    "JST": 9,
}
# Abbreviations that map to more than one region. Never pick one.
AMBIGUOUS_ZONES = {"CST", "IST", "AST"}
TZ_PATTERN = "|".join(sorted([*KNOWN_OFFSETS, *AMBIGUOUS_ZONES], key=len, reverse=True))

CONFIRM_RE = re.compile(
    r"("
    r"\bbooking(?:\s+is|\s+has been)?\s+confirm"
    r"|\bconfirm(?:ed|ation)\b.{0,40}\bbooking\b"
    r"|\breservation(?:\s+is|\s+has been)?\s+confirm"
    r"|\bconfirm(?:ed|ation)\b.{0,40}\breservation\b"
    r"|\bappointment(?:\s+is|\s+has been)?\s+confirm"
    r"|\bconfirm(?:ed|ation)\b.{0,40}\bappointment\b"
    r"|\bflight(?:\s+is|\s+has been)?\s+confirm"
    r"|\bconfirm(?:ed|ation)\b.{0,40}\bflight\b"
    r"|\b(?:e-?ticket|ticket)(?:\s+is|\s+has been)?\s+confirm"
    r"|\bconfirm(?:ed|ation)\b.{0,40}\b(?:e-?ticket|ticket)\b"
    r"|\byou(?:'re| are) booked\b"
    r"|\bboarding pass\b"
    r"|\byour e-?ticket\b"
    r")",
    re.IGNORECASE | re.DOTALL,
)
UNCONFIRMED_RE = re.compile(
    r"\b(unconfirmed|tentative|awaiting confirmation|pending confirmation|"
    r"confirmation pending|not yet confirmed|yet to be confirmed)\b",
    re.IGNORECASE,
)
MARKETING_SUBJECT_RE = re.compile(
    r"\b(\d+\s*%\s*off|special offer|limited time|promo code)\b",
    re.IGNORECASE,
)


class Ambiguous:
    """A date or time was present, but not in one clear form."""


AMBIGUOUS = Ambiguous()


@dataclass(frozen=True)
class InboundEmail:
    provider: str
    message_id: str
    subject: str
    from_address: str
    received_at: datetime
    body_text: str
    ics_parts: list[str]
    headers: dict[str, str]
    source_url: str


@dataclass(frozen=True)
class ParsedEvent:
    title: str
    event_date: date
    event_time: str | None
    location: str | None
    needs_review: bool
    dedup_key: str
    fingerprint: str | None
    source_url: str
    provider: str
    message_id: str
    subject: str


@dataclass(frozen=True)
class ClockHit:
    hour: int
    minute: int
    offset: timedelta | None
    ambiguous: bool
    start: int
    end: int


@dataclass
class VEvent:
    uid: str
    summary: str
    location: str
    status: str
    partstats: list[str]
    start: datetime | date | None
    bad_time: bool
    method: str


def clean_subject(subject: str) -> str:
    text = re.sub(r"\s+", " ", subject or "").strip()
    text = re.sub(r"^(?:(?:re|fw|fwd)\s*:\s*)+", "", text, flags=re.IGNORECASE)
    return text.strip()


def html_to_text(source: str) -> str:
    without_blocks = re.sub(r"(?is)<(script|style)\b.*?>.*?</\1>", " ", source)
    with_breaks = re.sub(r"(?i)<br\s*/?>", "\n", without_blocks)
    with_breaks = re.sub(r"(?i)</(p|div|tr|li|h[1-6])>", "\n", with_breaks)
    no_tags = re.sub(r"<[^>]+>", " ", with_breaks)
    decoded = html.unescape(no_tags)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in decoded.splitlines()]
    return "\n".join(line for line in lines if line)


def _header(email: InboundEmail, name: str) -> str:
    for key, value in email.headers.items():
        if key.lower() == name.lower():
            return value
    return ""


def is_unconfirmed(email: InboundEmail) -> bool:
    sample = f"{email.subject}\n{email.body_text[:4000]}"
    return UNCONFIRMED_RE.search(sample) is not None


def is_confirmation(email: InboundEmail) -> bool:
    if is_unconfirmed(email):
        return False
    if re.match(r"(?i)^accepted\s*:", email.subject.strip()):
        return True
    sample = f"{email.subject}\n{email.body_text[:4000]}"
    return CONFIRM_RE.search(sample) is not None


def is_marketing(email: InboundEmail) -> bool:
    subject = email.subject.lower()
    looks_confirmed = bool(
        re.search(r"\b(booking|reservation|appointment|flight|e-?ticket|ticket)\b", subject)
        and re.search(r"\bconfirm", subject)
    )
    if looks_confirmed or re.match(r"(?i)^accepted\s*:", email.subject.strip()):
        return False
    if "newsletter" in subject or "unsubscribe" in subject:
        return True
    if MARKETING_SUBJECT_RE.search(subject):
        return True
    precedence = _header(email, "precedence").strip().lower()
    return precedence in {"bulk", "list", "junk"}


def _month_number(word: str) -> int | None:
    return MONTHS.get(word.lower().rstrip("."))


def _safe_date(year: int, month: int, day: int) -> date | None:
    if year < 2000 or year > 2100:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _find_dates(text: str) -> list[tuple[date, int, int]]:
    found: list[tuple[date, int, int]] = []
    iso = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
    for match in iso.finditer(text):
        parsed = _safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if parsed:
            found.append((parsed, match.start(), match.end()))

    dmy = re.compile(rf"\b(\d{{1,2}})\s+({MONTH_PATTERN})\s+(\d{{4}})\b", re.IGNORECASE)
    for match in dmy.finditer(text):
        month = _month_number(match.group(2))
        if month is None:
            continue
        parsed = _safe_date(int(match.group(3)), month, int(match.group(1)))
        if parsed:
            found.append((parsed, match.start(), match.end()))

    mdy = re.compile(rf"\b({MONTH_PATTERN})\s+(\d{{1,2}}),?\s+(\d{{4}})\b", re.IGNORECASE)
    for match in mdy.finditer(text):
        month = _month_number(match.group(1))
        if month is None:
            continue
        parsed = _safe_date(int(match.group(3)), month, int(match.group(2)))
        if parsed:
            found.append((parsed, match.start(), match.end()))
    return found


def _clock_from_match(
    hour_text: str,
    minute_text: str | None,
    ampm: str | None,
    zone: str | None,
    start: int,
    end: int,
) -> ClockHit | None:
    hour = int(hour_text)
    minute = int(minute_text) if minute_text else 0
    if minute > 59:
        return None
    if ampm:
        if hour < 1 or hour > 12:
            return None
        marker = ampm.lower()
        if marker == "pm" and hour != 12:
            hour += 12
        if marker == "am" and hour == 12:
            hour = 0
    elif hour > 23:
        return None
    if zone is None:
        return ClockHit(hour, minute, None, False, start, end)
    key = zone.upper()
    if key in AMBIGUOUS_ZONES:
        return ClockHit(hour, minute, None, True, start, end)
    if key not in KNOWN_OFFSETS:
        return ClockHit(hour, minute, None, True, start, end)
    return ClockHit(hour, minute, timedelta(hours=KNOWN_OFFSETS[key]), False, start, end)


def _find_clocks(text: str) -> list[ClockHit]:
    clocks: list[ClockHit] = []
    colon = re.compile(
        rf"(?:(?<=\b)|(?<=T))(\d{{1,2}}):(\d{{2}})(?::\d{{2}})?\s*(am|pm)?(?:\s*({TZ_PATTERN}))?\b",
        re.IGNORECASE,
    )
    occupied: list[tuple[int, int]] = []
    for match in colon.finditer(text):
        hit = _clock_from_match(
            match.group(1),
            match.group(2),
            match.group(3),
            match.group(4),
            match.start(),
            match.end(),
        )
        if hit:
            clocks.append(hit)
            occupied.append((hit.start, hit.end))

    ampm = re.compile(
        rf"(?<!:)(\d{{1,2}})\s*(am|pm)(?:\s*({TZ_PATTERN}))?\b",
        re.IGNORECASE,
    )
    for match in ampm.finditer(text):
        if any(start <= match.start() < end for start, end in occupied):
            continue
        hit = _clock_from_match(
            match.group(1),
            None,
            match.group(2),
            match.group(3),
            match.start(),
            match.end(),
        )
        if hit:
            clocks.append(hit)
    return clocks


def _to_london_clock(day: date, clock: ClockHit) -> tuple[date, str]:
    if clock.offset is None:
        return day, f"{clock.hour:02d}:{clock.minute:02d}"
    local = datetime(day.year, day.month, day.day, clock.hour, clock.minute, tzinfo=timezone(clock.offset))
    london = local.astimezone(HOME_TZ)
    return london.date(), london.strftime("%H:%M")


def _unique_clocks(clocks: list[ClockHit]) -> list[ClockHit]:
    seen: set[tuple[int, int, int | None]] = set()
    unique: list[ClockHit] = []
    for clock in clocks:
        if clock.ambiguous:
            continue
        offset_hours = None if clock.offset is None else int(clock.offset.total_seconds() // 3600)
        key = (clock.hour, clock.minute, offset_hours)
        if key in seen:
            continue
        seen.add(key)
        unique.append(clock)
    return unique


def _label_values(text: str, names: str) -> list[str]:
    pattern = rf"(?im)^[ \t]*(?:{names})[ \t]*[:\-][ \t]*(.+)$"
    return [match.group(1).strip() for match in re.finditer(pattern, text) if match.group(1).strip()]


def _one_date(text: str) -> date | None | Ambiguous:
    dates = list(dict.fromkeys(item[0] for item in _find_dates(text)))
    if len(dates) == 1:
        return dates[0]
    if len(dates) > 1:
        return AMBIGUOUS
    return None


def _one_clock(text: str) -> ClockHit | None | Ambiguous:
    clocks = _find_clocks(text)
    if any(clock.ambiguous for clock in clocks):
        return AMBIGUOUS
    unique = _unique_clocks(clocks)
    if len(unique) == 1:
        return unique[0]
    if len(unique) > 1:
        return AMBIGUOUS
    return None


def _parse_phrase(phrase: str) -> tuple[date, str] | None | Ambiguous:
    day = _one_date(phrase)
    clock = _one_clock(phrase)
    if day is AMBIGUOUS or clock is AMBIGUOUS:
        return AMBIGUOUS
    if isinstance(day, date) and isinstance(clock, ClockHit):
        return _to_london_clock(day, clock)
    return None


def _parse_labeled(text: str) -> tuple[date, str] | None | Ambiguous:
    when_values = [
        value
        for value in _label_values(text, r"when|departure|departs|check-in|check in")
        if re.search(r"\d", value)
    ]
    if when_values:
        parsed: list[tuple[date, str]] = []
        for value in when_values:
            result = _parse_phrase(value)
            if not isinstance(result, tuple):
                return AMBIGUOUS
            parsed.append(result)
        unique = list(dict.fromkeys(parsed))
        if len(unique) == 1:
            return unique[0]
        return AMBIGUOUS

    date_values = _label_values(text, r"date")
    time_values = _label_values(text, r"time")
    if len(date_values) == 1 and len(time_values) == 1:
        day = _one_date(date_values[0])
        clock = _one_clock(time_values[0])
        if day is AMBIGUOUS or clock is AMBIGUOUS or not isinstance(day, date) or not isinstance(clock, ClockHit):
            return AMBIGUOUS
        return _to_london_clock(day, clock)
    if len(date_values) > 1 or len(time_values) > 1:
        return AMBIGUOUS
    return None


def _adjacent(date_start: int, date_end: int, clock_start: int, clock_end: int) -> bool:
    if 0 <= clock_start - date_end <= 40:
        return True
    return 0 <= date_start - clock_end <= 40


def _parse_inline(text: str) -> tuple[date, str] | None | Ambiguous:
    dates = _find_dates(text)
    clocks = _find_clocks(text)
    if any(clock.ambiguous for clock in clocks):
        near_date = [
            clock
            for clock in clocks
            if clock.ambiguous
            and any(_adjacent(start, end, clock.start, clock.end) for _, start, end in dates)
        ]
        if near_date:
            return AMBIGUOUS
    pairs: list[tuple[date, str]] = []
    for day, start, end in dates:
        for clock in clocks:
            if clock.ambiguous or not _adjacent(start, end, clock.start, clock.end):
                continue
            pairs.append(_to_london_clock(day, clock))
    unique = list(dict.fromkeys(pairs))
    if len(unique) == 1:
        return unique[0]
    if len(unique) > 1:
        return AMBIGUOUS
    return None


def _parse_separate(text: str) -> tuple[date, str] | None | Ambiguous:
    clocks = _find_clocks(text)
    if any(clock.ambiguous for clock in clocks):
        return AMBIGUOUS
    dates = list(dict.fromkeys(item[0] for item in _find_dates(text)))
    unique_clocks = _unique_clocks(clocks)
    if len(dates) == 1 and len(unique_clocks) == 1:
        return _to_london_clock(dates[0], unique_clocks[0])
    if len(dates) > 1 or len(unique_clocks) > 1:
        return AMBIGUOUS
    return None


def parse_text_when(text: str) -> tuple[date, str] | None | Ambiguous:
    clocks = _find_clocks(text)
    dates = list(dict.fromkeys(item[0] for item in _find_dates(text)))
    # More than one date or clock, or a zone that names more than one region:
    # leave it for the reader instead of picking one.
    if any(clock.ambiguous for clock in clocks) and dates:
        return AMBIGUOUS
    if len(dates) > 1 or len(_unique_clocks(clocks)) > 1:
        return AMBIGUOUS

    labeled = _parse_labeled(text)
    if labeled is not None:
        return labeled
    inline = _parse_inline(text)
    if inline is not None:
        return inline
    return _parse_separate(text)


def extract_location(text: str) -> str | None:
    values = _label_values(text, r"location|venue|address|where")
    cleaned: list[str] = []
    for value in values:
        compact = re.sub(r"\s+", " ", value).strip(" .")
        if compact:
            cleaned.append(compact[:200])
    unique = list(dict.fromkeys(cleaned))
    if len(unique) == 1:
        return unique[0]
    return None


def _fingerprint(title: str, event_date: date, event_time: str, location: str | None) -> str:
    norm_title = re.sub(r"[^a-z0-9]+", " ", clean_subject(title).lower()).strip()
    norm_location = re.sub(r"[^a-z0-9]+", " ", (location or "").lower()).strip()
    raw = f"{norm_title}|{event_date.isoformat()}|{event_time}|{norm_location}"
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


def _review_event(email: InboundEmail) -> ParsedEvent:
    subject = clean_subject(email.subject) or "(no subject)"
    arrived = to_london(email.received_at).date()
    return ParsedEvent(
        title=f"Check email: {subject}"[:300],
        event_date=arrived,
        event_time=None,
        location=extract_location(email.body_text),
        needs_review=True,
        dedup_key=f"review:{email.provider}:{email.message_id}"[:512],
        fingerprint=None,
        source_url=email.source_url[:1000],
        provider=email.provider,
        message_id=email.message_id[:512],
        subject=subject[:300],
    )


def _text_event(email: InboundEmail, event_date: date, event_time: str) -> ParsedEvent:
    title = (clean_subject(email.subject) or "Email event")[:300]
    location = extract_location(email.body_text)
    digest = _fingerprint(title, event_date, event_time, location)
    return ParsedEvent(
        title=title,
        event_date=event_date,
        event_time=event_time,
        location=location,
        needs_review=False,
        dedup_key=f"fp:{digest}",
        fingerprint=digest,
        source_url=email.source_url[:1000],
        provider=email.provider,
        message_id=email.message_id[:512],
        subject=(clean_subject(email.subject) or "")[:300],
    )


def _unescape_ics(value: str) -> str:
    value = value.replace("\\\\", "\0")
    value = value.replace("\\n", " ").replace("\\N", " ")
    value = value.replace("\\,", ",").replace("\\;", ";")
    return re.sub(r"\s+", " ", value.replace("\0", "\\")).strip()


def _unfold_ics(text: str) -> list[str]:
    normalised = text.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for line in normalised.split("\n"):
        if line.startswith((" ", "\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


def _split_ics_line(line: str) -> tuple[str, str, str]:
    if ":" not in line:
        return "", "", ""
    left, value = line.split(":", 1)
    if ";" in left:
        name, params = left.split(";", 1)
    else:
        name, params = left, ""
    return name.upper().strip(), params, value.strip()


def _parse_ics_start(params: str, value: str) -> datetime | date | None | str:
    if "VALUE=DATE" in params.upper() and "DATE-TIME" not in params.upper():
        if len(value) >= 8 and value[:8].isdigit():
            parsed = _safe_date(int(value[0:4]), int(value[4:6]), int(value[6:8]))
            return parsed
        return None
    match = re.match(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})?", value)
    if not match:
        return None
    try:
        stamp = datetime(
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)),
            int(match.group(4)),
            int(match.group(5)),
            int(match.group(6) or 0),
        )
    except ValueError:
        return None
    if value.endswith("Z"):
        return stamp.replace(tzinfo=UTC)
    tzid_match = re.search(r'TZID=(?:"([^"]+)"|([^;:]+))', params, re.IGNORECASE)
    if tzid_match:
        tzid = (tzid_match.group(1) or tzid_match.group(2) or "").strip()
        try:
            return stamp.replace(tzinfo=ZoneInfo(tzid))
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            return "bad-tz"
    return stamp.replace(tzinfo=HOME_TZ)


def _partstat(params: str) -> str | None:
    match = re.search(r"PARTSTAT=([^;]+)", params, re.IGNORECASE)
    if not match:
        return None
    return match.group(1).strip().upper()


def parse_ics_events(raw: str) -> list[VEvent]:
    lines = _unfold_ics(raw)
    method = ""
    events: list[VEvent] = []
    current: dict[str, object] | None = None

    def finish() -> None:
        nonlocal current
        if current is None:
            return
        events.append(
            VEvent(
                uid=str(current.get("uid") or ""),
                summary=str(current.get("summary") or ""),
                location=str(current.get("location") or ""),
                status=str(current.get("status") or ""),
                partstats=list(current.get("partstats") or []),
                start=current.get("start") if current.get("start") != "bad-tz" else None,  # type: ignore[arg-type]
                bad_time=current.get("start") == "bad-tz" or current.get("bad") is True,
                method=method,
            )
        )
        current = None

    for line in lines:
        name, params, value = _split_ics_line(line)
        if name == "BEGIN" and value.upper() == "VEVENT":
            finish()
            current = {"partstats": []}
            continue
        if name == "END" and value.upper() == "VEVENT":
            finish()
            continue
        if current is None:
            if name == "METHOD":
                method = value.upper()
            continue
        if name == "UID":
            current["uid"] = _unescape_ics(value)
        elif name == "SUMMARY":
            current["summary"] = _unescape_ics(value)
        elif name == "LOCATION":
            current["location"] = _unescape_ics(value)[:200]
        elif name == "STATUS":
            current["status"] = value.upper()
        elif name == "DTSTART":
            current["start"] = _parse_ics_start(params, value)
        elif name == "ATTENDEE":
            stat = _partstat(params)
            if stat:
                partstats = current["partstats"]
                if isinstance(partstats, list):
                    partstats.append(stat)
    finish()
    return events


def _ics_blobs(email: InboundEmail) -> list[str]:
    blobs = list(email.ics_parts)
    blobs.extend(re.findall(r"BEGIN:VCALENDAR.*?END:VCALENDAR", email.body_text, flags=re.DOTALL))
    return blobs


def _accepted(event: VEvent) -> bool:
    return "ACCEPTED" in {part.upper() for part in event.partstats}


def _disposition(event: VEvent, email_is_confirmation: bool) -> str:
    status = event.status.upper()
    method = event.method.upper()
    partstats = {part.upper() for part in event.partstats}
    if status in {"CANCELLED", "TENTATIVE"} or method == "CANCEL":
        return "skip"
    if partstats & {"DECLINED", "TENTATIVE"} and "ACCEPTED" not in partstats:
        return "skip"
    if "NEEDS-ACTION" in partstats and "ACCEPTED" not in partstats:
        return "skip"
    if method == "REQUEST" and "ACCEPTED" not in partstats:
        return "skip"
    if method == "REPLY" and "ACCEPTED" not in partstats:
        return "skip"
    published = method in {"", "PUBLISH"} and status in {"", "CONFIRMED"}
    if not _accepted(event) and not (published and email_is_confirmation):
        return "skip"
    if event.bad_time or not isinstance(event.start, datetime):
        return "timeless"
    return "clear"


def _ics_event(email: InboundEmail, event: VEvent, index: int) -> ParsedEvent:
    if not isinstance(event.start, datetime):
        raise TypeError("clear events have a datetime start")
    london = event.start.astimezone(HOME_TZ)
    event_date = london.date()
    event_time = london.strftime("%H:%M")
    title = (event.summary or clean_subject(email.subject) or "Email event")[:300]
    location = event.location or extract_location(email.body_text)
    digest = _fingerprint(title, event_date, event_time, location)
    dedup = f"ics:{event.uid}" if event.uid else f"ics:{email.provider}:{email.message_id}:{index}"
    return ParsedEvent(
        title=title,
        event_date=event_date,
        event_time=event_time,
        location=location[:200] if location else None,
        needs_review=False,
        dedup_key=dedup[:512],
        fingerprint=digest,
        source_url=email.source_url[:1000],
        provider=email.provider,
        message_id=email.message_id[:512],
        subject=(clean_subject(email.subject) or "")[:300],
    )


def extract_events(email: InboundEmail) -> list[ParsedEvent]:
    confirmation = is_confirmation(email)
    vevents: list[VEvent] = []
    for blob in _ics_blobs(email):
        vevents.extend(parse_ics_events(blob))

    if is_marketing(email) and not any(_accepted(event) for event in vevents):
        return []

    clear: list[ParsedEvent] = []
    timeless = False
    seen: set[str] = set()
    for index, event in enumerate(vevents):
        kind = _disposition(event, confirmation)
        if kind == "timeless":
            timeless = True
            continue
        if kind != "clear":
            continue
        identity = event.uid or f"{index}"
        if identity in seen:
            continue
        seen.add(identity)
        clear.append(_ics_event(email, event, index))
    if clear:
        return clear

    if confirmation:
        parsed = parse_text_when(email.body_text)
        if isinstance(parsed, tuple):
            return [_text_event(email, parsed[0], parsed[1])]
        return [_review_event(email)]

    if timeless:
        return [_review_event(email)]
    return []


def _decode_mime(value: str | None) -> str:
    if not value:
        return ""
    chunks: list[str] = []
    for text, encoding in decode_header(value):
        if isinstance(text, bytes):
            chunks.append(text.decode(encoding or "utf-8", errors="replace"))
        else:
            chunks.append(text)
    return "".join(chunks)


def _part_text(part: Message) -> str:
    payload = part.get_payload(decode=True) or b""
    charset = part.get_content_charset() or "utf-8"
    return payload.decode(charset, errors="replace")


def inbound_from_rfc822(
    *,
    provider: str,
    message_id: str,
    raw: bytes,
    source_url: str,
    received_fallback: datetime,
) -> InboundEmail:
    message = message_from_bytes(raw)
    subject = _decode_mime(message.get("Subject"))
    received = received_fallback
    if message.get("Date"):
        try:
            parsed = parsedate_to_datetime(message.get("Date"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            received = parsed
        except (TypeError, ValueError, IndexError, OverflowError):
            received = received_fallback

    plain: list[str] = []
    html_parts: list[str] = []
    ics_parts: list[str] = []
    parts = message.walk() if message.is_multipart() else [message]
    for part in parts:
        if part.is_multipart():
            continue
        content_type = part.get_content_type()
        filename = (part.get_filename() or "").lower()
        if content_type in {"text/calendar", "application/ics"} or filename.endswith(".ics"):
            ics_parts.append(_part_text(part))
        elif content_type == "text/plain":
            plain.append(_part_text(part))
        elif content_type == "text/html":
            html_parts.append(_part_text(part))

    if plain:
        body = "\n".join(plain)
    elif html_parts:
        body = html_to_text(html_parts[0])
    else:
        body = ""

    headers: dict[str, str] = {}
    for key, value in message.items():
        headers.setdefault(str(key), str(value))

    return InboundEmail(
        provider=provider,
        message_id=message_id,
        subject=subject,
        from_address=_decode_mime(message.get("From")),
        received_at=received,
        body_text=body,
        ics_parts=ics_parts,
        headers=headers,
        source_url=source_url,
    )
