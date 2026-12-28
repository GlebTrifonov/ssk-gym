from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.create_admin import create_admin
from app.main import app
from app.models import LoginSession, User, UserRole

EMAIL = "admin@example.com"
PASSWORD = "correct horse battery"


@pytest.fixture
def admin(db: Session) -> User:
    return create_admin(db, EMAIL, PASSWORD)


@pytest.fixture
def browser(client: TestClient) -> Iterator[TestClient]:
    # HTTPS, because the session cookie is not sent over plain HTTP.
    yield TestClient(app, base_url="https://testserver", follow_redirects=False)


def log_in(browser: TestClient, email: str = EMAIL, password: str = PASSWORD):
    return browser.post("/admin/login", data={"email": email, "password": password})


def assert_logged_out(browser: TestClient) -> None:
    response = browser.get("/admin")
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"


def test_admin_requires_login(browser: TestClient):
    assert_logged_out(browser)
    assert browser.get("/admin/login").status_code == 200


def test_login_opens_admin(browser: TestClient, admin: User):
    response = log_in(browser, email=" Admin@Example.com ")

    assert response.status_code == 303
    cookie = response.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=lax", "path=/admin"):
        assert flag in cookie
    page = browser.get("/admin")
    assert page.status_code == 200
    assert EMAIL in page.text


@pytest.mark.parametrize(
    ("email", "password"), [(EMAIL, "wrong password"), ("no@example.com", PASSWORD)]
)
def test_wrong_login_gets_the_same_answer(
    browser: TestClient, admin: User, email: str, password: str
):
    response = log_in(browser, email, password)

    assert response.status_code == 401
    assert "Неверная почта или пароль" in response.text
    assert_logged_out(browser)


def test_logout_ends_session_on_the_server(browser: TestClient, admin: User):
    log_in(browser)
    token = browser.cookies["session"]

    browser.post("/admin/logout")

    # Even a copied cookie does not work any more.
    browser.cookies.set("session", token)
    assert_logged_out(browser)


def test_expired_session_does_not_work(browser: TestClient, db: Session, admin: User):
    log_in(browser)
    db.execute(update(LoginSession).values(expires_at=datetime.now(UTC)))
    db.commit()

    assert_logged_out(browser)


def test_disabled_user_loses_access_at_once(
    browser: TestClient, db: Session, admin: User
):
    log_in(browser)
    admin.is_active = False
    db.commit()

    assert_logged_out(browser)
    assert log_in(browser).status_code == 401


def test_editor_has_no_admin_rights(browser: TestClient, db: Session, admin: User):
    admin.role = UserRole.EDITOR
    db.commit()
    log_in(browser)

    assert browser.get("/admin").status_code == 403


def test_database_keeps_no_password_and_no_token(
    browser: TestClient, db: Session, admin: User
):
    log_in(browser)

    assert admin.password_hash.startswith("$argon2id$")
    assert (
        db.scalars(select(LoginSession)).one().token_hash != browser.cookies["session"]
    )


@pytest.mark.parametrize(
    ("email", "password"),
    [("not an email", PASSWORD), ("new@example.com", "short"), (EMAIL, PASSWORD)],
)
def test_create_admin_rejects_bad_data(
    db: Session, admin: User, email: str, password: str
):
    with pytest.raises(ValueError):
        create_admin(db, email, password)
