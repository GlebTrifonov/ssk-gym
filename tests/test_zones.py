from datetime import time
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import GroupClass, OpeningHours, Service, Zone


def test_zones_returns_all_zones(client: TestClient):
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


def test_zone_returns_hours_services_and_classes(client: TestClient, db: Session):
    zone = db.scalars(select(Zone).where(Zone.slug == "wrestling")).one()
    # Tuesday is added before Monday to check that the API sorts the days.
    zone.opening_hours = [
        OpeningHours(weekday=1, opens_at=time(9), closes_at=time(21)),
        OpeningHours(weekday=0, opens_at=time(10), closes_at=time(20)),
    ]
    service = Service(
        name_ru="Занятие", name_en="Class", duration_minutes=90, price=Decimal("12.50")
    )
    zone.services = [service]
    group_class = GroupClass(
        weekday=1, starts_at=time(18), ends_at=time(19, 30), capacity=20
    )
    zone.group_classes = [group_class]
    db.flush()
    db.expire_all()

    response = client.get("/zones/wrestling")

    assert response.status_code == 200
    assert response.json() == {
        "slug": "wrestling",
        "name_ru": "Зал борьбы «Исток»",
        "name_en": "Istok Wrestling Gym",
        "is_active": True,
        "opening_hours": [
            {"weekday": 0, "opens_at": "10:00:00", "closes_at": "20:00:00"},
            {"weekday": 1, "opens_at": "09:00:00", "closes_at": "21:00:00"},
        ],
        "services": [
            {
                "id": service.id,
                "name_ru": "Занятие",
                "name_en": "Class",
                "duration_minutes": 90,
                "price": "12.50",
            }
        ],
        "group_classes": [
            {
                "id": group_class.id,
                "weekday": 1,
                "starts_at": "18:00:00",
                "ends_at": "19:30:00",
                "capacity": 20,
            }
        ],
    }


def test_unknown_zone_returns_404(client: TestClient):
    response = client.get("/zones/tennis")

    assert response.status_code == 404
    assert response.json() == {"detail": "Зона не найдена"}
