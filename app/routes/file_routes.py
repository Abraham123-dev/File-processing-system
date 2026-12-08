from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.controllers.file_controller import FileController
from app.repositories.file_repository import FileRepository
from app.repositories.processing_job_repository import ProcessingJobRepository
from app.schemas.file_schema import (
    UploadCompletionResponse,
    UploadInitiationRequest,
    UploadInitiationResponse,
)
from app.services.file_service import (
    FileRecordNotFoundError,
    FileService,
    InvalidUploadedFileError,
    UploadAlreadyRejectedError,
    UploadNotReadyError,
)
from app.storage.r2_storage import R2Storage
from app.workers.queue import ProcessingQueueUnavailableError

router = APIRouter(prefix="/files", tags=["files"])


def get_file_controller(request: Request) -> FileController:
    repository = FileRepository(request.app.state.db_pool)
    processing_jobs = ProcessingJobRepository(request.app.state.db_pool)
    storage: R2Storage = request.app.state.r2_storage
    service = FileService(repository, storage, processing_jobs)
    return FileController(service)


@router.post(
    "/initiate",
    response_model=UploadInitiationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def initiate_upload(
    payload: UploadInitiationRequest,
    controller: Annotated[FileController, Depends(get_file_controller)],
) -> UploadInitiationResponse:
    return await controller.initiate_upload(payload)


@router.post(
    "/{file_id}/complete",
    response_model=UploadCompletionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def complete_upload(
    file_id: UUID,
    controller: Annotated[FileController, Depends(get_file_controller)],
) -> UploadCompletionResponse:
    try:
        return await controller.complete_upload(file_id)
    except FileRecordNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File record not found.",
        ) from error
    except UploadNotReadyError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The uploaded object is not available in storage yet.",
        ) from error
    except InvalidUploadedFileError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from error
    except UploadAlreadyRejectedError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This file upload has already been rejected.",
        ) from error
    except ProcessingQueueUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "The file was validated, but processing could not be queued. "
                "Retry this completion request."
            ),
        ) from error