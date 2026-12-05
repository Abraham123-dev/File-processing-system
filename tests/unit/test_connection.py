import asyncio

import pytest

from app.database.connection import create_async_connection_pool


def test_create_connection_pool_requires_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.database.connection.load_dotenv", lambda _: False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_async_connection_pool()


def test_create_connection_pool_remains_closed_until_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://test:test@localhost:5432/test_db",
    )
    pool = create_async_connection_pool()

    try:
        assert pool.closed
    finally:
        asyncio.run(pool.close())
