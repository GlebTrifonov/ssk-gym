from datetime import datetime, time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import GroupClass, OpeningHours, Service, Zone
from app.pages import TEXTS, today_text


def test_root_redirects_to_russian(client: TestClient):
    response = client.get("/", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "/ru"


@pytest.mark.parametrize(
    ("lang", "zone_name"), [("ru", "Купель"), ("en", "Plunge pool")]
)
def test_home_lists_zones(client: TestClient, lang: str, zone_name: str):
    response = client.get(f"/{lang}")

    assert response.status_code == 200
    assert f'<html lang="{lang}">' in response.text
    assert zone_name in response.text
    assert f"/{lang}/zones/pool" in response.text


def test_zone_page_shows_hours_classes_and_prices(client: TestClient, db: Session):
    zone = db.scalars(select(Zone).where(Zone.slug == "wrestling")).one()
    zone.opening_hours = [OpeningHours(weekday=0, opens_at=time(9), closes_at=time(21))]
    zone.group_classes = [
        GroupClass(weekday=1, starts_at=time(18), ends_at=time(19, 30), capacity=20)
    ]
    zone.services = [
        Service(
            name_ru="Занятие <b>",
            name_en="Class",
            duration_minutes=90,
            price=Decimal("12.50"),
        )
    ]
    db.commit()

    page = client.get("/ru/zones/wrestling").text

    for text in ("09:00–21:00", "Закрыто", "18:00–19:30", "12.50 BYN"):
        assert text in page
    assert "Занятие &lt;b&gt;" in page  # HTML from the database is escaped


def test_zone_page_links_to_both_languages(client: TestClient):
    page = client.get("/en/zones/pool").text

    assert '<link rel="canonical" href="http://testserver/en/zones/pool">' in page
    assert 'hreflang="ru" href="http://testserver/ru/zones/pool"' in page
    assert "<title>Plunge pool | SSK Gym</title>" in page


@pytest.mark.parametrize("path", ["/de", "/ru/zones/tennis", "/de/zones/pool"])
def test_unknown_page_returns_404(client: TestClient, path: str):
    assert client.get(path).status_code == 404


@pytest.mark.parametrize(
    ("day", "hour", "text"),
    [
        (7, 8, "Сегодня 09:00–13:00, 14:00–21:00"),  # before opening
        (7, 9, "Сейчас открыто до 13:00"),
        (7, 13, "Сегодня 09:00–13:00, 14:00–21:00"),  # a break
        (7, 14, "Сейчас открыто до 21:00"),
        (7, 21, "Сегодня 09:00–13:00, 14:00–21:00"),  # just closed
        (8, 12, "Сегодня закрыто"),
    ],
)
def test_today_text(day: int, hour: int, text: str):
    zone = Zone(
        is_active=True,
        opening_hours=[
            OpeningHours(weekday=0, opens_at=time(9), closes_at=time(13)),
            OpeningHours(weekday=0, opens_at=time(14), closes_at=time(21)),
        ],
    )

    # 7 January 2030 is a Monday.
    assert today_text(zone, datetime(2030, 1, day, hour), TEXTS["ru"]) == text


def test_today_text_without_hours():
    assert today_text(Zone(is_active=False), datetime.now(), TEXTS["ru"]) == "Скоро"
    assert today_text(Zone(is_active=True), datetime.now(), TEXTS["ru"]) == ""


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("/ru/zones/tennis", "Страница не найдена"),
        ("/en/no/such/page", "Page not found"),
        ("/unknown", "Страница не найдена"),
    ],
)
def test_browser_gets_404_page(client: TestClient, path: str, text: str):
    response = client.get(path, headers={"accept": "text/html"})

    assert response.status_code == 404
    assert text in response.text
    assert "canonical" not in response.text


def test_robots_and_sitemap(client: TestClient):
    robots = client.get("/robots.txt").text
    sitemap = client.get("/sitemap.xml")

    assert "Sitemap: http://testserver/sitemap.xml" in robots
    assert sitemap.headers["content-type"].startswith("application/xml")
    assert "<loc>http://testserver/ru</loc>" in sitemap.text
    assert "<loc>http://testserver/en/zones/sauna</loc>" in sitemap.text


def test_languages_have_the_same_texts():
    assert TEXTS["ru"].keys() == TEXTS["en"].keys()
