import asyncio
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.repositories.processing_job_repository import (
    ProcessingJobRecord,
    ProcessingJobRepository,
)
from app.routes.processing_job_routes import get_processing_job
from app.schemas.processing_job_schema import ProcessingJobResponse
from app.services.processing_job_service import (
    ProcessingJobService,
)
from app.controllers.processing_job_controller import ProcessingJobController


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


def create_processing_job(job_id: UUID) -> ProcessingJobRecord:
    return ProcessingJobRecord(
        id=job_id,
        file_id=uuid4(),
        status="processing",
        attempts=1,
        max_attempts=3,
        dispatched_at=datetime.now(timezone.utc),
        error_message=None,
    )


def create_controller(
    job: ProcessingJobRecord | None,
) -> ProcessingJobController:
    repository = FakeProcessingJobRepository(job)
    return ProcessingJobController(ProcessingJobService(repository))


def test_get_processing_job_returns_job_response() -> None:
    job_id = uuid4()
    job = create_processing_job(job_id)
    controller = create_controller(job)

    response = asyncio.run(get_processing_job(job_id, controller))

    assert response == ProcessingJobResponse(
        id=job.id,
        file_id=job.file_id,
        status=job.status,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        dispatched_at=job.dispatched_at,
    )


def test_get_processing_job_returns_404_for_unknown_job() -> None:
    job_id = uuid4()
    controller = create_controller(None)

    with pytest.raises(HTTPException) as error:
        asyncio.run(get_processing_job(job_id, controller))

    assert error.value.status_code == 404
    assert error.value.detail == "Processing job not found."
