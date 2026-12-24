from typing import Annotated

from fastapi import Depends, FastAPI
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Zone
from app.schemas import ZoneRead

app = FastAPI(title="SSK Gym")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/db")
def health_db(db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"database": "ok"}


@app.get("/zones", response_model=list[ZoneRead])
def list_zones(db: Annotated[Session, Depends(get_db)]):
    return db.scalars(select(Zone).order_by(Zone.id)).all()
