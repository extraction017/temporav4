from datetime import date, datetime, timezone

from icalendar import Calendar
import pytest

from app import app
from calendar_files import CALENDAR_FILE_LIMIT


def calendar(*events):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Test//EN"]
    for fields in events:
        lines += ["BEGIN:VEVENT", *fields, "END:VEVENT"]
    return "\r\n".join([*lines, "END:VCALENDAR", ""]).encode()


def preview(client, raw):
    response = client.post("/calendar/import/preview", data=raw, content_type="text/calendar")
    assert response.status_code == 200, response.json
    return response.json


def apply(client, raw, summary):
    return client.post("/calendar/import", data=raw, content_type="text/calendar",
                       headers={"If-Match": f'"{summary["digest"]}"'})


def test_calendar_import_preview_dst_all_day_duplicates_and_export():
    client = app.test_client()
    raw = calendar(
        ["UID:timed", "SUMMARY:Weekly check-in", "DTSTART;TZID=America/New_York:20270307T120000",
         "DTEND;TZID=America/New_York:20270307T130000", "RRULE:FREQ=WEEKLY;COUNT=2"],
        ["UID:all-day", "SUMMARY:Time off", "DTSTART;VALUE=DATE:20270328"],
    )
    summary = preview(client, raw)
    assert [(event["start"], event["end"]) for event in summary["events"]] == [
        ("2027-03-07T18:00:00", "2027-03-07T19:00:00"),
        ("2027-03-14T17:00:00", "2027-03-14T18:00:00"),
        ("2027-03-28T00:00:00", "2027-03-29T00:00:00"),
    ]
    assert client.get("/events").json == []
    assert apply(client, raw, summary).json == {"imported": 3}
    repeated = preview(client, raw)
    assert repeated["ready"] == 0
    assert {event["status"] for event in repeated["events"]} == {"Duplicate"}
    assert apply(client, raw, summary).status_code == 409
    assert client.get("/events").json[-1]["all_day"] is True
    exported = client.get("/calendar/export?start=2027-03-01&end=2027-04-01")
    assert exported.status_code == 200
    assert exported.mimetype == "text/calendar"
    events = Calendar.from_ical(exported.data).events
    assert events[0].decoded("DTSTART") == datetime(2027, 3, 7, 17, tzinfo=timezone.utc)
    assert events[-1].decoded("DTSTART") == date(2027, 3, 28)
    assert events[-1].decoded("DTEND") == date(2027, 3, 29)
    assert client.post("/undo").status_code == 200
    assert client.get("/events").json == []


def test_conflicting_import_is_atomic_and_preserves_a_locked_commitment():
    client = app.test_client()
    raw = calendar(
        ["UID:a", "SUMMARY:Overlapping", "DTSTART:20990105T100000Z", "DTEND:20990105T110000Z"],
        ["UID:b", "SUMMARY:Otherwise available", "DTSTART:20990106T100000Z", "DTEND:20990106T110000Z"],
    )
    clean = preview(client, raw)
    response = client.post("/events", json={
        "title": "Protected", "type": "event", "priority": "medium", "locked": True,
        "start": "2099-01-05T11:30:00", "end": "2099-01-05T12:30:00",
    })
    assert response.status_code == 201
    assert apply(client, raw, clean).status_code == 409
    current = preview(client, raw)
    assert [item["status"] for item in current["events"]] == ["Conflict", "Ready"]
    assert apply(client, raw, current).status_code == 409
    assert [event["title"] for event in client.get("/events").json] == ["Protected"]
    assert client.get("/events").json[0]["locked"] is True


def test_unsupported_ambiguous_and_oversized_imports_are_safe():
    client = app.test_client()
    raw = calendar(
        ["UID:large", "SUMMARY:Too many", "DTSTART:20990105T100000Z", "DTEND:20990105T110000Z",
         "RRULE:FREQ=DAILY;COUNT=500000"],
        ["UID:floating", "SUMMARY:Missing timezone", "DTSTART:20990106T100000", "DTEND:20990106T110000"],
        ["UID:ambiguous", "SUMMARY:Repeated local hour", "DTSTART;TZID=Europe/Berlin:20271031T023000",
         "DTEND;TZID=Europe/Berlin:20271031T033000"],
    )
    result = preview(client, raw)
    assert result["ready"] == 0
    assert len(result["skipped"]) == 3
    assert "count" in result["skipped"][0]
    assert "timezone" in result["skipped"][1]
    assert "Ambiguous" in result["skipped"][2]
    assert client.post("/calendar/import", data=raw, content_type="text/calendar").status_code == 400
    assert client.post("/calendar/import/preview", data=b"x" * (CALENDAR_FILE_LIMIT + 1),
                       content_type="text/calendar").status_code == 413
    assert client.post("/calendar/import/preview", data=b"<html>", content_type="text/calendar").status_code == 400
    assert client.get("/events").json == []


@pytest.mark.parametrize("property_line", [
    "RRULE:FREQ=DAILY;COUNT=2;COUNT=3",
    "RRULE:FREQ=DAILY;COUNT=+2",
    "RRULE:FREQ=DAILY;COUNT=2;BROKEN",
    "MALFORMED PROPERTY",
])
def test_syntax_errors_cannot_be_ignored_by_the_calendar_parser(property_line):
    client = app.test_client()
    raw = calendar(["UID:invalid", "SUMMARY:Malformed", "DTSTART:20990105T100000Z",
                    "DTEND:20990105T110000Z", property_line])
    assert client.post("/api/calendar/import/preview", data=raw, content_type="text/calendar").status_code == 400
    assert client.get("/api/events").json == []


@pytest.mark.parametrize("suffix", ["Z", "+0200", "extra"])
def test_named_timezone_does_not_hide_an_unsupported_timestamp_suffix(suffix):
    client = app.test_client()
    raw = calendar(["UID:invalid", "SUMMARY:Malformed", f"DTSTART;TZID=Europe/Berlin:20990105T100000{suffix}",
                    "DTEND;TZID=Europe/Berlin:20990105T110000"])
    assert client.post("/calendar/import/preview", data=raw, content_type="text/calendar").status_code == 400


def test_unsupported_values_and_zones_are_reported_without_losing_valid_entries():
    client = app.test_client()
    raw = calendar(
        ["UID:unknown", "SUMMARY:Unknown time zone", "DTSTART;TZID=Unknown/Zone:20270327T100000",
         "DTEND;TZID=Unknown/Zone:20270327T110000"],
        ["UID:gap", "SUMMARY:Missing local time", "DTSTART;TZID=Europe/Berlin:20270328T023000",
         "DTEND;TZID=Europe/Berlin:20270328T033000"],
        ["UID:unsupported", "SUMMARY:Unbounded recurrence", "DTSTART:20270329T050000Z",
         "DTEND:20270329T060000Z", "RRULE:FREQ=WEEKLY;UNTIL=20270501T100000Z"],
        ["UID:duration", "SUMMARY:Conflicting duration", "DTSTART:20270329T050000Z",
         "DTEND:20270329T060000Z", "DURATION:PT2H"],
        ["UID:duplicate", "SUMMARY:Duplicate status", "DTSTART:20270329T050000Z",
         "DTEND:20270329T060000Z", "STATUS:CONFIRMED", "STATUS:CANCELLED"],
        ["UID:date-zone", "SUMMARY:All-day zone", "DTSTART;VALUE=DATE;TZID=Unknown/Zone:20270328"],
        ["UID:valid", "SUMMARY:Safe to import", "DTSTART;VALUE=DATE:20270329"],
    )
    reviewed = preview(client, raw)
    assert reviewed["ready"] == 1
    assert all(message in actual for message, actual in zip(
        ("Unknown timezone", "Nonexistent local time", "counted daily and weekly", "explicit end",
         "duplicate properties", "cannot specify a timezone"), reviewed["skipped"], strict=True
    ))
    assert apply(client, raw, reviewed).status_code == 201
    assert [event["title"] for event in client.get("/events").json] == ["Safe to import"]


def test_recurrence_keeps_explicit_elapsed_duration_across_clock_changes():
    client = app.test_client()
    raw = calendar(["UID:repeat", "SUMMARY:Early appointment", "DTSTART;TZID=Europe/Berlin:20270328T010000",
                    "DTEND;TZID=Europe/Berlin:20270328T040000", "RRULE:FREQ=DAILY;COUNT=2"])
    result = preview(client, raw)
    assert [(event["start"], event["end"]) for event in result["events"]] == [
        ("2027-03-28T01:00:00", "2027-03-28T04:00:00"),
        ("2027-03-29T01:00:00", "2027-03-29T03:00:00"),
    ]


def test_duplicate_identity_is_reviewed_and_an_edited_import_round_trips():
    client = app.test_client()
    fields = ["UID:duplicate", "DTSTART;VALUE=DATE:20990105"]
    first = ["SUMMARY:Day off", *fields]
    changed = ["SUMMARY:Changed externally", *fields]
    conflict = calendar(first, changed)
    reviewed = preview(client, conflict)
    assert [item["status"] for item in reviewed["events"]] == ["Ready", "Conflict"]
    assert apply(client, conflict, reviewed).status_code == 409
    assert not client.get("/events").json
    raw = calendar(first, first)
    reviewed = preview(client, raw)
    assert [item["status"] for item in reviewed["events"]] == ["Ready", "Duplicate"]
    assert apply(client, raw, reviewed).status_code == 201
    original, = client.get("/events").json
    url = f"/events/{original['id']}"
    assert client.put(url, json={
        "title": "Short appointment", "start": "2099-01-05T10:00:00", "end": "2099-01-05T11:00:00",
    }).status_code == 200
    assert not client.get("/events").json[0].get("all_day")
    assert [item["status"] for item in preview(client, raw)["events"]] == ["Duplicate", "Duplicate"]
    exported = client.get("/calendar/export?start=2099-01-05&end=2099-01-06")
    assert exported.status_code == 200
    assert preview(client, exported.data)["events"][0]["status"] == "Duplicate"
    assert client.post("/undo").status_code == 200
    assert client.get("/events").json == [original]
    assert client.post("/undo").status_code == 200
    assert not client.get("/events").json
    assert apply(client, exported.data, preview(client, exported.data)).status_code == 201
    imported, = client.get("/events").json
    assert (imported["title"], imported["start"], imported["end"]) == (
        "Short appointment", "2099-01-05T10:00:00", "2099-01-05T11:00:00",
    )


def test_total_expansion_is_checked_before_review():
    client = app.test_client()
    raw = calendar(
        ["UID:a", "SUMMARY:A", "DTSTART:20990105T100000Z", "DTEND:20990105T110000Z",
         "RRULE:FREQ=DAILY;COUNT=256"],
        ["UID:b", "SUMMARY:B", "DTSTART:20990105T120000Z", "DTEND:20990105T130000Z"],
    )
    response = client.post("/calendar/import/preview", data=raw, content_type="text/calendar")
    assert response.status_code == 400 and "256" in response.json["error"]
