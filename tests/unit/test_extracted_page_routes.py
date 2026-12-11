import asyncio
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.controllers.extracted_page_controller import ExtractedPageController
from app.repositories.extracted_page_repository import (
    ExtractedPageRecord,
    ExtractedPageRepository,
)
from app.repositories.processing_job_repository import (
    ProcessingJobRecord,
    ProcessingJobRepository,
    ProcessingJobStatus,
)
from app.routes.processing_job_routes import get_processing_job_pages
from app.schemas.extracted_page_schema import (
    ExtractedPageResponse,
    ExtractedPagesResponse,
)
from app.services.extracted_page_service import ExtractedPageService


class FakeProcessingJobRepository(ProcessingJobRepository):
    def __init__(self, job: ProcessingJobRecord | None) -> None:
        self.job = job

    async def get_by_id(
        self,
        job_id: UUID,
    ) -> ProcessingJobRecord | None:
        if self.job is not None and self.job.id == job_id:
            return self.job
        return None


class FakeExtractedPageRepository(ExtractedPageRepository):
    def __init__(self) -> None:
        self.pages = [
            ExtractedPageRecord(
                page_number=1,
                extracted_text="Extracted page text",
            )
        ]
        self.requested_file_id: UUID | None = None
        self.requested_limit: int | None = None
        self.requested_offset: int | None = None

    async def get_for_file(
        self,
        file_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[ExtractedPageRecord]:
        self.requested_file_id = file_id
        self.requested_limit = limit
        self.requested_offset = offset
        return self.pages


def create_job(
    status: ProcessingJobStatus,
    *,
    error_message: str | None = None,
) -> ProcessingJobRecord:
    return ProcessingJobRecord(
        id=uuid4(),
        file_id=uuid4(),
        status=status,
        attempts=1,
        max_attempts=3,
        dispatched_at=datetime.now(timezone.utc),
        error_message=error_message,
    )


def create_controller(
    job: ProcessingJobRecord | None,
) -> tuple[ExtractedPageController, FakeExtractedPageRepository]:
    jobs = FakeProcessingJobRepository(job)
    pages = FakeExtractedPageRepository()
    return ExtractedPageController(ExtractedPageService(jobs, pages)), pages


def test_get_processing_job_pages_returns_paginated_page_text() -> None:
    job = create_job("succeeded")
    controller, page_repository = create_controller(job)

    response = asyncio.run(
        get_processing_job_pages(
            job.id,
            controller,
            limit=25,
            offset=50,
        )
    )

    assert response == ExtractedPagesResponse(
        job_id=job.id,
        status="succeeded",
        limit=25,
        offset=50,
        pages=[
            ExtractedPageResponse(
                page_number=1,
                extracted_text="Extracted page text",
            )
        ],
    )
    assert page_repository.requested_file_id == job.file_id
    assert page_repository.requested_limit == 25
    assert page_repository.requested_offset == 50


def test_get_processing_job_pages_returns_404_for_unknown_job() -> None:
    controller, _ = create_controller(None)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            get_processing_job_pages(
                uuid4(),
                controller,
                limit=50,
                offset=0,
            )
        )

    assert error.value.status_code == 404


@pytest.mark.parametrize("job_status", ["queued", "processing", "failed"])
def test_get_processing_job_pages_returns_409_when_pages_unavailable(
    job_status: ProcessingJobStatus,
) -> None:
    job = create_job(job_status, error_message="Internal worker detail.")
    controller, page_repository = create_controller(job)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            get_processing_job_pages(
                job.id,
                controller,
                limit=50,
                offset=0,
            )
        )

    assert error.value.status_code == 409
    assert page_repository.requested_file_id is None
    assert "Internal worker detail." not in str(error.value.detail)
