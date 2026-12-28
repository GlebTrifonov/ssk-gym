from datetime import UTC, datetime, time
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Booking, GroupClass, OpeningHours, Service, Zone


@pytest.fixture
def pool(db: Session) -> Zone:
    return db.scalars(select(Zone).where(Zone.slug == "pool")).one()


def test_service_keeps_exact_price(db: Session, pool: Zone):
    service = Service(
        name_ru="Тест", name_en="Test", duration_minutes=60, price=Decimal("0.30")
    )
    pool.services.append(service)
    db.flush()
    db.refresh(service)

    assert service.zone_id == pool.id
    assert service.price == Decimal("0.30")


@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        (
            OpeningHours(weekday=7, opens_at=time(8), closes_at=time(22)),
            "opening_hours_weekday",
        ),
        (
            OpeningHours(weekday=0, opens_at=time(22), closes_at=time(8)),
            "opening_hours_time_order",
        ),
        (
            Service(name_ru="Т", name_en="T", duration_minutes=0, price=Decimal(1)),
            "services_duration_positive",
        ),
        (
            Service(name_ru="Т", name_en="T", duration_minutes=60, price=Decimal(-1)),
            "services_price_not_negative",
        ),
        (
            GroupClass(weekday=7, starts_at=time(18), ends_at=time(19), capacity=20),
            "group_classes_weekday",
        ),
        (
            GroupClass(weekday=1, starts_at=time(19), ends_at=time(18), capacity=20),
            "group_classes_time_order",
        ),
        (
            GroupClass(weekday=1, starts_at=time(18), ends_at=time(19), capacity=0),
            "group_classes_capacity_positive",
        ),
    ],
)
def test_database_rejects_invalid_rows(db: Session, pool: Zone, row, constraint: str):
    row.zone_id = pool.id
    db.add(row)

    with pytest.raises(IntegrityError, match=constraint):
        db.flush()


def test_database_rejects_overlapping_bookings(db: Session, pool: Zone):
    # Two services of one zone: the zone is what must not be booked twice.
    services = [
        Service(name_ru="Т", name_en="T", duration_minutes=60, price=Decimal(1))
        for _ in range(2)
    ]
    pool.services.extend(services)
    db.flush()

    def add(service: Service, start_hour: int, end_hour: int, status: str = "new"):
        db.add(
            Booking(
                service=service,
                zone_id=pool.id,
                starts_at=datetime(2030, 1, 1, start_hour, tzinfo=UTC),
                ends_at=datetime(2030, 1, 1, end_hour, tzinfo=UTC),
                name="Иван",
                phone="+375290000000",
                price=Decimal(1),
                status=status,
            )
        )
        db.flush()

    add(services[0], 10, 12)
    add(services[0], 12, 13)  # starts when the first one ends
    add(services[0], 10, 12, status="cancelled")

    with pytest.raises(IntegrityError, match="bookings_no_overlap"):
        add(services[1], 11, 12)
