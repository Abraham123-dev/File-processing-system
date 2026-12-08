import asyncio
from uuid import UUID

import pymupdf
import psycopg
from botocore.exceptions import BotoCoreError, ClientError

from app.repositories.worker_processing_repository import (
    WorkerProcessingRepository,
)
from app.storage.r2_storage import R2Storage
from app.validators.pdf_validator import MAX_UPLOAD_SIZE_BYTES


class ProcessingRetryRequested(Exception):
    def __init__(
        self,
        *,
        error: Exception,
        countdown_seconds: int,
        max_retries: int,
    ) -> None:
        super().__init__(str(error))
        self.error = error
        self.countdown_seconds = countdown_seconds
        self.max_retries = max_retries


class PdfProcessingService:
    def __init__(
        self,
        repository: WorkerProcessingRepository,
    ) -> None:
        self._repository = repository

    def process_job(
        self,
        job_id: UUID,
        *,
        redelivered: bool,
    ) -> None:
        job = self._repository.start_job(
            job_id,
            redelivered=redelivered,
        )
        if job is None:
            return

        try:
            content = self._download_pdf(job.storage_key)
            pages = self._extract_pages(content)
            self._repository.save_extracted_pages(
                job_id=job_id,
                file_id=job.file_id,
                pages=pages,
            )
        except Exception as error:
            should_retry = (
                self._is_retryable(error)
                and job.attempts < job.max_attempts
            )
            self._repository.record_failure(
                job_id=job_id,
                error=error,
                should_retry=should_retry,
            )
            if should_retry:
                raise ProcessingRetryRequested(
                    error=error,
                    countdown_seconds=min(2**job.attempts, 60),
                    max_retries=job.max_attempts - 1,
                ) from error
            raise

    @staticmethod
    def _download_pdf(storage_key: str) -> bytes:
        async def download() -> bytes:
            storage = R2Storage()
            await storage.open()
            try:
                return await storage.download_object(
                    storage_key,
                    max_bytes=MAX_UPLOAD_SIZE_BYTES,
                )
            finally:
                await storage.close()

        return asyncio.run(download())

    @staticmethod
    def _extract_pages(content: bytes) -> list[tuple[int, str]]:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            return [
                (page_number, page.get_text())
                for page_number, page in enumerate(document, start=1)
            ]

    @staticmethod
    def _is_retryable(error: Exception) -> bool:
        if isinstance(
            error,
            (
                BotoCoreError,
                psycopg.OperationalError,
                psycopg.InterfaceError,
                OSError,
                TimeoutError,
            ),
        ):
            return True
        if isinstance(error, ClientError):
            response = error.response
            status_code = response.get("ResponseMetadata", {}).get(
                "HTTPStatusCode", 0
            )
            error_code = response.get("Error", {}).get("Code")
            return status_code >= 500 or error_code in {
                "RequestTimeout",
                "SlowDown",
                "Throttling",
                "ThrottlingException",
            }
        return False
