# SSK Gym

Website and booking system for a multi-purpose building: a wrestling gym, a sauna, a plunge pool and a cafe. Visitors see opening hours and prices and book without an account; staff manage everything in an admin area.

Work in progress. The roadmap and design decisions are in [docs/plan.md](docs/plan.md) (in Russian).

## What works

- Public pages in Russian and English, with news and a sitemap
- JSON API for zones, opening hours, prices and bookings
- Two kinds of booking: a place in a group class, or a whole zone for some hours
- Protection from double booking: a row lock plus a PostgreSQL exclusion constraint, tested with parallel requests
- Admin area: login with server-side sessions, booking search, confirmation, cancellation and payment marks, editing of prices, opening hours, group classes and news
- Telegram notifications about new bookings, without personal data

Next: a booking form with a calendar.

## Stack

Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, PostgreSQL 17, Jinja2. Tooling: uv, ruff, pytest, pre-commit, Docker Compose, GitHub Actions.

## Run

You need Docker and [uv](https://docs.astral.sh/uv/).

```sh
cp .env.example .env                    # then set your own password
docker compose up --build -d            # database, migrations and the site
uv run python -m scripts.demo_data      # made-up hours and prices
uv run python -m app.create_admin       # your admin account
```

- Site: http://localhost:8000
- Admin area: http://localhost:8000/admin
- API docs: http://localhost:8000/docs

For Telegram notifications set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` and check them with `uv run python -m app.telegram`.

## Test

The tests need the running database. They create a separate one (`<POSTGRES_DB>_test`) and do not touch your data.

```sh
uv run pytest
```
