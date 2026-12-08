import asyncio
from collections.abc import Callable
from uuid import UUID, uuid4

from app.repositories.file_repository import FileRepository
from app.repositories.processing_job_repository import (
    ProcessingJobRepository,
)
from app.schemas.file_schema import (
    UploadCompletionResponse,
    UploadInitiationRequest,
    UploadInitiationResponse,
)
from app.storage.r2_storage import (
    PDF_CONTENT_TYPE,
    R2ObjectNotFoundError,
    R2ObjectTooLargeError,
    UPLOAD_URL_EXPIRY_SECONDS,
    R2Storage,
)
from app.validators.pdf_validator import (
    MAX_UPLOAD_SIZE_BYTES,
    validate_pdf_content,
    validate_uploaded_object_metadata,
    validate_upload_metadata,
)
from app.workers.queue import (
    ProcessingQueueUnavailableError,
    dispatch_processing_job,
)


class FileRecordNotFoundError(Exception):
    pass


class UploadNotReadyError(Exception):
    pass


class InvalidUploadedFileError(Exception):
    pass


class UploadAlreadyRejectedError(Exception):
    pass


class FileService:
    def __init__(
        self,
        repository: FileRepository,
        storage: R2Storage,
        processing_jobs: ProcessingJobRepository,
        dispatch_job: Callable[[UUID], None] = dispatch_processing_job,
    ) -> None:
        self._repository = repository
        self._storage = storage
        self._processing_jobs = processing_jobs
        self._dispatch_job = dispatch_job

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

    async def complete_upload(
        self,
        file_id: UUID,
    ) -> UploadCompletionResponse:
        file_record = await self._repository.get_file_by_id(file_id)
        if file_record is None:
            raise FileRecordNotFoundError
        if file_record.upload_status == "validated":
            if file_record.file_size_bytes is None:
                raise RuntimeError(
                    "A validated file record must have a verified file size."
                )
            return await self._ensure_processing_queued(
                file_id=file_id,
                file_size_bytes=file_record.file_size_bytes,
            )
        if file_record.upload_status == "rejected":
            raise UploadAlreadyRejectedError

        staging_key = f"staging/{file_id}.pdf"
        try:
            await self._validate_pdf_object(staging_key)
        except R2ObjectNotFoundError as error:
            raise UploadNotReadyError from error
        except ValueError as error:
            if not await self._reject_invalid_upload(file_id):
                return await self._get_validated_response(file_id)
            raise InvalidUploadedFileError(str(error)) from error

        try:
            await self._storage.copy_object(
                staging_key,
                file_record.storage_key,
            )
            final_size = await self._validate_pdf_object(
                file_record.storage_key
            )
        except R2ObjectNotFoundError as error:
            raise UploadNotReadyError from error
        except ValueError as error:
            if not await self._reject_invalid_upload(file_id):
                return await self._get_validated_response(file_id)
            raise InvalidUploadedFileError(str(error)) from error

        validated_record = await self._repository.mark_file_validated(
            file_id=file_id,
            file_size_bytes=final_size,
        )
        if validated_record is not None:
            return await self._ensure_processing_queued(
                file_id=file_id,
                file_size_bytes=final_size,
            )

        current_record = await self._repository.get_file_by_id(file_id)
        if current_record is None:
            raise FileRecordNotFoundError
        if current_record.upload_status == "validated":
            if current_record.file_size_bytes is None:
                raise RuntimeError(
                    "A validated file record must have a verified file size."
                )
            return await self._ensure_processing_queued(
                file_id=file_id,
                file_size_bytes=current_record.file_size_bytes,
            )
        if current_record.upload_status == "rejected":
            raise UploadAlreadyRejectedError
        raise RuntimeError("The file upload status could not be updated.")

    async def _validate_pdf_object(self, key: str) -> int:
        metadata = await self._storage.get_object_metadata(key)
        validate_uploaded_object_metadata(
            content_length=metadata.content_length,
            content_type=metadata.content_type,
        )
        try:
            content = await self._storage.download_object(
                key,
                max_bytes=MAX_UPLOAD_SIZE_BYTES,
            )
        except R2ObjectTooLargeError as error:
            raise ValueError(
                "Uploaded file exceeds the 10 MiB size limit."
            ) from error
        validate_pdf_content(
            content=content,
            expected_content_length=metadata.content_length,
        )
        return len(content)

    async def _get_validated_response(
        self,
        file_id: UUID,
    ) -> UploadCompletionResponse:
        file_record = await self._repository.get_file_by_id(file_id)
        if file_record is None:
            raise FileRecordNotFoundError
        if file_record.upload_status == "validated":
            if file_record.file_size_bytes is None:
                raise RuntimeError(
                    "A validated file record must have a verified file size."
                )
            return await self._ensure_processing_queued(
                file_id=file_id,
                file_size_bytes=file_record.file_size_bytes,
            )
        if file_record.upload_status == "rejected":
            raise UploadAlreadyRejectedError
        raise RuntimeError("The file upload status could not be updated.")

    async def _reject_invalid_upload(self, file_id: UUID) -> bool:
        rejected = await self._repository.mark_file_rejected(file_id)
        if rejected:
            return True

        current_record = await self._repository.get_file_by_id(file_id)
        if current_record is None:
            raise FileRecordNotFoundError
        if current_record.upload_status == "validated":
            return False
        if current_record.upload_status == "rejected":
            return True
        raise RuntimeError("The invalid file upload could not be rejected.")

    async def _ensure_processing_queued(
        self,
        *,
        file_id: UUID,
        file_size_bytes: int,
    ) -> UploadCompletionResponse:
        job = await self._processing_jobs.get_or_create_for_file(file_id)
        if job.status == "queued" and (
            job.dispatched_at is None or job.error_message is not None
        ):
            try:
                await asyncio.to_thread(self._dispatch_job, job.id)
            except ProcessingQueueUnavailableError:
                raise
            await self._processing_jobs.mark_dispatched(job.id)

        return UploadCompletionResponse(
            file_id=file_id,
            upload_status="validated",
            file_size_bytes=file_size_bytes,
            processing_job_id=job.id,
            processing_status=job.status,
        )
