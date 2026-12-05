from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database.connection import create_connection_pool


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    pool = create_connection_pool()
    try:
        pool.open(wait=True)
        app.state.db_pool = pool
        yield
    finally:
        pool.close()


app = FastAPI(lifespan=lifespan)
