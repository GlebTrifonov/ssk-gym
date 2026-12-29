import secrets
from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class BookingType(StrEnum):
    GROUP = "group"  # a place in a group class
    WHOLE = "whole"  # the whole zone for some time


class BookingStatus(StrEnum):
    NEW = "new"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class UserRole(StrEnum):
    ADMIN = "admin"
    EDITOR = "editor"  # prices, schedule and news, no access to money


class Zone(Base):
    __tablename__ = "zones"
    __table_args__ = (
        CheckConstraint(
            "booking_type IN ('group', 'whole')", name="zones_booking_type"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(50), unique=True)
    name_ru: Mapped[str] = mapped_column(String(100))
    name_en: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool]
    booking_type: Mapped[str | None] = mapped_column(String(20))  # None = no booking

    opening_hours: Mapped[list["OpeningHours"]] = relationship(
        order_by="(OpeningHours.weekday, OpeningHours.opens_at)"
    )
    # Only the active ones, so that no page can show a removed service by mistake.
    services: Mapped[list["Service"]] = relationship(
        primaryjoin="and_(Zone.id == Service.zone_id, Service.is_active)",
        order_by="Service.id",
        back_populates="zone",
    )
    group_classes: Mapped[list["GroupClass"]] = relationship(
        primaryjoin="and_(Zone.id == GroupClass.zone_id, GroupClass.is_active)",
        order_by="(GroupClass.weekday, GroupClass.starts_at)",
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
    # Removed services stay in the table: old bookings refer to them.
    is_active: Mapped[bool] = mapped_column(default=True)

    zone: Mapped["Zone"] = relationship(back_populates="services")


class GroupClass(Base):
    __tablename__ = "group_classes"
    __table_args__ = (
        # Unique among active classes only: a removed one does not take the time.
        Index(
            "group_classes_active_start",
            "zone_id",
            "weekday",
            "starts_at",
            unique=True,
            postgresql_where=text("is_active"),
        ),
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
    is_active: Mapped[bool] = mapped_column(default=True)  # False = removed


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="bookings_time_order"),
        CheckConstraint("price >= 0", name="bookings_price_not_negative"),
        CheckConstraint(
            "status IN ('new', 'confirmed', 'cancelled')", name="bookings_status"
        ),
        CheckConstraint(
            "phone IS NOT NULL OR email IS NOT NULL", name="bookings_has_contact"
        ),
        # The last line of defence for whole-zone bookings, whatever code writes them.
        # A range includes its start but not its end: 18-20 and 20-21 do not overlap.
        ExcludeConstraint(
            ("zone_id", "="),
            (text("tstzrange(starts_at, ends_at)"), "&&"),
            where=text("group_class_id IS NULL AND status <> 'cancelled'"),
            name="bookings_no_overlap",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(
        String(64), unique=True, default=lambda: secrets.token_urlsafe(32)
    )
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    # Copied from the service: a constraint cannot look into another table.
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    group_class_id: Mapped[int | None] = mapped_column(ForeignKey("group_classes.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(254))
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # BYN, at booking time
    status: Mapped[str] = mapped_column(String(20), default=BookingStatus.NEW)
    is_paid: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    service: Mapped["Service"] = relationship()


class News(Base):
    __tablename__ = "news"

    id: Mapped[int] = mapped_column(primary_key=True)
    title_ru: Mapped[str] = mapped_column(String(200))
    title_en: Mapped[str] = mapped_column(String(200))
    text_ru: Mapped[str] = mapped_column(Text)
    text_en: Mapped[str] = mapped_column(Text)
    # None = a draft. A future date = the site shows the news from that day on.
    published_on: Mapped[date | None]


class User(Base):
    """An employee. Visitors book without an account."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'editor')", name="users_role"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)  # lower case
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=True)


class LoginSession(Base):
    __tablename__ = "login_sessions"

    # Only a hash: a stolen copy of the database does not let anyone in.
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
