from fastapi import FastAPI, HTTPException
from sqlalchemy import select, text

from app import bookings
from app.database import DbSession
from app.models import Zone
from app.schemas import ZoneDetail, ZoneRead

app = FastAPI(title="SSK Gym")
app.include_router(bookings.router)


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
