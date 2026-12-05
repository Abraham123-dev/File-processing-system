from uuid import uuid4

from app.repositories.file_repository import FileRepository
from app.schemas.file_schema import (
    UploadInitiationRequest,
    UploadInitiationResponse,
)
from app.storage.r2_storage import (
    PDF_CONTENT_TYPE,
    UPLOAD_URL_EXPIRY_SECONDS,
    R2Storage,
)
from app.validators.pdf_validator import validate_upload_metadata


class FileService:
    def __init__(
        self,
        repository: FileRepository,
        storage: R2Storage,
    ) -> None:
        self._repository = repository
        self._storage = storage

    async def initiate_upload(
        self,
        request: UploadInitiationRequest,
    ) -> UploadInitiationResponse:
        filename = validate_upload_metadata(
            filename=request.filename,
            file_size_bytes=request.file_size_bytes,
            content_type=request.content_type,
        )

        file_id = uuid4()
        staging_key = f"staging/{file_id}.pdf"
        final_key = f"files/{file_id}.pdf"
        upload_url = await self._storage.generate_upload_url(staging_key)

        await self._repository.create_pending_file(
            file_id=file_id,
            filename=filename,
            storage_key=final_key,
        )

        return UploadInitiationResponse(
            file_id=file_id,
            upload_url=upload_url,
            upload_method="PUT",
            required_headers={"Content-Type": PDF_CONTENT_TYPE},
            expires_in_seconds=UPLOAD_URL_EXPIRY_SECONDS,
        )
