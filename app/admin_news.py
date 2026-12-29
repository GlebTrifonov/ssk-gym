from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin_bookings import OptionalDate
from app.auth import AdminUser, get_admin
from app.database import DbSession
from app.models import News
from app.pages import templates
from app.schemas import LOCAL_TZ

router = APIRouter(
    prefix="/admin/news",
    include_in_schema=False,
    default_response_class=HTMLResponse,
    dependencies=[Depends(get_admin)],
)

Title = Annotated[str, Field(min_length=1, max_length=200)]
# Browsers send a line break as two characters, so the page allows only half of it.
Body = Annotated[str, Field(min_length=1, max_length=10_000)]


class NewsForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title_ru: Title
    title_en: Title
    text_ru: Body
    text_en: Body
    published_on: OptionalDate = None


@router.get("")
def admin_news(request: Request, db: DbSession, user: AdminUser):
    # Drafts first, then the latest.
    news = db.scalars(
        select(News).order_by(News.published_on.desc().nulls_first(), News.id.desc())
    ).all()
    context = {"user": user, "news": news, "today": today()}
    return templates.TemplateResponse(request, "admin/news.html", context)


# Before /{news_id}, or it would take this address.
@router.get("/new")
def new_news(request: Request, user: AdminUser):
    context = {"user": user, "item": None, "today": today()}
    return templates.TemplateResponse(request, "admin/news_form.html", context)


@router.post("/new")
def add_news(db: DbSession, form: Annotated[NewsForm, Form()]):
    db.add(News(**form.model_dump()))
    db.commit()
    return back_to_list()


@router.get("/{news_id}")
def news_item(request: Request, news_id: int, db: DbSession, user: AdminUser):
    context = {"user": user, "item": get_news(db, news_id), "today": today()}
    return templates.TemplateResponse(request, "admin/news_form.html", context)


@router.post("/{news_id}")
def edit_news(news_id: int, db: DbSession, form: Annotated[NewsForm, Form()]):
    item = get_news(db, news_id)
    for field, value in form.model_dump().items():
        setattr(item, field, value)
    db.commit()
    return back_to_list()


@router.post("/{news_id}/delete")
def delete_news(news_id: int, db: DbSession):
    # Really deleted, unlike a service: nothing refers to the news.
    db.delete(get_news(db, news_id))
    db.commit()
    return back_to_list()


def get_news(db: Session, news_id: int) -> News:
    item = db.get(News, news_id)
    if item is None:
        raise HTTPException(404, "Новость не найдена")
    return item


def today() -> date:
    return datetime.now(LOCAL_TZ).date()


def back_to_list() -> RedirectResponse:
    return RedirectResponse("/admin/news", status_code=303)
