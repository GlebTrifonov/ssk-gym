import json
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import DbSession
from app.models import News, Zone
from app.schemas import LOCAL_TZ

APP_DIR = Path(__file__).parent


class Lang(StrEnum):
    RU = "ru"
    EN = "en"


TEXTS = {
    lang: json.loads((APP_DIR / "locales" / f"{lang}.json").read_text("utf-8"))
    for lang in Lang
}

NEWS_LIMIT = 50

templates = Jinja2Templates(APP_DIR / "templates")
router = APIRouter(include_in_schema=False, default_response_class=HTMLResponse)


def get_lang(lang: str) -> Lang:
    # Lang in the path itself would answer 422 to any unknown address, not 404.
    if lang not in TEXTS:
        raise HTTPException(404, "Страница не найдена")
    return Lang(lang)


PageLang = Annotated[Lang, Depends(get_lang)]


@router.get("/")
def root():
    return RedirectResponse(f"/{Lang.RU}")


# These two stand before /{lang}, or it would take their addresses.
@router.get("/robots.txt")
def robots(request: Request):
    sitemap_url = request.url_for("sitemap")
    return PlainTextResponse(f"User-agent: *\nDisallow:\nSitemap: {sitemap_url}\n")


@router.get("/sitemap.xml")
def sitemap(request: Request, db: DbSession):
    slugs = db.scalars(select(Zone.slug).order_by(Zone.id)).all()
    urls = [request.url_for("home", lang=lang) for lang in Lang]
    urls += [request.url_for("news_page", lang=lang) for lang in Lang]
    urls += [
        request.url_for("zone_page", lang=lang, slug=slug)
        for slug in slugs
        for lang in Lang
    ]
    return templates.TemplateResponse(
        request, "sitemap.xml", {"urls": urls}, media_type="application/xml"
    )


@router.get("/{lang}")
def home(request: Request, lang: PageLang, db: DbSession):
    # selectinload = prefetch_related: hours of all zones in one extra query.
    zones = db.scalars(
        select(Zone).options(selectinload(Zone.opening_hours)).order_by(Zone.id)
    ).all()
    now = datetime.now(LOCAL_TZ)
    cards = [(zone, today_text(zone, now, TEXTS[lang])) for zone in zones]
    return render(request, "home.html", lang, cards=cards)


@router.get("/{lang}/zones/{slug}")
def zone_page(request: Request, lang: PageLang, slug: str, db: DbSession):
    zone = db.scalar(select(Zone).where(Zone.slug == slug))
    if zone is None:
        raise HTTPException(404, "Зона не найдена")
    return render(request, "zone.html", lang, zone=zone)


@router.get("/{lang}/news")
def news_page(request: Request, lang: PageLang, db: DbSession):
    # A draft has no date: NULL <= today is not true, so it is left out as well.
    news = db.scalars(
        select(News)
        .where(News.published_on <= datetime.now(LOCAL_TZ).date())
        .order_by(News.published_on.desc(), News.id.desc())
        .limit(NEWS_LIMIT)
    ).all()
    return render(request, "news.html", lang, news=news)


def today_text(zone: Zone, now: datetime, texts: dict) -> str:
    """What to tell a visitor about the zone right now."""
    if not zone.is_active:
        return texts["soon"]
    if not zone.opening_hours:
        return ""

    periods = [item for item in zone.opening_hours if item.weekday == now.weekday()]
    for item in periods:
        if item.opens_at <= now.time() < item.closes_at:
            return f"{texts['open_until']} {item.closes_at:%H:%M}"
    if not periods:
        return texts["closed_today"]
    hours = ", ".join(f"{p.opens_at:%H:%M}–{p.closes_at:%H:%M}" for p in periods)
    return f"{texts['today']} {hours}"


def render(request: Request, template: str, lang: Lang, **context) -> HTMLResponse:
    # The same page in every language: for the switcher and for search engines.
    params = request.path_params
    urls = {
        code: request.url_for(
            request.scope["endpoint"].__name__, **params | {"lang": code}
        )
        for code in Lang
    }
    context |= {"lang": lang, "t": TEXTS[lang], "urls": urls}
    return templates.TemplateResponse(request, template, context)


def not_found_page(request: Request) -> HTMLResponse:
    first_part = request.url.path.split("/")[1]
    lang = Lang(first_part) if first_part in TEXTS else Lang.RU
    urls = {code: request.url_for("home", lang=code) for code in Lang}
    context = {"lang": lang, "t": TEXTS[lang], "urls": urls}
    return templates.TemplateResponse(request, "404.html", context, status_code=404)
