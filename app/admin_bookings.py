import re
from datetime import date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BeforeValidator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.auth import AdminUser, get_admin
from app.database import DbSession
from app.models import Booking, BookingStatus, Service
from app.pages import templates
from app.schemas import LOCAL_TZ

PAGE_SIZE = 100
STATUS_NAMES = {
    BookingStatus.NEW: "Новая",
    BookingStatus.CONFIRMED: "Подтверждена",
    BookingStatus.CANCELLED: "Отменена",
}

# The dependency guards every address below, a new one cannot be left open.
router = APIRouter(
    prefix="/admin",
    include_in_schema=False,
    default_response_class=HTMLResponse,
    dependencies=[Depends(get_admin)],
)

# An empty field of a form arrives as "", not as a missing value.
OptionalDate = Annotated[date | None, BeforeValidator(lambda value: value or None)]


@router.get("")
def admin_home(
    request: Request,
    db: DbSession,
    user: AdminUser,
    q: Annotated[str, Query(max_length=100)] = "",
    day: OptionalDate = None,
):
    q = q.strip()
    context = {
        "user": user,
        "bookings": find_bookings(db, q, day),
        "q": q,
        "day": day,
        "page_size": PAGE_SIZE,
        "status_names": STATUS_NAMES,
        "local_tz": LOCAL_TZ,
    }
    return templates.TemplateResponse(request, "admin/bookings.html", context)


@router.post("/bookings/{booking_id}/confirm")
def confirm_booking(request: Request, booking_id: int, db: DbSession):
    booking = get_active_booking(db, booking_id)
    booking.status = BookingStatus.CONFIRMED
    db.commit()
    return back_to_list(request)


@router.post("/bookings/{booking_id}/cancel")
def cancel_booking(request: Request, booking_id: int, db: DbSession):
    # No 3-hour limit here: late cancellations go through the administrator.
    booking = get_active_booking(db, booking_id)
    booking.status = BookingStatus.CANCELLED
    db.commit()
    return back_to_list(request)


@router.post("/bookings/{booking_id}/payment")
def set_payment(
    request: Request, booking_id: int, db: DbSession, is_paid: Annotated[bool, Form()]
):
    booking = get_active_booking(db, booking_id)
    booking.is_paid = is_paid
    db.commit()
    return back_to_list(request)


def find_bookings(db: Session, q: str, day: date | None) -> list[Booking]:
    """Without filters: everything from today on, the nearest first."""
    query = select(Booking).options(
        joinedload(Booking.service).joinedload(Service.zone)
    )
    if q:
        fields = [
            Booking.name.icontains(q, autoescape=True),
            Booking.email.icontains(q, autoescape=True),
        ]
        # Visitors write phones differently, so only the digits are compared.
        digits = re.sub(r"\D", "", q)
        if digits:
            phone_digits = func.regexp_replace(Booking.phone, r"\D", "", "g")
            fields.append(phone_digits.contains(digits))
        query = query.where(or_(*fields))

    if day:
        query = query.where(
            Booking.starts_at >= day_start(day),
            Booking.starts_at < day_start(day + timedelta(days=1)),
        )
    elif not q:
        today = datetime.now(LOCAL_TZ).date()
        query = query.where(Booking.starts_at >= day_start(today))

    # A search over all dates shows the latest bookings first.
    order = Booking.starts_at.desc() if q and not day else Booking.starts_at
    return list(db.scalars(query.order_by(order, Booking.id).limit(PAGE_SIZE)))


def day_start(day: date) -> datetime:
    return datetime.combine(day, time(), LOCAL_TZ)


def get_active_booking(db: Session, booking_id: int) -> Booking:
    # The lock makes us read the latest status: the visitor may be cancelling now.
    booking = db.get(Booking, booking_id, with_for_update=True)
    if booking is None:
        raise HTTPException(404, "Бронь не найдена")
    if booking.status == BookingStatus.CANCELLED:
        raise HTTPException(409, "Бронь уже отменена")
    return booking


def back_to_list(request: Request) -> RedirectResponse:
    # The buttons keep the filters in their address: return to the same list.
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(f"/admin{query}", status_code=303)
