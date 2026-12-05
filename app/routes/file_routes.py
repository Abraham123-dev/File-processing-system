from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status, Request
from app.controllers.file_controller import FileController
from app.repositories.file_repository import FileRepository
from app.schemas.file_schema import (
    UploadInitiationRequest,
    UploadInitiationResponse,
)
from app.services.file_service import FileService
from app.storage.r2_storage import R2Storage

router = APIRouter(prefix="/files", tags=["files"])

def get_file_controller(request: Request) -> FileController:
    repository = FileRepository(request.app.state.db_pool)
    storage: R2Storage = request.app.state.r2_storage
    service = FileService(repository, storage)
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