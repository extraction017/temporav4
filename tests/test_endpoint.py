from app import app


def test_health_endpoint_is_available():
    response = app.test_client().get("/")

    assert response.status_code == 200
    assert response.get_json()["status"] == "running"
