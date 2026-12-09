import asyncio
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from app.repositories.processing_job_repository import (
    ProcessingJobRecord,
    ProcessingJobRepository,
)
from app.services.processing_job_service import (
    ProcessingJobNotFoundError,
    ProcessingJobService,
)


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


def create_processing_job(job_id: UUID) -> ProcessingJobRecord:
    return ProcessingJobRecord(
        id=job_id,
        file_id=uuid4(),
        status="queued",
        attempts=0,
        max_attempts=3,
        dispatched_at=datetime.now(timezone.utc),
        error_message=None,
    )


def test_get_job_returns_job_from_repository() -> None:
    job_id = uuid4()
    job = create_processing_job(job_id)
    repository = FakeProcessingJobRepository(job)
    service = ProcessingJobService(repository)

    result = asyncio.run(service.get_job(job_id))

    assert result == job
    assert repository.requested_job_id == job_id


def test_get_job_raises_when_job_does_not_exist() -> None:
    job_id = uuid4()
    repository = FakeProcessingJobRepository(None)
    service = ProcessingJobService(repository)

    with pytest.raises(ProcessingJobNotFoundError):
        asyncio.run(service.get_job(job_id))

    assert repository.requested_job_id == job_id
