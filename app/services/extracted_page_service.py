from typing import Literal
from uuid import UUID

from app.repositories.extracted_page_repository import (
    ExtractedPageRecord,
    ExtractedPageRepository,
)
from app.repositories.processing_job_repository import (
    ProcessingJobRecord,
    ProcessingJobRepository,
    ProcessingJobStatus,
)
from app.services.processing_job_service import ProcessingJobNotFoundError


class ProcessingJobNotReadyError(Exception):
    def __init__(
        self,
        status: Literal["queued", "processing"],
    ) -> None:
        self.status = status
        super().__init__(f"Processing job is {status}.")


class ProcessingJobFailedError(Exception):
    status: Literal["failed"] = "failed"

    def __init__(self, error_message: str | None) -> None:
        self.error_message = error_message
        super().__init__("PDF processing failed.")


class ExtractedPageService:
    def __init__(
        self,
        processing_jobs: ProcessingJobRepository,
        extracted_pages: ExtractedPageRepository,
    ) -> None:
        self._processing_jobs = processing_jobs
        self._extracted_pages = extracted_pages

    async def get_pages(
        self,
        job_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[ExtractedPageRecord]:
        if limit < 1:
            raise ValueError("Page limit must be at least 1.")
        if offset < 0:
            raise ValueError("Page offset cannot be negative.")

        job: ProcessingJobRecord | None = (
            await self._processing_jobs.get_by_id(job_id)
        )
        if job is None:
            raise ProcessingJobNotFoundError
        if job.status == "failed":
            raise ProcessingJobFailedError(job.error_message)
        if job.status != "succeeded":
            status: ProcessingJobStatus = job.status
            raise ProcessingJobNotReadyError(status)

        return await self._extracted_pages.get_for_file(
            job.file_id,
            limit=limit,
            offset=offset,
        )
