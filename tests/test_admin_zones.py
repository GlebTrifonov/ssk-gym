from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import get_admin
from app.main import app
from app.models import Booking, GroupClass, OpeningHours, Service, Zone
from app.schemas import LOCAL_TZ

# A week ahead, so the tests do not depend on the current time.
DAY = datetime.now(LOCAL_TZ).date() + timedelta(days=7)
SERVICE_FORM = {
    "name_ru": "Новая",
    "name_en": "New",
    "duration_minutes": "60",
    "price": "75.50",
}


@pytest.fixture
def browser(client: TestClient) -> TestClient:
    app.dependency_overrides[get_admin] = lambda: None
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def zone(db: Session) -> Zone:
    """The gym: open 12-22 every day, one service, one class on DAY at 18."""
    zone = db.query(Zone).filter_by(slug="wrestling").one()
    zone.opening_hours = [
        OpeningHours(weekday=day, opens_at=time(12), closes_at=time(22))
        for day in range(7)
    ]
    zone.services = [
        Service(name_ru="Тест", name_en="Test", duration_minutes=60, price=Decimal(12))
    ]
    zone.group_classes = [
        GroupClass(
            weekday=DAY.weekday(), starts_at=time(18), ends_at=time(19), capacity=5
        )
    ]
    db.commit()
    return zone


@pytest.fixture
def service(zone: Zone) -> Service:
    return zone.services[0]


@pytest.fixture
def group_class(zone: Zone) -> GroupClass:
    return zone.group_classes[0]


def book(browser: TestClient, service: Service, group_class: GroupClass):
    data = {
        "service_id": service.id,
        "group_class_id": group_class.id,
        "day": DAY.isoformat(),
        "name": "Иван",
        "phone": "+375 29 000-00-00",
    }
    return browser.post("/bookings", json=data)


@pytest.fixture
def booking(
    browser: TestClient, db: Session, service: Service, group_class: GroupClass
) -> Booking:
    token = book(browser, service, group_class).json()["token"]
    return db.query(Booking).filter_by(token=token).one()


def set_hours(browser: TestClient, days: list[int], opens_at: str, closes_at: str):
    data = {"weekdays": days, "opens_at": opens_at, "closes_at": closes_at}
    return browser.post("/admin/zones/wrestling/hours", data=data)


def add_class(browser: TestClient, slug: str = "wrestling", **changes):
    data = {
        "weekday": DAY.weekday(),
        "starts_at": "18:00",
        "ends_at": "19:00",
        "capacity": 5,
    }
    return browser.post(f"/admin/zones/{slug}/classes", data=data | changes)


def test_every_address_requires_admin(client: TestClient):
    browser = TestClient(app, follow_redirects=False)
    for url in ("/admin/zones", "/admin/zones/wrestling"):
        assert browser.get(url).headers["location"] == "/admin/login"
    for url in (
        "zones/wrestling/hours",
        "zones/wrestling/services",
        "zones/wrestling/classes",
        "services/1",
        "services/1/remove",
        "classes/1",
        "classes/1/remove",
    ):
        response = browser.post(f"/admin/{url}")
        assert response.headers["location"] == "/admin/login"


def test_pages_open(browser: TestClient, db: Session, zone: Zone):
    first = browser.get("/admin/zones").headers["location"]
    assert browser.get(first).status_code == 200
    for slug in ("wrestling", "sauna", "pool", "cafe"):
        assert browser.get(f"/admin/zones/{slug}").status_code == 200
    assert browser.get("/admin/zones/unknown").status_code == 404


def test_add_service(browser: TestClient, zone: Zone):
    response = browser.post("/admin/zones/wrestling/services", data=SERVICE_FORM)

    assert response.headers["location"] == "/admin/zones/wrestling"
    assert "75.50 BYN" in browser.get("/ru/zones/wrestling").text


@pytest.mark.parametrize(
    "changes",
    [
        {"price": "-1"},
        {"price": "1.999"},
        {"price": "NaN"},
        {"duration_minutes": "0"},
        {"name_ru": "  "},
        {"name_en": ""},
    ],
)
def test_bad_service_is_rejected(
    browser: TestClient, db: Session, service: Service, changes: dict
):
    response = browser.post(
        f"/admin/services/{service.id}", data=SERVICE_FORM | changes
    )

    assert response.status_code == 422
    db.refresh(service)
    assert service.name_ru == "Тест"


def test_new_price_applies_to_new_bookings_only(
    browser: TestClient, booking: Booking, service: Service, group_class: GroupClass
):
    browser.post(f"/admin/services/{service.id}", data=SERVICE_FORM)

    assert booking.price == Decimal("12.00")
    assert book(browser, service, group_class).json()["price"] == "75.50"


def test_removed_service_disappears_but_its_booking_stays(
    browser: TestClient, booking: Booking, service: Service, group_class: GroupClass
):
    url = f"/admin/services/{service.id}"
    assert browser.post(f"{url}/remove").status_code == 303

    assert "Тест" not in browser.get("/ru/zones/wrestling").text
    assert browser.get("/zones/wrestling").json()["services"] == []
    assert book(browser, service, group_class).status_code == 422
    assert browser.get(f"/bookings/{booking.token}").json()["status"] == "new"
    assert "Услуга убрана" in browser.get("/admin/zones/wrestling").text
    assert browser.post(url, data=SERVICE_FORM).status_code == 404


def test_set_hours_changes_only_chosen_days(
    browser: TestClient, db: Session, zone: Zone
):
    assert set_hours(browser, [0, 1], "09:00", "21:00").status_code == 303
    assert set_hours(browser, [6], "", "").status_code == 303

    db.refresh(zone)
    hours = [(h.weekday, h.opens_at.hour, h.closes_at.hour) for h in zone.opening_hours]
    assert hours == [(0, 9, 21), (1, 9, 21), (2, 12, 22), (3, 12, 22)] + [
        (4, 12, 22),
        (5, 12, 22),
    ]


@pytest.mark.parametrize(
    ("days", "opens_at", "closes_at"),
    [([], "09:00", "21:00"), ([0], "09:00", ""), ([0], "21:00", "09:00")],
)
def test_bad_hours_show_an_error(
    browser: TestClient, db: Session, zone: Zone, days, opens_at, closes_at
):
    response = set_hours(browser, days, opens_at, closes_at)

    assert response.status_code == 422
    assert 'role="alert"' in response.text
    db.refresh(zone)
    assert len(zone.opening_hours) == 7


def test_shorter_hours_flag_bookings_and_classes(browser: TestClient, booking: Booking):
    assert "Брони не по расписанию" not in browser.get("/admin/zones/wrestling").text

    set_hours(browser, [DAY.weekday()], "12:00", "18:30")

    page = browser.get("/admin/zones/wrestling").text
    assert "Вне часов работы" in page
    assert "Зона закрыта, бронь невозможна" in page
    assert booking.status == "new"

    # Once the administrator cancels it, there is nothing left to decide.
    browser.post(f"/admin/bookings/{booking.id}/cancel")
    assert "Брони не по расписанию" not in browser.get("/admin/zones/wrestling").text


def test_change_places(
    browser: TestClient, booking: Booking, service: Service, group_class: GroupClass
):
    url = f"/admin/classes/{group_class.id}"
    assert browser.post(url, data={"capacity": 0}).status_code == 422
    assert browser.post(url, data={"capacity": 1}).status_code == 303

    assert book(browser, service, group_class).status_code == 409


def test_class_can_be_removed_and_added_again(
    browser: TestClient, booking: Booking, service: Service, group_class: GroupClass
):
    response = add_class(browser)
    assert response.status_code == 422
    assert "В это время занятие уже есть" in response.text

    browser.post(f"/admin/classes/{group_class.id}/remove")
    assert browser.get("/zones/wrestling").json()["group_classes"] == []
    assert book(browser, service, group_class).status_code == 404
    assert "Занятие убрано" in browser.get("/admin/zones/wrestling").text

    assert add_class(browser).status_code == 303
    assert len(browser.get("/zones/wrestling").json()["group_classes"]) == 1


def test_bad_class_is_rejected(browser: TestClient, zone: Zone):
    assert add_class(browser, ends_at="17:00").status_code == 422
    assert add_class(browser, weekday=7).status_code == 422
    assert add_class(browser, slug="sauna").status_code == 422
