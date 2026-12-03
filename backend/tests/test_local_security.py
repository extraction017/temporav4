import pytest

from app import app
from backup import BACKUP_LIMIT


@pytest.mark.parametrize("prefix", ["", "/api"])
@pytest.mark.parametrize("headers,status", [
    ({"Origin": "https://unexpected.invalid"}, 403),
    ({"Origin": "null"}, 403),
    ({"Host": "unexpected.invalid:5000"}, 400),
    ({"Sec-Fetch-Site": "cross-site"}, 403),
])
def test_local_request_boundary_blocks_mutations(prefix, headers, status):
    client = app.test_client()
    response = client.post(prefix + "/tasks", json={"title": "Test task", "duration": 30}, headers=headers)
    assert response.status_code == status
    assert client.post(prefix + "/undo", headers=headers).status_code == status
    assert client.post(prefix + "/backup/restore", headers=headers).status_code == status
    assert client.post(prefix + "/calendar/import", headers=headers).status_code == status
    assert not client.get(prefix + "/tasks").json


def test_local_frontend_can_mutate_and_receives_security_headers():
    client = app.test_client()
    origin = "http://localhost:5173"
    result = client.post("/tasks", json={"title": "Read <b>literally</b>", "duration": 30}, headers={"Origin": origin})
    assert result.status_code == 201
    assert result.headers["Access-Control-Allow-Origin"] == origin
    assert result.headers["Cache-Control"] == "no-store"
    assert result.headers["X-Content-Type-Options"] == "nosniff"
    assert result.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in result.headers["Content-Security-Policy"]
    assert client.get("/tasks").json[0]["title"] == "Read <b>literally</b>"


def test_invalid_payloads_are_rejected_before_task_mutation():
    client = app.test_client()
    assert client.post("/tasks", data="{", content_type="application/json").status_code == 400
    assert client.post("/tasks", json=[{}]).status_code == 400
    assert client.post("/tasks", data='{"title":"Test"}', content_type="text/plain").status_code == 415
    assert client.post("/tasks", data=b" " * (256 * 1024 + 1), content_type="application/json").status_code == 413
    assert client.post("/backup/validate", data=b" " * (BACKUP_LIMIT + 1), content_type="application/json").status_code == 413
    assert not client.get("/tasks").json


@pytest.mark.parametrize("prefix", ["", "/api"])
def test_nested_json_controls_and_trusted_local_clients(prefix):
    client = app.test_client()
    for data in (
        '{"title":"Task","preferred_time":{"enabled":false,"enabled":true}}',
        '{"title":"Task","preferred_time":{"weight":NaN}}',
        '{"title":"Task","project_id":9223372036854775808}',
        r'{"title":"\ud800"}',
        '{"title":"Task","nested":' + "[" * 2500 + "0" + "]" * 2500 + "}",
    ):
        response = client.post(prefix + "/tasks", data=data, content_type="application/json")
        assert response.status_code == 400 and response.is_json
    assert client.get(prefix + "/tasks/9223372036854775808").status_code == 404
    assert not client.get(prefix + "/tasks").json
    assert client.post(prefix + "/calendar/import/preview", content_type="text/plain").status_code == 415
    assert client.post(prefix + "/backup/validate", content_type="text/plain").status_code == 415
    assert client.post(prefix + "/tasks", json={"title": "Local client"}).status_code == 201
    assert client.get(prefix + "/undo").status_code == 405
    assert client.get(prefix + "/calendar/import").status_code == 405
    assert client.get(prefix + "/backup/restore").status_code == 405
    assert client.get(prefix + "/planning/preview").status_code == 405
    assert client.get(prefix + "/tasks").json[0]["title"] == "Local client"


@pytest.mark.parametrize("prefix", ["", "/api"])
def test_legacy_analysis_routes_are_removed(prefix):
    client = app.test_client()
    for path in ("/health-score", "/productivity-score", "/scores/history", "/goals", "/insights"):
        assert client.get(prefix + path).status_code == 404
    for path in ("/score-impact", "/scores/record", "/scores/backfill", "/goals", "/insights/refresh"):
        assert client.post(prefix + path, json={}).status_code == 404
