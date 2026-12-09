from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from app.routes.file_routes import router as file_router
from app.routes.processing_job_routes import router as processing_job_router

from fastapi import FastAPI

from app.database.connection import create_async_connection_pool
from app.storage.r2_storage import R2Storage


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    pool = create_async_connection_pool()
    storage = R2Storage()
    try:
        await pool.open(wait=True)
        await storage.open()
        app.state.db_pool = pool
        app.state.r2_storage = storage
        yield
    finally:
        try:
            await storage.close()
        finally:
            await pool.close()


app = FastAPI(lifespan=lifespan)
app.include_router(file_router)
app.include_router(processing_job_router)