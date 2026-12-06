from uuid import UUID

from app.schemas.file_schema import (
    UploadCompletionResponse,
    UploadInitiationRequest,
    UploadInitiationResponse,
)
from app.services.file_service import FileService

#this coordinate the req to the service and return the response to the client
class FileController:
    def __init__(self, service: FileService) -> None:
        self._service = service

    async def initiate_upload(
        self,
        request: UploadInitiationRequest,
    ) -> UploadInitiationResponse:
        return await self._service.initiate_upload(request)

    async def complete_upload(
        self,
        file_id: UUID,
    ) -> UploadCompletionResponse:
        return await self._service.complete_upload(file_id)
        