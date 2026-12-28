from datetime import time
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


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
