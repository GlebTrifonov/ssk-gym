from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import engine as app_engine
from app.database import get_db
from app.main import app


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """Create an empty test database and run all migrations on it."""
    test_url = app_engine.url.set(database=f"{app_engine.url.database}_test")

    autocommit = app_engine.execution_options(isolation_level="AUTOCOMMIT")
    with autocommit.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{test_url.database}"'))
        connection.execute(text(f'CREATE DATABASE "{test_url.database}"'))

    engine = create_engine(test_url)
    config = Config("alembic.ini")
    config.attributes["engine"] = engine
    command.upgrade(config, "head")

    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def no_telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests must not write to the real chat from .env."""
    monkeypatch.setattr(settings, "telegram_bot_token", None)


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    # commit() inside a test only closes a savepoint. The outer transaction is
    # rolled back at the end, so nothing stays in the database.
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()
