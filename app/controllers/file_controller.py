from app.schemas.file_schema import (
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
        