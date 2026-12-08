import os
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import psycopg
from dotenv import load_dotenv


@dataclass(frozen=True)
class WorkerProcessingJob:
    file_id: UUID
    storage_key: str
    attempts: int
    max_attempts: int


class WorkerProcessingRepository:
    def __init__(self) -> None:
        project_root = Path(__file__).resolve().parents[2]
        load_dotenv(project_root / ".env")

        database_url = os.environ.get("DATABASE_URL", "").strip()
        if not database_url:
            raise RuntimeError(
                "DATABASE_URL must be configured for PDF workers."
            )
        self._database_url = database_url

    def start_job(
        self,
        job_id: UUID,
        *,
        redelivered: bool,
    ) -> WorkerProcessingJob | None:
        query = """
            SELECT j.file_id, f.storage_key, j.attempts, j.max_attempts, j.status
            FROM processing_jobs AS j
            JOIN files AS f ON f.id = j.file_id
            WHERE j.id = %s
            FOR UPDATE OF j
        """
        with psycopg.connect(self._database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(query, (job_id,))
                job = cursor.fetchone()
                if job is None:
                    raise LookupError(f"Processing job {job_id} does not exist.")

                file_id, storage_key, attempts, max_attempts, status = job
                if status in {"succeeded", "failed"}:
                    return None
                if status == "processing" and not redelivered:
                    return None
                if attempts >= max_attempts:
                    cursor.execute(
                        """
                        UPDATE processing_jobs
                        SET status = 'failed',
                            completed_at = now(),
                            updated_at = now()
                        WHERE id = %s
                        """,
                        (job_id,),
                    )
                    return None

                cursor.execute(
                    """
                    UPDATE processing_jobs
                    SET status = 'processing',
                        attempts = attempts + 1,
                        started_at = COALESCE(started_at, now()),
                        updated_at = now()
                    WHERE id = %s
                    RETURNING attempts
                    """,
                    (job_id,),
                )
                attempt_row = cursor.fetchone()
                if attempt_row is None:
                    raise RuntimeError("Could not claim the processing job.")

                return WorkerProcessingJob(
                    file_id=file_id,
                    storage_key=storage_key,
                    attempts=attempt_row[0],
                    max_attempts=max_attempts,
                )

    def save_extracted_pages(
        self,
        *,
        job_id: UUID,
        file_id: UUID,
        pages: list[tuple[int, str]],
    ) -> None:
        with psycopg.connect(self._database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE processing_jobs
                    SET status = 'succeeded',
                        error_message = NULL,
                        completed_at = now(),
                        updated_at = now()
                    WHERE id = %s AND status = 'processing'
                    RETURNING id
                    """,
                    (job_id,),
                )
                if cursor.fetchone() is None:
                    return

                cursor.executemany(
                    """
                    INSERT INTO extracted_pages (file_id, page_number, extracted_text)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (file_id, page_number)
                    DO UPDATE SET extracted_text = EXCLUDED.extracted_text
                    """,
                    [
                        (file_id, page_number, text)
                        for page_number, text in pages
                    ],
                )

    def record_failure(
        self,
        *,
        job_id: UUID,
        error: Exception,
        should_retry: bool,
    ) -> None:
        with psycopg.connect(self._database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE processing_jobs
                    SET status = %s,
                        error_message = %s,
                        completed_at = CASE WHEN %s THEN NULL ELSE now() END,
                        updated_at = now()
                    WHERE id = %s AND status = 'processing'
                    """,
                    (
                        "queued" if should_retry else "failed",
                        str(error)[:2000],
                        should_retry,
                        job_id,
                    ),
                )
