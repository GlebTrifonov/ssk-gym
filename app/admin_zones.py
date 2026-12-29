from datetime import datetime, time
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.auth import AdminUser, get_admin
from app.bookings import fits_hours, is_open
from app.database import DbSession
from app.models import (
    Booking,
    BookingStatus,
    BookingType,
    GroupClass,
    OpeningHours,
    Service,
    User,
    Zone,
)
from app.pages import TEXTS, Lang, templates
from app.schemas import LOCAL_TZ

router = APIRouter(
    prefix="/admin",
    include_in_schema=False,
    default_response_class=HTMLResponse,
    dependencies=[Depends(get_admin)],
)

Weekday = Annotated[int, Field(ge=0, le=6)]
Capacity = Annotated[int, Form(ge=1, le=1000)]


class ServiceForm(BaseModel):
    """Like a ModelForm in Django, but it only checks the data."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name_ru: str = Field(min_length=1, max_length=100)
    name_en: str = Field(min_length=1, max_length=100)
    duration_minutes: int = Field(ge=1, le=1440)
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)


@router.get("/zones")
def admin_zones(db: DbSession):
    slug = db.scalars(select(Zone.slug).order_by(Zone.id).limit(1)).one()
    return RedirectResponse(f"/admin/zones/{slug}", status_code=303)


@router.get("/zones/{slug}")
def admin_zone(request: Request, slug: str, db: DbSession, user: AdminUser):
    return zone_page(request, db, user, get_zone(db, slug))


@router.post("/zones/{slug}/hours")
def set_hours(
    request: Request,
    slug: str,
    db: DbSession,
    user: AdminUser,
    weekdays: Annotated[list[Weekday], Form()] = [],  # noqa: B006
    opens_at: Annotated[time | None, Form()] = None,
    closes_at: Annotated[time | None, Form()] = None,
):
    """Replace the hours of the chosen days. No time means a day off."""
    zone = get_zone(db, slug, lock=True)
    if not weekdays:
        return zone_page(request, db, user, zone, "Выберите хотя бы один день")
    if (opens_at is None) != (closes_at is None):
        return zone_page(request, db, user, zone, "Укажите и начало, и конец")
    if opens_at and closes_at and opens_at >= closes_at:
        return zone_page(request, db, user, zone, "Конец должен быть позже начала")

    db.execute(
        delete(OpeningHours).where(
            OpeningHours.zone_id == zone.id, OpeningHours.weekday.in_(weekdays)
        )
    )
    if opens_at and closes_at:
        db.add_all(
            OpeningHours(
                zone_id=zone.id, weekday=day, opens_at=opens_at, closes_at=closes_at
            )
            for day in set(weekdays)
        )
    db.commit()
    return back_to_zone(zone)


@router.post("/zones/{slug}/services")
def add_service(slug: str, db: DbSession, form: Annotated[ServiceForm, Form()]):
    zone = get_zone(db, slug, lock=True)
    db.add(Service(zone_id=zone.id, **form.model_dump()))
    db.commit()
    return back_to_zone(zone)


@router.post("/services/{service_id}")
def edit_service(service_id: int, db: DbSession, form: Annotated[ServiceForm, Form()]):
    # Bookings keep their own copy of the price, so the old ones do not change.
    service, zone = get_active_item(db, Service, service_id)
    for field, value in form.model_dump().items():
        setattr(service, field, value)
    db.commit()
    return back_to_zone(zone)


@router.post("/services/{service_id}/remove")
def remove_service(service_id: int, db: DbSession):
    service, zone = get_active_item(db, Service, service_id)
    service.is_active = False
    db.commit()
    return back_to_zone(zone)


@router.post("/zones/{slug}/classes")
def add_class(
    request: Request,
    slug: str,
    db: DbSession,
    user: AdminUser,
    weekday: Annotated[Weekday, Form()],
    starts_at: Annotated[time, Form()],
    ends_at: Annotated[time, Form()],
    capacity: Capacity,
):
    zone = get_zone(db, slug, lock=True)
    if zone.booking_type != BookingType.GROUP:
        raise HTTPException(422, "В этой зоне нет групповых занятий")
    if starts_at >= ends_at:
        return zone_page(request, db, user, zone, "Конец должен быть позже начала")
    if any(
        item.weekday == weekday and item.starts_at == starts_at
        for item in zone.group_classes
    ):
        return zone_page(request, db, user, zone, "В это время занятие уже есть")

    db.add(
        GroupClass(
            zone_id=zone.id,
            weekday=weekday,
            starts_at=starts_at,
            ends_at=ends_at,
            capacity=capacity,
        )
    )
    db.commit()
    return back_to_zone(zone)


@router.post("/classes/{class_id}")
def edit_class(class_id: int, db: DbSession, capacity: Capacity):
    # Only the places. People have booked the old time, so another time means
    # another class: remove this one and add a new one.
    group_class, zone = get_active_item(db, GroupClass, class_id)
    group_class.capacity = capacity
    db.commit()
    return back_to_zone(zone)


@router.post("/classes/{class_id}/remove")
def remove_class(class_id: int, db: DbSession):
    group_class, zone = get_active_item(db, GroupClass, class_id)
    group_class.is_active = False
    db.commit()
    return back_to_zone(zone)


def get_zone(db: Session, slug: str, lock: bool = False) -> Zone:
    # A new booking takes the same lock, so it sees the schedule either before
    # the change or after it, never in the middle.
    query = select(Zone).where(Zone.slug == slug)
    zone = db.scalar(query.with_for_update() if lock else query)
    if zone is None:
        raise HTTPException(404, "Зона не найдена")
    return zone


def get_active_item[Item: (Service, GroupClass)](
    db: Session, model: type[Item], item_id: int
) -> tuple[Item, Zone]:
    """Lock the zone, then return its service or class."""
    item = db.get(model, item_id)
    if item is None:
        raise HTTPException(404, "Не найдено")
    zone = db.get_one(Zone, item.zone_id, with_for_update=True)
    db.refresh(item)
    if not item.is_active:
        raise HTTPException(404, "Уже убрано")
    return item, zone


def find_conflicts(db: Session, zone: Zone) -> list[tuple[Booking, str]]:
    """Upcoming bookings that no longer match the schedule, with the reason.

    They stay valid: the administrator either keeps the promise or cancels.
    """
    rows = db.execute(
        select(Booking, GroupClass)
        .outerjoin(GroupClass, Booking.group_class_id == GroupClass.id)
        .options(joinedload(Booking.service))
        .where(
            Booking.zone_id == zone.id,
            Booking.status != BookingStatus.CANCELLED,
            Booking.starts_at > datetime.now(LOCAL_TZ),
        )
        .order_by(Booking.starts_at, Booking.id)
    )
    conflicts = []
    for booking, group_class in rows:
        if group_class and not group_class.is_active:
            conflicts.append((booking, "Занятие убрано"))
        elif not booking.service.is_active:
            conflicts.append((booking, "Услуга убрана"))
        elif not fits_hours(booking, zone.opening_hours):
            conflicts.append((booking, "Вне часов работы"))
    return conflicts


def zone_page(
    request: Request, db: Session, user: User, zone: Zone, error: str = ""
) -> HTMLResponse:
    context = {
        "user": user,
        "zone": zone,
        "zones": db.scalars(select(Zone).order_by(Zone.id)).all(),
        "conflicts": find_conflicts(db, zone),
        "closed_classes": {
            item.id
            for item in zone.group_classes
            if not is_open(
                zone.opening_hours, item.weekday, item.starts_at, item.ends_at
            )
        },
        "weekdays": TEXTS[Lang.RU]["weekdays"],
        "local_tz": LOCAL_TZ,
        "error": error,
    }
    return templates.TemplateResponse(
        request, "admin/zone.html", context, status_code=422 if error else 200
    )


def back_to_zone(zone: Zone) -> RedirectResponse:
    return RedirectResponse(f"/admin/zones/{zone.slug}", status_code=303)
