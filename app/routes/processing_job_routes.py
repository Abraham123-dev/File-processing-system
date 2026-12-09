from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.controllers.processing_job_controller import ProcessingJobController
from app.repositories.processing_job_repository import (
    ProcessingJobRepository,
)
from app.schemas.processing_job_schema import ProcessingJobResponse
from app.services.processing_job_service import (
    ProcessingJobNotFoundError,
    ProcessingJobService,
)

router = APIRouter(prefix="/processing-jobs", tags=["processing jobs"])


def get_processing_job_controller(
    request: Request,
) -> ProcessingJobController:
    repository = ProcessingJobRepository(request.app.state.db_pool)
    service = ProcessingJobService(repository)
    return ProcessingJobController(service)


@router.get(
    "/{job_id}",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_200_OK,
)
async def get_processing_job(
    job_id: UUID,
    controller: Annotated[
        ProcessingJobController,
        Depends(get_processing_job_controller),
    ],
) -> ProcessingJobResponse:
    try:
        return await controller.get_job(job_id)
    except ProcessingJobNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Processing job not found.",
        ) from error
