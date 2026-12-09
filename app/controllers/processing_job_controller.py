from uuid import UUID

from app.schemas.processing_job_schema import ProcessingJobResponse
from app.services.processing_job_service import ProcessingJobService


class ProcessingJobController:
    def __init__(self, service: ProcessingJobService) -> None:
        self._service = service

    async def get_job(self, job_id: UUID) -> ProcessingJobResponse:
        job = await self._service.get_job(job_id)
        return ProcessingJobResponse(
            id=job.id,
            file_id=job.file_id,
            status=job.status,
            attempts=job.attempts,
            max_attempts=job.max_attempts,
            dispatched_at=job.dispatched_at,
        )
