import time as clock
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from app import bookings
from app.database import get_db
from app.main import app
from app.models import Booking, GroupClass, OpeningHours, Service, Zone
from app.schemas import LOCAL_TZ

# A week ahead, so the tests do not depend on the current time.
DAY = datetime.now(LOCAL_TZ).date() + timedelta(days=7)
CONTACTS = {"name": "Иван", "phone": "+375 29 000-00-00"}


def add_service(db: Session, slug: str, price: str) -> Service:
    zone = db.scalars(select(Zone).where(Zone.slug == slug)).one()
    zone.opening_hours = [
        OpeningHours(weekday=day, opens_at=time(12), closes_at=time(22))
        for day in range(7)
    ]
    service = Service(
        name_ru="Тест", name_en="Test", duration_minutes=60, price=Decimal(price)
    )
    zone.services.append(service)
    db.commit()
    return service


def add_group_class(db: Session, service: Service) -> GroupClass:
    group_class = GroupClass(
        weekday=DAY.weekday(), starts_at=time(18), ends_at=time(19, 30), capacity=2
    )
    service.zone.group_classes.append(group_class)
    db.commit()
    return group_class


@pytest.fixture
def sauna(db: Session) -> Service:
    return add_service(db, "sauna", "60.00")


@pytest.fixture
def wrestling(db: Session) -> Service:
    return add_service(db, "wrestling", "12.00")


@pytest.fixture
def group_class(db: Session, wrestling: Service) -> GroupClass:
    return add_group_class(db, wrestling)


def sauna_data(service: Service, **changes) -> dict:
    data = {
        "service_id": service.id,
        "day": DAY.isoformat(),
        "start_hour": 18,
        "hours": 2,
        **CONTACTS,
    }
    return data | changes


def class_data(service: Service, group_class: GroupClass, **changes) -> dict:
    data = {
        "service_id": service.id,
        "day": DAY.isoformat(),
        "group_class_id": group_class.id,
        **CONTACTS,
    }
    return data | changes


def test_books_sauna(client: TestClient, sauna: Service):
    response = client.post("/bookings", json=sauna_data(sauna))

    assert response.status_code == 201
    booking = response.json()
    assert booking["starts_at"] == f"{DAY}T18:00:00+03:00"
    assert booking["ends_at"] == f"{DAY}T20:00:00+03:00"
    assert booking["price"] == "120.00"
    assert booking["status"] == "new"
    assert booking["is_paid"] is False
    assert client.get(f"/bookings/{booking['token']}").json() == booking


def test_booking_keeps_its_price(client: TestClient, db: Session, sauna: Service):
    token = client.post("/bookings", json=sauna_data(sauna)).json()["token"]
    sauna.price = Decimal("99.00")
    db.commit()

    assert client.get(f"/bookings/{token}").json()["price"] == "120.00"


@pytest.mark.parametrize(
    ("start_hour", "hours", "status_code"),
    [
        (19, 1, 409),  # inside
        (17, 2, 409),  # overlaps the start
        (17, 4, 409),  # covers it
        (16, 2, 201),  # ends when the other one starts
        (20, 1, 201),  # starts when the other one ends
    ],
)
def test_sauna_overlap(
    client: TestClient, sauna: Service, start_hour: int, hours: int, status_code: int
):
    client.post("/bookings", json=sauna_data(sauna))

    response = client.post(
        "/bookings", json=sauna_data(sauna, start_hour=start_hour, hours=hours)
    )

    assert response.status_code == status_code


@pytest.mark.parametrize(
    "changes",
    [
        {"start_hour": 11},  # before opening
        {"start_hour": 21},  # ends after closing
        {"start_hour": 23},  # ends on the next day
        {"start_hour": None},
        {"hours": 0},
        {"day": (DAY - timedelta(days=30)).isoformat()},
        {"day": (DAY + timedelta(days=90)).isoformat()},
        {"day": date.max.isoformat()},
        {"phone": None},  # no contacts at all
        {"phone": "abc"},
        {"name": " "},
    ],
)
def test_rejects_wrong_sauna_booking(client: TestClient, sauna: Service, changes: dict):
    response = client.post("/bookings", json=sauna_data(sauna, **changes))

    assert response.status_code == 422


def test_books_class_until_full(
    client: TestClient, wrestling: Service, group_class: GroupClass
):
    data = class_data(wrestling, group_class)
    first = client.post("/bookings", json=data)
    second = client.post("/bookings", json=data)
    third = client.post("/bookings", json=data)

    assert [r.status_code for r in (first, second, third)] == [201, 201, 409]
    assert first.json()["ends_at"] == f"{DAY}T19:30:00+03:00"
    assert first.json()["price"] == "12.00"

    client.post(f"/bookings/{first.json()['token']}/cancel")
    assert client.post("/bookings", json=data).status_code == 201


def test_rejects_class_on_another_day(
    client: TestClient, wrestling: Service, group_class: GroupClass
):
    day = (DAY + timedelta(days=1)).isoformat()
    response = client.post(
        "/bookings", json=class_data(wrestling, group_class, day=day)
    )

    assert response.status_code == 422


def test_pool_is_not_bookable(client: TestClient, db: Session):
    pool = add_service(db, "pool", "15.00")

    assert client.post("/bookings", json=sauna_data(pool)).status_code == 422


def test_unknown_service_and_booking_return_404(client: TestClient, sauna: Service):
    data = sauna_data(sauna, service_id=sauna.id + 1)

    assert client.post("/bookings", json=data).status_code == 404
    assert client.get("/bookings/unknown").status_code == 404


def test_cancel_frees_the_time(client: TestClient, sauna: Service):
    token = client.post("/bookings", json=sauna_data(sauna)).json()["token"]

    response = client.post(f"/bookings/{token}/cancel")

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert client.post(f"/bookings/{token}/cancel").status_code == 200
    assert client.post("/bookings", json=sauna_data(sauna)).status_code == 201


@pytest.mark.parametrize(
    ("minutes_left", "status_code"), [(3 * 60 - 1, 409), (3 * 60 + 1, 200)]
)
def test_cancel_deadline(
    client: TestClient,
    db: Session,
    sauna: Service,
    minutes_left: int,
    status_code: int,
):
    starts_at = datetime.now(LOCAL_TZ) + timedelta(minutes=minutes_left)
    booking = Booking(
        service=sauna,
        zone_id=sauna.zone_id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=1),
        price=sauna.price,
        **CONTACTS,
    )
    db.add(booking)
    db.commit()

    response = client.post(f"/bookings/{booking.token}/cancel")

    assert response.status_code == status_code


@pytest.fixture
def real_db(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    """A session with real commits: parallel requests must see the test data.

    Every request gets its own session, as in production. A pause between the
    check and the insert makes the race happen every time, not by luck.
    """
    for name in ("check_free_places", "check_zone_is_free"):
        check = getattr(bookings, name)

        def slow_check(*args, check=check) -> None:
            check(*args)
            clock.sleep(0.2)

        monkeypatch.setattr(bookings, name, slow_check)

    def get_own_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = get_own_session
    with Session(engine) as session:
        yield session
        session.rollback()
        for model in (Booking, GroupClass, Service, OpeningHours):
            session.execute(delete(model))
        session.commit()
    app.dependency_overrides.clear()


def book_at_once(data: dict, requests: int = 5) -> list[int]:
    """Send the same booking from several threads, return sorted status codes."""
    client = TestClient(app)
    with ThreadPoolExecutor(requests) as pool:
        responses = pool.map(
            lambda _: client.post("/bookings", json=data), range(requests)
        )
        return sorted(response.status_code for response in responses)


def test_parallel_requests_book_sauna_once(real_db: Session):
    sauna = add_service(real_db, "sauna", "60.00")

    assert book_at_once(sauna_data(sauna)) == [201] + [409] * 4


def test_parallel_requests_do_not_overfill_class(real_db: Session):
    wrestling = add_service(real_db, "wrestling", "12.00")
    group_class = add_group_class(real_db, wrestling)

    # The class has two places.
    data = class_data(wrestling, group_class)
    assert book_at_once(data) == [201] * 2 + [409] * 3
