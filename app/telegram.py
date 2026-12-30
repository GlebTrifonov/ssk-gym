"""Tell the staff chat in Telegram about new bookings."""

import json
import logging
from http.client import HTTPException
from urllib.request import Request, urlopen

from app.config import settings
from app.models import Booking
from app.schemas import LOCAL_TZ

API_URL = "https://api.telegram.org"
TIMEOUT_SECONDS = 5

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(settings.telegram_bot_token and settings.telegram_chat_id)


def new_booking_text(booking: Booking) -> str:
    """No name or contacts here: personal data stays in the admin area."""
    starts_at = booking.starts_at.astimezone(LOCAL_TZ)
    ends_at = booking.ends_at.astimezone(LOCAL_TZ)
    return (
        f"Новая бронь №{booking.id}\n"
        f"{booking.service.zone.name_ru}: {booking.service.name_ru}\n"
        f"{starts_at:%d.%m.%Y, %H:%M}–{ends_at:%H:%M}\n"
        f"{booking.price} BYN\n"
        "Контакты посетителя в админке"
    )


def send_message(text: str) -> bool:
    """Never raises: the booking is already saved, whatever happens to Telegram."""
    if not is_configured():
        return False

    token = settings.telegram_bot_token.get_secret_value()
    request = Request(
        f"{API_URL}/bot{token}/sendMessage",
        data=json.dumps({"chat_id": settings.telegram_chat_id, "text": text}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS):
            return True
    except (OSError, HTTPException) as error:
        # Only the type and the HTTP code: the full text may include the address,
        # and the address includes the token.
        logger.warning(
            "Telegram message not sent: %s %s",
            type(error).__name__,
            getattr(error, "code", ""),
        )
        return False


if __name__ == "__main__":  # uv run python -m app.telegram
    if not is_configured():
        raise SystemExit("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env")
    if not send_message("Проверка: уведомления о бронях работают"):
        raise SystemExit(1)
    print("Sent")
