from pydantic import BaseModel, ConfigDict


class ZoneRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name_ru: str
    name_en: str
    is_active: bool
