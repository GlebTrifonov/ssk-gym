from collections.abc import Sequence
from datetime import datetime, time, timedelta

from fastapi import APIRouter, BackgroundTasks, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import telegram
from app.database import DbSession
from app.models import (
    Booking,
    BookingStatus,
    BookingType,
    GroupClass,
    OpeningHours,
    Service,
    Zone,
)
from app.schemas import LOCAL_TZ, BookingCreate, BookingRead

CANCEL_BEFORE = timedelta(hours=3)
BOOK_AHEAD = timedelta(days=90)

router = APIRouter(prefix="/bookings")


@router.post("", response_model=BookingRead, status_code=201)
def create_booking(data: BookingCreate, db: DbSession, tasks: BackgroundTasks):
    service = db.get(Service, data.service_id)
    if service is None:
        raise HTTPException(404, "Услуга не найдена")

    # SELECT ... FOR UPDATE: a parallel request for the same zone waits here until
    # this one commits, and then its checks already see the new booking.
    zone = db.get_one(Zone, service.zone_id, with_for_update=True)
    # Read again: the price may have changed while we waited for the lock.
    db.refresh(service)
    if not (zone.is_active and service.is_active and zone.booking_type):
        raise HTTPException(422, "Эта услуга не бронируется")

    now = datetime.now(LOCAL_TZ)
    if data.day > now.date() + BOOK_AHEAD:
        raise HTTPException(422, "Бронь открыта на 90 дней вперёд")

    if zone.booking_type == BookingType.GROUP:
        booking = build_group_booking(db, data, service)
    else:
        booking = build_whole_booking(data, service)

    if booking.starts_at <= now:
        raise HTTPException(422, "Это время уже прошло")
    check_opening_hours(db, booking)

    if zone.booking_type == BookingType.GROUP:
        check_free_places(db, booking)
    else:
        check_zone_is_free(db, booking)

    db.add(booking)
    db.commit()
    # Runs after the response, so the visitor does not wait for Telegram.
    tasks.add_task(telegram.send_message, telegram.new_booking_text(booking))
    return booking


@router.get("/{token}", response_model=BookingRead)
def get_booking(token: str, db: DbSession):
    return find_booking(db, token)


@router.post("/{token}/cancel", response_model=BookingRead)
def cancel_booking(token: str, db: DbSession):
    booking = find_booking(db, token)
    if booking.status == BookingStatus.CANCELLED:
        return booking
    if booking.starts_at - datetime.now(LOCAL_TZ) < CANCEL_BEFORE:
        raise HTTPException(
            409, "До начала меньше 3 часов, для отмены позвоните администратору"
        )

    booking.status = BookingStatus.CANCELLED
    db.commit()
    return booking


def find_booking(db: Session, token: str) -> Booking:
    booking = db.scalar(select(Booking).where(Booking.token == token))
    if booking is None:
        raise HTTPException(404, "Бронь не найдена")
    return booking


def build_group_booking(db: Session, data: BookingCreate, service: Service) -> Booking:
    if data.group_class_id is None:
        raise HTTPException(422, "Выберите занятие")
    group_class = db.get(GroupClass, data.group_class_id)
    if (
        group_class is None
        or not group_class.is_active
        or group_class.zone_id != service.zone_id
    ):
        raise HTTPException(404, "Занятие не найдено")
    if group_class.weekday != data.day.weekday():
        raise HTTPException(422, "В этот день занятия нет")

    return Booking(
        service=service,
        zone_id=service.zone_id,
        group_class_id=group_class.id,
        starts_at=datetime.combine(data.day, group_class.starts_at, LOCAL_TZ),
        ends_at=datetime.combine(data.day, group_class.ends_at, LOCAL_TZ),
        price=service.price,
        name=data.name,
        phone=data.phone,
        email=data.email,
    )


def build_whole_booking(data: BookingCreate, service: Service) -> Booking:
    if data.start_hour is None:
        raise HTTPException(422, "Выберите время начала")
    units, rest = divmod(data.hours * 60, service.duration_minutes)
    if rest:
        raise HTTPException(422, "Столько часов забронировать нельзя")

    starts_at = datetime.combine(data.day, time(data.start_hour), LOCAL_TZ)
    return Booking(
        service=service,
        zone_id=service.zone_id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=data.hours),
        price=service.price * units,
        name=data.name,
        phone=data.phone,
        email=data.email,
    )


def check_opening_hours(db: Session, booking: Booking) -> None:
    hours = db.scalars(
        select(OpeningHours).where(OpeningHours.zone_id == booking.zone_id)
    ).all()
    if not fits_hours(booking, hours):
        raise HTTPException(422, "В это время закрыто")


def fits_hours(booking: Booking, hours: Sequence[OpeningHours]) -> bool:
    starts_at = booking.starts_at.astimezone(LOCAL_TZ)
    ends_at = booking.ends_at.astimezone(LOCAL_TZ)
    return starts_at.date() == ends_at.date() and is_open(
        hours, starts_at.weekday(), starts_at.time(), ends_at.time()
    )


def is_open(
    hours: Sequence[OpeningHours], weekday: int, starts_at: time, ends_at: time
) -> bool:
    return any(
        item.weekday == weekday
        and item.opens_at <= starts_at
        and item.closes_at >= ends_at
        for item in hours
    )


def check_free_places(db: Session, booking: Booking) -> None:
    group_class = db.get_one(GroupClass, booking.group_class_id)
    taken = db.scalar(
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.group_class_id == group_class.id,
            Booking.starts_at == booking.starts_at,
            Booking.status != BookingStatus.CANCELLED,
        )
    )
    if taken >= group_class.capacity:
        raise HTTPException(409, "Свободных мест нет")


def check_zone_is_free(db: Session, booking: Booking) -> None:
    # Two periods overlap when each one starts before the other ends.
    overlapping = db.scalar(
        select(Booking.id)
        .where(
            Booking.zone_id == booking.zone_id,
            Booking.starts_at < booking.ends_at,
            Booking.ends_at > booking.starts_at,
            Booking.status != BookingStatus.CANCELLED,
        )
        .limit(1)
    )
    if overlapping is not None:
        raise HTTPException(409, "Это время уже занято")
