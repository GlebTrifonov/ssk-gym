from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Self
from zoneinfo import ZoneInfo

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    model_validator,
)

LOCAL_TZ = ZoneInfo("Europe/Minsk")

# The database returns UTC, visitors need the building's time.
LocalDatetime = Annotated[
    datetime, AfterValidator(lambda value: value.astimezone(LOCAL_TZ))
]


class ReadSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OpeningHoursRead(ReadSchema):
    weekday: int
    opens_at: time
    closes_at: time


class ServiceRead(ReadSchema):
    id: int
    name_ru: str
    name_en: str
    duration_minutes: int
    price: Decimal


class GroupClassRead(ReadSchema):
    id: int
    weekday: int
    starts_at: time
    ends_at: time
    capacity: int


class ZoneRead(ReadSchema):
    slug: str
    name_ru: str
    name_en: str
    is_active: bool


class ZoneDetail(ZoneRead):
    opening_hours: list[OpeningHoursRead]
    services: list[ServiceRead]
    group_classes: list[GroupClassRead]


class BookingCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    service_id: int
    day: date
    group_class_id: int | None = None  # for a group class
    start_hour: int | None = Field(default=None, ge=0, le=23)  # for a whole zone
    hours: int = Field(default=1, ge=1, le=24)  # for a whole zone
    name: str = Field(min_length=1, max_length=100)
    phone: str | None = Field(default=None, pattern=r"^\+?[0-9 ()-]{7,19}$")
    email: EmailStr | None = None

    @model_validator(mode="after")
    def check_contact(self) -> Self:
        if self.phone is None and self.email is None:
            raise ValueError("Укажите телефон или почту")
        return self


class BookingRead(ReadSchema):
    token: str
    service: ServiceRead
    starts_at: LocalDatetime
    ends_at: LocalDatetime
    name: str
    price: Decimal
    status: str
    is_paid: bool
