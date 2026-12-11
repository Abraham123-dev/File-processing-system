from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.controllers.extracted_page_controller import ExtractedPageController
from app.controllers.processing_job_controller import ProcessingJobController
from app.repositories.extracted_page_repository import (
    ExtractedPageRepository,
)
from app.repositories.processing_job_repository import (
    ProcessingJobRepository,
)
from app.schemas.extracted_page_schema import ExtractedPagesResponse
from app.schemas.processing_job_schema import ProcessingJobResponse
from app.services.extracted_page_service import (
    ExtractedPageService,
    ProcessingJobFailedError,
    ProcessingJobNotReadyError,
)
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


def get_extracted_page_controller(
    request: Request,
) -> ExtractedPageController:
    pool = request.app.state.db_pool
    processing_jobs = ProcessingJobRepository(pool)
    extracted_pages = ExtractedPageRepository(pool)
    service = ExtractedPageService(processing_jobs, extracted_pages)
    return ExtractedPageController(service)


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


@router.get(
    "/{job_id}/pages",
    response_model=ExtractedPagesResponse,
    status_code=status.HTTP_200_OK,
)
async def get_processing_job_pages(
    job_id: UUID,
    controller: Annotated[
        ExtractedPageController,
        Depends(get_extracted_page_controller),
    ],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExtractedPagesResponse:
    try:
        return await controller.get_pages(
            job_id,
            limit=limit,
            offset=offset,
        )
    except ProcessingJobNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Processing job not found.",
        ) from error
    except ProcessingJobNotReadyError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "status": error.status,
                "error": "Extracted pages are not ready yet.",
            },
        ) from error
    except ProcessingJobFailedError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "status": error.status,
                "error": "PDF processing failed. Contact support with the job ID.",
            },
        ) from error
