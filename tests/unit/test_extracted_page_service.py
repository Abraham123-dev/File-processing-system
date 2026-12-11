import asyncio
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from app.repositories.extracted_page_repository import (
    ExtractedPageRecord,
    ExtractedPageRepository,
)
from app.repositories.processing_job_repository import (
    ProcessingJobRecord,
    ProcessingJobRepository,
    ProcessingJobStatus,
)
from app.services.extracted_page_service import (
    ExtractedPageService,
    ProcessingJobFailedError,
    ProcessingJobNotReadyError,
)
from app.services.processing_job_service import ProcessingJobNotFoundError


class FakeProcessingJobRepository(ProcessingJobRepository):
    def __init__(self, job: ProcessingJobRecord | None) -> None:
        self.job = job
        self.requested_job_id: UUID | None = None

    async def get_by_id(
        self,
        job_id: UUID,
    ) -> ProcessingJobRecord | None:
        self.requested_job_id = job_id
        if self.job is not None and self.job.id == job_id:
            return self.job
        return None


class FakeExtractedPageRepository(ExtractedPageRepository):
    def __init__(self, pages: list[ExtractedPageRecord]) -> None:
        self.pages = pages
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


def create_service(
    job: ProcessingJobRecord | None,
    pages: list[ExtractedPageRecord] | None = None,
) -> tuple[
    ExtractedPageService,
    FakeProcessingJobRepository,
    FakeExtractedPageRepository,
]:
    jobs = FakeProcessingJobRepository(job)
    extracted_pages = FakeExtractedPageRepository(pages or [])
    return ExtractedPageService(jobs, extracted_pages), jobs, extracted_pages


def test_get_pages_uses_job_file_id_and_pagination() -> None:
    job = create_job("succeeded")
    pages = [
        ExtractedPageRecord(page_number=2, extracted_text="second page"),
    ]
    service, jobs, extracted_pages = create_service(job, pages)

    result = asyncio.run(
        service.get_pages(job.id, limit=10, offset=10)
    )

    assert result == pages
    assert jobs.requested_job_id == job.id
    assert extracted_pages.requested_file_id == job.file_id
    assert extracted_pages.requested_limit == 10
    assert extracted_pages.requested_offset == 10


def test_get_pages_raises_when_job_does_not_exist() -> None:
    job_id = uuid4()
    service, jobs, extracted_pages = create_service(None)

    with pytest.raises(ProcessingJobNotFoundError):
        asyncio.run(service.get_pages(job_id, limit=10, offset=0))

    assert jobs.requested_job_id == job_id
    assert extracted_pages.requested_file_id is None


@pytest.mark.parametrize("status", ["queued", "processing"])
def test_get_pages_requires_job_to_be_succeeded(status: str) -> None:
    job = create_job(status)
    service, _, extracted_pages = create_service(job)

    with pytest.raises(ProcessingJobNotReadyError) as error:
        asyncio.run(service.get_pages(job.id, limit=10, offset=0))

    assert error.value.status == status
    assert extracted_pages.requested_file_id is None


def test_get_pages_raises_failed_error_with_saved_error_message() -> None:
    job = create_job(
        "failed",
        error_message="Temporary storage unavailable.",
    )
    service, _, extracted_pages = create_service(job)

    with pytest.raises(ProcessingJobFailedError) as error:
        asyncio.run(service.get_pages(job.id, limit=10, offset=0))

    assert error.value.status == "failed"
    assert error.value.error_message == "Temporary storage unavailable."
    assert extracted_pages.requested_file_id is None


@pytest.mark.parametrize(
    ("limit", "offset"),
    [(0, 0), (10, -1)],
)
def test_get_pages_rejects_invalid_pagination(
    limit: int,
    offset: int,
) -> None:
    service, _, _ = create_service(create_job("succeeded"))

    with pytest.raises(ValueError):
        asyncio.run(service.get_pages(uuid4(), limit=limit, offset=offset))
