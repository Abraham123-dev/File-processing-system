import asyncio

from fastapi import FastAPI
import pytest

from app.main import lifespan


class FakePool:
    def __init__(self) -> None:
        self.opened = False
        self.closed = False

    async def open(self, *, wait: bool = False) -> None:
        assert wait is True
        self.opened = True

    async def close(self) -> None:
        self.closed = True


class FakeStorage:
    def __init__(self) -> None:
        self.opened = False
        self.closed = False

    async def open(self) -> None:
        self.opened = True

    async def close(self) -> None:
        self.closed = True


def test_lifespan_opens_and_closes_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool = FakePool()
    storage = FakeStorage()
    monkeypatch.setattr(
        "app.main.create_async_connection_pool",
        lambda: pool,
    )
    monkeypatch.setattr("app.main.R2Storage", lambda: storage)
    app = FastAPI()

    async def run_lifespan() -> None:
        async with lifespan(app):
            assert pool.opened
            assert storage.opened
            assert app.state.db_pool is pool
            assert app.state.r2_storage is storage
        assert storage.closed
        assert pool.closed

    asyncio.run(run_lifespan())
