import asyncio

from fastapi import FastAPI
import pytest

from app.main import lifespan


class FakePool:
    def __init__(self) -> None:
        self.opened = False
        self.closed = False

    def open(self, *, wait: bool = False) -> None:
        assert wait is True
        self.opened = True

    def close(self) -> None:
        self.closed = True


def test_lifespan_opens_and_closes_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool = FakePool()
    monkeypatch.setattr("app.main.create_connection_pool", lambda: pool)
    app = FastAPI()

    async def run_lifespan() -> None:
        async with lifespan(app):
            assert pool.opened
            assert app.state.db_pool is pool
        assert pool.closed

    asyncio.run(run_lifespan())
