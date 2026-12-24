from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_zones_returns_all_zones():
    response = client.get("/zones")

    assert response.status_code == 200
    zones = {zone["slug"]: zone for zone in response.json()}
    assert set(zones) == {"wrestling", "pool", "sauna", "cafe"}
    assert zones["cafe"] == {
        "slug": "cafe",
        "name_ru": "Кафе",
        "name_en": "Cafe",
        "is_active": False,
    }
