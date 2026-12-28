from datetime import time
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Zone(Base):
    __tablename__ = "zones"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(50), unique=True)
    name_ru: Mapped[str] = mapped_column(String(100))
    name_en: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool]

    opening_hours: Mapped[list["OpeningHours"]] = relationship(
        order_by="(OpeningHours.weekday, OpeningHours.opens_at)"
    )
    services: Mapped[list["Service"]] = relationship(order_by="Service.id")
    group_classes: Mapped[list["GroupClass"]] = relationship(
        order_by="(GroupClass.weekday, GroupClass.starts_at)"
    )


class OpeningHours(Base):
    __tablename__ = "opening_hours"
    __table_args__ = (
        UniqueConstraint("zone_id", "weekday", "opens_at"),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="opening_hours_weekday"),
        CheckConstraint("closes_at > opens_at", name="opening_hours_time_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    weekday: Mapped[int] = mapped_column(SmallInteger)  # 0 = Monday
    opens_at: Mapped[time]
    closes_at: Mapped[time]


class Service(Base):
    __tablename__ = "services"
    __table_args__ = (
        CheckConstraint("duration_minutes > 0", name="services_duration_positive"),
        CheckConstraint("price >= 0", name="services_price_not_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    name_ru: Mapped[str] = mapped_column(String(100))
    name_en: Mapped[str] = mapped_column(String(100))
    duration_minutes: Mapped[int]
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # BYN


class GroupClass(Base):
    __tablename__ = "group_classes"
    __table_args__ = (
        UniqueConstraint("zone_id", "weekday", "starts_at"),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="group_classes_weekday"),
        CheckConstraint("ends_at > starts_at", name="group_classes_time_order"),
        CheckConstraint("capacity > 0", name="group_classes_capacity_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    weekday: Mapped[int] = mapped_column(SmallInteger)  # 0 = Monday
    starts_at: Mapped[time]
    ends_at: Mapped[time]
    capacity: Mapped[int]
