from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_admin
from app.main import app
from app.models import News
from app.schemas import LOCAL_TZ

TODAY = datetime.now(LOCAL_TZ).date()
FORM = {
    "title_ru": "Открытие",
    "title_en": "Opening",
    "text_ru": "Ждём вас",
    "text_en": "Welcome",
    "published_on": TODAY.isoformat(),
}


@pytest.fixture
def browser(client: TestClient) -> TestClient:
    app.dependency_overrides[get_admin] = lambda: None
    return TestClient(app, follow_redirects=False)


def add_news(db: Session, title: str, published_on: date | None) -> News:
    item = News(
        title_ru=title,
        title_en=f"{title} EN",
        text_ru="Текст",
        text_en="Text",
        published_on=published_on,
    )
    db.add(item)
    db.commit()
    return item


def test_every_address_requires_admin(client: TestClient, db: Session):
    item = add_news(db, "Новость", TODAY)
    browser = TestClient(app, follow_redirects=False)

    for path in ("", "/new", f"/{item.id}"):
        response = browser.get(f"/admin/news{path}")
        assert response.headers["location"] == "/admin/login"
    for path in ("/new", f"/{item.id}", f"/{item.id}/delete"):
        response = browser.post(f"/admin/news{path}", data=FORM)
        assert response.headers["location"] == "/admin/login"
    assert db.scalars(select(News.title_ru)).all() == ["Новость"]


def test_add_edit_and_delete(browser: TestClient, db: Session):
    assert "Новостей пока нет." in browser.get("/ru/news").text
    assert browser.get("/admin/news/new").status_code == 200

    response = browser.post("/admin/news/new", data=FORM)
    assert response.headers["location"] == "/admin/news"
    assert "Открытие" in browser.get("/ru/news").text
    page = browser.get("/en/news").text
    assert "Opening" in page
    assert "Открытие" not in page

    url = f"/admin/news/{db.scalars(select(News.id)).one()}"
    assert "Ждём вас" in browser.get(url).text
    browser.post(url, data=FORM | {"title_ru": "Перенос"})
    page = browser.get("/ru/news").text
    assert "Перенос" in page
    assert "Открытие" not in page

    browser.post(f"{url}/delete")
    assert "Перенос" not in browser.get("/ru/news").text
    assert browser.get(url).status_code == 404
    assert browser.post(url, data=FORM).status_code == 404
    assert browser.post(f"{url}/delete").status_code == 404


def test_site_shows_only_published_news_latest_first(browser: TestClient, db: Session):
    add_news(db, "Вчерашняя", TODAY - timedelta(days=1))
    add_news(db, "Сегодняшняя", TODAY)
    add_news(db, "Завтрашняя", TODAY + timedelta(days=1))
    add_news(db, "Черновая", None)

    page = browser.get("/ru/news").text
    assert page.index("Сегодняшняя") < page.index("Вчерашняя")
    assert "Завтрашняя" not in page
    assert "Черновая" not in page

    admin_page = browser.get("/admin/news").text
    for text in ("На сайте", "Запланирована", "Черновик"):
        assert text in admin_page


def test_empty_date_makes_a_draft(browser: TestClient, db: Session):
    item = add_news(db, "Новость", TODAY)

    browser.post(f"/admin/news/{item.id}", data=FORM | {"published_on": ""})

    db.refresh(item)
    assert item.published_on is None


@pytest.mark.parametrize(
    "changes",
    [
        {"title_ru": "  "},
        {"title_en": "x" * 201},
        {"text_en": ""},
        {"published_on": "tomorrow"},
    ],
)
def test_bad_news_is_rejected(browser: TestClient, db: Session, changes: dict):
    response = browser.post("/admin/news/new", data=FORM | changes)

    assert response.status_code == 422
    assert db.scalars(select(News)).all() == []


def test_html_is_escaped(browser: TestClient, db: Session):
    item = add_news(db, "<script>alert(1)</script>", TODAY)

    for url in ("/ru/news", "/admin/news", f"/admin/news/{item.id}"):
        assert "<script>" not in browser.get(url).text


def test_news_page_is_in_the_menu_and_sitemap(client: TestClient):
    assert 'href="http://testserver/en/news"' in client.get("/en").text
    assert "<loc>http://testserver/ru/news</loc>" in client.get("/sitemap.xml").text
    assert client.get("/de/news").status_code == 404
