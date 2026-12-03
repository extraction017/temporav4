import pytest

from app import app
from backup import BACKUP_LIMIT


@pytest.mark.parametrize("headers,status", [
    ({"Origin": "https://unexpected.invalid"}, 403),
    ({"Origin": "null"}, 403),
    ({"Host": "unexpected.invalid:5000"}, 400),
])
def test_local_request_boundary_blocks_mutations(headers, status):
    client = app.test_client()
    response = client.post("/tasks", json={"title": "Test task", "duration": 30}, headers=headers)
    assert response.status_code == status
    assert not client.get("/tasks").json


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
