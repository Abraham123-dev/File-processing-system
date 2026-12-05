import os
from pathlib import Path

from dotenv import load_dotenv
from psycopg_pool import AsyncConnectionPool


def create_async_connection_pool() -> AsyncConnectionPool:
    """Create the unopened asynchronous application database pool."""
    project_root = Path(__file__).resolve().parents[2]
    load_dotenv(project_root / ".env")

    database_url = os.environ.get("DATABASE_URL")
    if database_url is None or not database_url.strip():
        raise RuntimeError("The DATABASE_URL environment variable must be set.")

    return AsyncConnectionPool(
        conninfo=database_url.strip(),
        min_size=1,
        max_size=5,
        open=False,
    )
