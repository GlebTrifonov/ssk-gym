import json
import logging
from http.client import InvalidURL
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import telegram
from app.config import settings
from app.models import Booking, Service
from tests.test_bookings import CONTACTS, DAY, add_service

TOKEN = "123:test-token"


@pytest.fixture
def sauna(db: Session) -> Service:
    return add_service(db, "sauna", "60.00")


@pytest.fixture
def requests(monkeypatch: pytest.MonkeyPatch) -> list:
    """Turn the bot on and collect its requests instead of sending them."""
    monkeypatch.setattr(settings, "telegram_bot_token", SecretStr(TOKEN))
    monkeypatch.setattr(settings, "telegram_chat_id", "-100500")
    sent = []

    def fake_urlopen(request, timeout):
        sent.append(request)
        return BytesIO(b"{}")

    monkeypatch.setattr(telegram, "urlopen", fake_urlopen)
    return sent


def book(client: TestClient, service: Service, start_hour: int = 18):
    data = {
        "service_id": service.id,
        "day": DAY.isoformat(),
        "start_hour": start_hour,
        "hours": 2,
        **CONTACTS,
    }
    return client.post("/bookings", json=data)


def test_new_booking_is_reported(
    client: TestClient, db: Session, sauna: Service, requests: list
):
    assert book(client, sauna).status_code == 201

    [request] = requests
    assert request.full_url == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    message = json.loads(request.data)
    assert message["chat_id"] == "-100500"
    booking = db.scalars(select(Booking)).one()
    assert message["text"].splitlines() == [
        f"Новая бронь №{booking.id}",
        f"{sauna.zone.name_ru}: Тест",
        f"{DAY:%d.%m.%Y}, 18:00–20:00",
        "120.00 BYN",
        "Контакты посетителя в админке",
    ]


def test_message_has_no_personal_data(
    client: TestClient, db: Session, sauna: Service, requests: list
):
    book(client, sauna)

    booking = db.scalars(select(Booking)).one()
    text = json.loads(requests[0].data)["text"]
    assert booking.name not in text
    assert booking.phone not in text
    assert booking.token not in text


def test_refused_booking_is_not_reported(
    client: TestClient, sauna: Service, requests: list
):
    book(client, sauna)
    assert book(client, sauna).status_code == 409
    assert len(requests) == 1


@pytest.mark.parametrize(
    "error",
    [
        URLError("no network"),
        TimeoutError(),
        HTTPError(f"https://x/bot{TOKEN}", 401, "Unauthorized", None, None),
        InvalidURL(f"bad address /bot{TOKEN}"),
    ],
)
def test_telegram_error_does_not_break_booking(
    client: TestClient,
    sauna: Service,
    requests: list,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
):
    def broken_urlopen(request, timeout):
        raise error

    monkeypatch.setattr(telegram, "urlopen", broken_urlopen)
    with caplog.at_level(logging.WARNING):
        assert book(client, sauna).status_code == 201

    assert "Telegram message not sent" in caplog.text
    assert TOKEN not in caplog.text


def test_nothing_is_sent_without_settings(
    client: TestClient,
    sauna: Service,
    requests: list,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(settings, "telegram_bot_token", None)
    assert book(client, sauna).status_code == 201
    assert requests == []
