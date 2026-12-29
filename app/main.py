from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import admin, admin_bookings, admin_news, admin_zones, bookings, pages
from app.database import DbSession
from app.models import Zone
from app.schemas import ZoneDetail, ZoneRead

app = FastAPI(title="SSK Gym")
app.include_router(bookings.router)
app.include_router(admin.router)
app.include_router(admin_bookings.router)
app.include_router(admin_zones.router)
app.include_router(admin_news.router)
app.mount("/static", StaticFiles(directory=pages.APP_DIR / "static"), name="static")


# The Starlette class also covers addresses that match no route at all.
@app.exception_handler(StarletteHTTPException)
async def show_http_error(request: Request, error: StarletteHTTPException):
    """A browser gets a 404 page, everyone else gets the usual JSON."""
    if error.status_code == 404 and "text/html" in request.headers.get("accept", ""):
        return pages.not_found_page(request)
    return await http_exception_handler(request, error)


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


# Last, because /{lang} matches any one-part address, /health and /zones included.
app.include_router(pages.router)
