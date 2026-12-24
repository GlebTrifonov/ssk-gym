from collections.abc import Iterator
from datetime import time
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import GroupClass, OpeningHours, Service, Zone


@pytest.fixture
def db() -> Iterator[Session]:
    # Tests never commit, so closing the session discards everything they add.
    with SessionLocal() as session:
        yield session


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
