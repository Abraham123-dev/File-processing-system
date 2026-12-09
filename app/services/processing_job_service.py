from uuid import UUID

from app.repositories.processing_job_repository import (
    ProcessingJobRecord,
    ProcessingJobRepository,
)


class ProcessingJobNotFoundError(Exception):
    pass


class ProcessingJobService:
    def __init__(self, repository: ProcessingJobRepository) -> None:
        self._repository = repository

    async def get_job(self, job_id: UUID) -> ProcessingJobRecord:
        job = await self._repository.get_by_id(job_id)
        if job is None:
            raise ProcessingJobNotFoundError
        return job
