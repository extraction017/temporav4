from datetime import date, datetime, timezone

from icalendar import Calendar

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
