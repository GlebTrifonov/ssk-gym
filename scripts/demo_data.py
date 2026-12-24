"""Fill the development database with made-up hours, prices and classes.

Run: uv run python -m scripts.demo_data
"""

from datetime import time
from decimal import Decimal

from sqlalchemy import select

from app.database import SessionLocal
from app.models import GroupClass, OpeningHours, Service, Zone

ALL_WEEK = range(7)
TUESDAY, THURSDAY = 1, 3


def every_day(opens_at: time, closes_at: time) -> list[OpeningHours]:
    return [
        OpeningHours(weekday=day, opens_at=opens_at, closes_at=closes_at)
        for day in ALL_WEEK
    ]


def main() -> None:
    with SessionLocal() as db:
        if db.scalar(select(Service).limit(1)):
            print("Данные уже есть, ничего не меняю.")
            return

        zones = {zone.slug: zone for zone in db.scalars(select(Zone))}

        pool = zones["pool"]
        pool.opening_hours = every_day(time(8), time(22))
        pool.services = [
            Service(
                name_ru="Взрослый, 1 час",
                name_en="Adult, 1 hour",
                duration_minutes=60,
                price=Decimal("15.00"),
            ),
            Service(
                name_ru="Детский, 1 час",
                name_en="Child, 1 hour",
                duration_minutes=60,
                price=Decimal("9.00"),
            ),
        ]

        sauna = zones["sauna"]
        sauna.opening_hours = every_day(time(12), time(23))
        sauna.services = [
            Service(
                name_ru="Сауна целиком, 1 час",
                name_en="Whole sauna, 1 hour",
                duration_minutes=60,
                price=Decimal("60.00"),
            )
        ]

        wrestling = zones["wrestling"]
        wrestling.opening_hours = every_day(time(9), time(21))
        wrestling.services = [
            Service(
                name_ru="Групповое занятие",
                name_en="Group class",
                duration_minutes=90,
                price=Decimal("12.00"),
            )
        ]
        wrestling.group_classes = [
            GroupClass(
                weekday=day, starts_at=time(18), ends_at=time(19, 30), capacity=20
            )
            for day in (TUESDAY, THURSDAY)
        ]

        db.commit()
        print("Демо-данные добавлены.")


if __name__ == "__main__":
    main()
