from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_admin
from app.main import app
from app.models import Booking, BookingStatus, Service, Zone
from app.schemas import LOCAL_TZ

NOW = datetime.now(LOCAL_TZ)


@pytest.fixture
def browser(client: TestClient) -> TestClient:
    """The login itself is tested in test_admin.py."""
    app.dependency_overrides[get_admin] = lambda: None
    return TestClient(app, follow_redirects=False)


def add_booking(db: Session, name: str, starts_at: datetime, **fields) -> Booking:
    zone = db.scalars(select(Zone).where(Zone.slug == "sauna")).one()
    service = Service(
        zone_id=zone.id,
        name_ru="Сауна",
        name_en="Sauna",
        duration_minutes=60,
        price=Decimal(60),
    )
    booking = Booking(
        service=service,
        zone_id=zone.id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=1),
        name=name,
        price=Decimal(60),
        **({"phone": "+375 29 111-22-33"} | fields),
    )
    db.add(booking)
    db.commit()
    return booking


@pytest.fixture
def booking(db: Session) -> Booking:
    return add_booking(db, "Анна", NOW + timedelta(hours=1))


def test_every_address_requires_login(client: TestClient, booking: Booking):
    browser = TestClient(app, follow_redirects=False)
    assert browser.get("/admin").headers["location"] == "/admin/login"

    for action in ("confirm", "cancel", "payment"):
        response = browser.post(f"/admin/bookings/{booking.id}/{action}")
        assert response.headers["location"] == "/admin/login"
    assert booking.status == BookingStatus.NEW


def test_list_shows_upcoming_bookings(browser: TestClient, db: Session):
    add_booking(db, "Послезавтра", NOW + timedelta(days=2))
    add_booking(db, "Завтра", NOW + timedelta(days=1))
    add_booking(db, "Прошлая", NOW - timedelta(days=2))

    page = browser.get("/admin").text

    assert "Прошлая" not in page
    assert page.index("Завтра") < page.index("Послезавтра")


@pytest.mark.parametrize(
    ("q", "found"),
    [
        ("анна", True),
        ("80291112233", False),
        ("29 1112233", True),  # the phone is written differently
        ("ANNA@", True),
        ("%", False),  # not a wildcard
        ("Борис", False),
    ],
)
def test_search(browser: TestClient, db: Session, q: str, found: bool):
    add_booking(db, "Анна", NOW - timedelta(days=30), email="anna@example.com")

    page = browser.get("/admin", params={"q": q, "day": ""}).text

    assert ("+375 29 111-22-33" in page) is found


def test_day_filter_uses_local_time(browser: TestClient, db: Session):
    # Half past midnight in Minsk is still the previous day in UTC.
    night = datetime(2030, 1, 2, 0, 30, tzinfo=LOCAL_TZ)
    add_booking(db, "Анна", night)

    assert "Анна" in browser.get("/admin", params={"day": "2030-01-02"}).text
    assert "Анна" not in browser.get("/admin", params={"day": "2030-01-01"}).text


def test_confirm_pay_and_cancel(browser: TestClient, booking: Booking):
    url = f"/admin/bookings/{booking.id}"

    response = browser.post(f"{url}/confirm?q=%D0%90&day=")
    assert response.headers["location"] == "/admin?q=%D0%90&day="
    assert booking.status == BookingStatus.CONFIRMED

    browser.post(f"{url}/payment", data={"is_paid": "true"})
    assert booking.is_paid is True
    browser.post(f"{url}/payment", data={"is_paid": "false"})
    assert booking.is_paid is False

    # The visitor could not do it: less than 3 hours are left.
    assert browser.post(f"{url}/cancel").status_code == 303
    assert booking.status == BookingStatus.CANCELLED


def test_cancelled_booking_cannot_be_changed(
    browser: TestClient, db: Session, booking: Booking
):
    booking.status = BookingStatus.CANCELLED
    db.commit()

    for action in ("confirm", "cancel", "payment"):
        response = browser.post(
            f"/admin/bookings/{booking.id}/{action}", data={"is_paid": "true"}
        )
        assert response.status_code == 409
    assert browser.post("/admin/bookings/0/confirm").status_code == 404


def test_visitor_text_is_escaped(browser: TestClient, db: Session):
    add_booking(db, "<script>alert(1)</script>", NOW + timedelta(days=1))

    assert "<script>" not in browser.get("/admin").text
