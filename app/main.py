from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Zone
from app.schemas import ZoneDetail, ZoneRead

DbSession = Annotated[Session, Depends(get_db)]

app = FastAPI(title="SSK Gym")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/db")
def health_db(db: DbSession) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"database": "ok"}


@app.get("/zones", response_model=list[ZoneRead])
def list_zones(db: DbSession):
    return db.scalars(select(Zone).order_by(Zone.id)).all()


@app.get("/zones/{slug}", response_model=ZoneDetail)
def get_zone(slug: str, db: DbSession):
    zone = db.scalar(select(Zone).where(Zone.slug == slug))
    if zone is None:
        raise HTTPException(status_code=404, detail="Зона не найдена")
    return zone
