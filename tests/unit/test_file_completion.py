import asyncio
from dataclasses import replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pymupdf
import pytest

from app.repositories.file_repository import FileRecord
from app.repositories.processing_job_repository import ProcessingJobRecord
from app.schemas.file_schema import UploadCompletionResponse
from app.services.file_service import (
    FileService,
    InvalidUploadedFileError,
    ProcessingQueueUnavailableError,
    UploadNotReadyError,
)
from app.validators.pdf_validator import MAX_UPLOAD_SIZE_BYTES
from app.storage.r2_storage import (
    ObjectMetadata,
    R2ObjectNotFoundError,
    R2ObjectTooLargeError,
)


class FakeRepository:
    def __init__(self, file_record: FileRecord | None = None) -> None:
        self.file_record = file_record

    async def get_file_by_id(self, file_id: UUID) -> FileRecord | None:
        if self.file_record is not None and self.file_record.id == file_id:
            return self.file_record
        return None

    async def mark_file_validated(
        self,
        *,
        file_id: UUID,
        file_size_bytes: int,
    ) -> FileRecord | None:
        if (
            self.file_record is None
            or self.file_record.id != file_id
            or self.file_record.upload_status != "awaiting_upload"
        ):
            return None
        self.file_record = replace(
            self.file_record,
            file_size_bytes=file_size_bytes,
            upload_status="validated",
        )
        return self.file_record

    async def mark_file_rejected(self, file_id: UUID) -> bool:
        if (
            self.file_record is None
            or self.file_record.id != file_id
            or self.file_record.upload_status != "awaiting_upload"
        ):
            return False
        self.file_record = replace(
            self.file_record,
            upload_status="rejected",
        )
        return True


class FailFirstValidationRepository(FakeRepository):
    def __init__(self, file_record: FileRecord) -> None:
        super().__init__(file_record)
        self.validation_attempts = 0

    async def mark_file_validated(
        self,
        *,
        file_id: UUID,
        file_size_bytes: int,
    ) -> FileRecord | None:
        self.validation_attempts += 1
        if self.validation_attempts == 1:
            raise RuntimeError("Simulated database update failure.")
        return await super().mark_file_validated(
            file_id=file_id,
            file_size_bytes=file_size_bytes,
        )


class FakeStorage:
    def __init__(
        self,
        objects: dict[str, bytes],
        reported_lengths: dict[str, int] | None = None,
    ) -> None:
        self.objects = objects
        self.reported_lengths = reported_lengths or {}
        self.copy_count = 0

    async def get_object_metadata(self, key: str) -> ObjectMetadata:
        content = self.objects.get(key)
        if content is None:
            raise R2ObjectNotFoundError(key)
        return ObjectMetadata(
            content_length=self.reported_lengths.get(key, len(content)),
            content_type="application/pdf",
        )

    async def download_object(self, key: str, *, max_bytes: int) -> bytes:
        content = self.objects.get(key)
        if content is None:
            raise R2ObjectNotFoundError(key)
        if len(content) > max_bytes:
            raise R2ObjectTooLargeError(key)
        return content

    async def copy_object(self, source_key: str, destination_key: str) -> None:
        content = self.objects.get(source_key)
        if content is None:
            raise R2ObjectNotFoundError(source_key)
        self.objects[destination_key] = content
        self.copy_count += 1


class FakeProcessingJobs:
    def __init__(self) -> None:
        self.job: ProcessingJobRecord | None = None
        self.dispatched = False

    async def get_or_create_for_file(
        self,
        file_id: UUID,
    ) -> ProcessingJobRecord:
        if self.job is None:
            self.job = ProcessingJobRecord(
                id=uuid4(),
                file_id=file_id,
                status="queued",
                attempts=0,
                max_attempts=3,
                dispatched_at=None,
                error_message=None,
            )
        return self.job

    async def mark_dispatched(self, job_id: UUID) -> None:
        assert self.job is not None
        assert self.job.id == job_id
        self.dispatched = True
        self.job = replace(self.job, dispatched_at=datetime.now(timezone.utc))


def create_pdf_bytes() -> bytes:
    document = pymupdf.open()
    document.new_page()
    content = document.tobytes()
    document.close()
    return content


def create_pending_record(file_id: UUID) -> FileRecord:
    now = datetime.now(timezone.utc)
    return FileRecord(
        id=file_id,
        filename="report.pdf",
        storage_key=f"files/{file_id}.pdf",
        content_type="application/pdf",
        file_size_bytes=None,
        upload_status="awaiting_upload",
        created_at=now,
        updated_at=now,
    )


def test_complete_upload_validates_copies_and_is_idempotent() -> None:
    file_id = uuid4()
    staging_key = f"staging/{file_id}.pdf"
    content = create_pdf_bytes()
    repository = FakeRepository(create_pending_record(file_id))
    storage = FakeStorage({staging_key: content})
    processing_jobs = FakeProcessingJobs()
    dispatched_jobs: list[UUID] = []
    service = FileService(
        repository,
        storage,
        processing_jobs,
        lambda job_id: dispatched_jobs.append(job_id),
    )

    first_response = asyncio.run(service.complete_upload(file_id))
    second_response = asyncio.run(service.complete_upload(file_id))

    expected_response = UploadCompletionResponse(
        file_id=file_id,
        upload_status="validated",
        file_size_bytes=len(content),
        processing_job_id=processing_jobs.job.id,
        processing_status="queued",
    )
    assert first_response == expected_response
    assert second_response == expected_response
    assert storage.copy_count == 1
    assert repository.file_record is not None
    assert repository.file_record.upload_status == "validated"
    assert processing_jobs.dispatched
    assert dispatched_jobs == [processing_jobs.job.id]


def test_complete_upload_rejects_non_pdf_and_keeps_staging_object() -> None:
    file_id = uuid4()
    staging_key = f"staging/{file_id}.pdf"
    repository = FakeRepository(create_pending_record(file_id))
    storage = FakeStorage({staging_key: b"not a PDF"})
    service = FileService(repository, storage, FakeProcessingJobs())

    with pytest.raises(InvalidUploadedFileError):
        asyncio.run(service.complete_upload(file_id))

    assert repository.file_record is not None
    assert repository.file_record.upload_status == "rejected"
    assert staging_key in storage.objects
    assert storage.copy_count == 0


def test_complete_upload_leaves_record_pending_if_staging_object_is_missing() -> None:
    file_id = uuid4()
    repository = FakeRepository(create_pending_record(file_id))
    service = FileService(repository, FakeStorage({}), FakeProcessingJobs())

    with pytest.raises(UploadNotReadyError):
        asyncio.run(service.complete_upload(file_id))

    assert repository.file_record is not None
    assert repository.file_record.upload_status == "awaiting_upload"


def test_complete_upload_bounds_download_if_staging_changes_after_head() -> None:
    file_id = uuid4()
    staging_key = f"staging/{file_id}.pdf"
    repository = FakeRepository(create_pending_record(file_id))
    storage = FakeStorage(
        {staging_key: b"x" * (MAX_UPLOAD_SIZE_BYTES + 1)},
        reported_lengths={staging_key: 1024},
    )
    service = FileService(repository, storage, FakeProcessingJobs())

    with pytest.raises(InvalidUploadedFileError):
        asyncio.run(service.complete_upload(file_id))

    assert repository.file_record is not None
    assert repository.file_record.upload_status == "rejected"
    assert storage.copy_count == 0


def test_complete_upload_can_retry_after_copy_when_database_update_fails() -> None:
    file_id = uuid4()
    staging_key = f"staging/{file_id}.pdf"
    final_key = f"files/{file_id}.pdf"
    content = create_pdf_bytes()
    repository = FailFirstValidationRepository(create_pending_record(file_id))
    storage = FakeStorage({staging_key: content})
    processing_jobs = FakeProcessingJobs()

    def dispatch_noop(job_id: UUID) -> None:
        assert isinstance(job_id, UUID)

    service = FileService(
        repository,
        storage,
        processing_jobs,
        dispatch_noop,
    )

    with pytest.raises(RuntimeError, match="Simulated database update failure"):
        asyncio.run(service.complete_upload(file_id))

    assert final_key in storage.objects
    assert staging_key in storage.objects
    assert repository.file_record is not None
    assert repository.file_record.upload_status == "awaiting_upload"

    response = asyncio.run(service.complete_upload(file_id))

    assert response.file_id == file_id
    assert response.upload_status == "validated"
    assert response.file_size_bytes == len(content)
    assert repository.file_record is not None
    assert repository.file_record.upload_status == "validated"
    assert repository.validation_attempts == 2
    assert storage.copy_count == 2


def test_complete_upload_can_retry_when_celery_dispatch_fails() -> None:
    file_id = uuid4()
    staging_key = f"staging/{file_id}.pdf"
    content = create_pdf_bytes()
    repository = FakeRepository(create_pending_record(file_id))
    storage = FakeStorage({staging_key: content})
    processing_jobs = FakeProcessingJobs()
    dispatched_jobs: list[UUID] = []
    dispatch_attempts = 0

    def dispatch(job_id: UUID) -> None:
        nonlocal dispatch_attempts
        dispatch_attempts += 1
        if dispatch_attempts == 1:
            raise ProcessingQueueUnavailableError("Redis is unavailable.")
        dispatched_jobs.append(job_id)

    service = FileService(
        repository,
        storage,
        processing_jobs,
        dispatch,
    )

    with pytest.raises(ProcessingQueueUnavailableError):
        asyncio.run(service.complete_upload(file_id))

    assert repository.file_record is not None
    assert repository.file_record.upload_status == "validated"
    assert processing_jobs.job is not None
    assert not processing_jobs.dispatched

    response = asyncio.run(service.complete_upload(file_id))

    assert response.processing_job_id == processing_jobs.job.id
    assert response.processing_status == "queued"
    assert processing_jobs.dispatched
    assert dispatched_jobs == [processing_jobs.job.id]
