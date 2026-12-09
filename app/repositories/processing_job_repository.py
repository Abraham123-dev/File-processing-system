from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool


ProcessingJobStatus = Literal[
    "queued",
    "processing",
    "succeeded",
    "failed",
]


@dataclass(frozen=True)
class ProcessingJobRecord:
    id: UUID
    file_id: UUID
    status: ProcessingJobStatus
    attempts: int
    max_attempts: int
    dispatched_at: datetime | None
    error_message: str | None


class ProcessingJobRepository:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def get_or_create_for_file(
        self,
        file_id: UUID,
    ) -> ProcessingJobRecord:
        insert_query = """
            INSERT INTO processing_jobs (file_id)
            SELECT id
            FROM files
            WHERE id = %s AND upload_status = 'validated'
            ON CONFLICT (file_id) DO NOTHING
        """
        select_query = """
            SELECT
                id,
                file_id,
                status,
                attempts,
                max_attempts,
                dispatched_at,
                error_message
            FROM processing_jobs
            WHERE file_id = %s
        """

        async with self._pool.connection() as connection:
            async with connection.cursor(
                row_factory=class_row(ProcessingJobRecord)
            ) as cursor:
                await cursor.execute(insert_query, (file_id,))
                await cursor.execute(select_query, (file_id,))
                job = await cursor.fetchone()

        if job is None:
            raise RuntimeError(
                "A processing job requires an existing validated file."
            )
        return job

    async def mark_dispatched(self, job_id: UUID) -> None:
        query = """
            UPDATE processing_jobs
            SET dispatched_at = COALESCE(dispatched_at, now()),
                error_message = CASE
                    WHEN status = 'queued' THEN NULL
                    ELSE error_message
                END,
                updated_at = now()
            WHERE id = %s AND status <> 'failed'
        """

        async with self._pool.connection() as connection:
            async with connection.cursor() as cursor:
                await cursor.execute(query, (job_id,))

    async def get_by_id(
        self,
        job_id: UUID,
    ) -> ProcessingJobRecord | None:
        query = """
            SELECT
                id,
                file_id,
                status,
                attempts,
                max_attempts,
                dispatched_at,
                error_message
            FROM processing_jobs
            WHERE id = %s
        """

        async with self._pool.connection() as connection:
            async with connection.cursor(
                row_factory=class_row(ProcessingJobRecord)
            ) as cursor:
                await cursor.execute(query, (job_id,))
                job = await cursor.fetchone()

        return job