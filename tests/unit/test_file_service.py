import asyncio
from datetime import datetime, timezone
from uuid import UUID

from app.repositories.file_repository import FileRecord
from app.repositories.processing_job_repository import ProcessingJobRecord
from app.schemas.file_schema import UploadInitiationRequest
from app.services.file_service import FileService


class FakeRepository:
    def __init__(self) -> None:
        self.created_file: dict[str, object] | None = None

    async def create_pending_file(
        self,
        *,
        file_id: UUID,
        filename: str,
        storage_key: str,
    ) -> FileRecord:
        self.created_file = {
            "file_id": file_id,
            "filename": filename,
            "storage_key": storage_key,
        }
        now = datetime.now(timezone.utc)
        return FileRecord(
            id=file_id,
            filename=filename,
            storage_key=storage_key,
            content_type="application/pdf",
            file_size_bytes=None,
            upload_status="awaiting_upload",
            created_at=now,
            updated_at=now,
        )


class FakeStorage:
    def __init__(self) -> None:
        self.staging_key: str | None = None

    async def generate_upload_url(self, staging_key: str) -> str:
        self.staging_key = staging_key
        return "https://storage.example/presigned"


class FakeProcessingJobs:
    async def get_or_create_for_file(
        self,
        _file_id: UUID,
    ) -> ProcessingJobRecord:
        assert isinstance(_file_id, UUID)
        raise AssertionError("Upload initiation does not create processing jobs.")

    async def mark_dispatched(self, _job_id: UUID) -> None:
        assert isinstance(_job_id, UUID)
        raise AssertionError("Upload initiation does not dispatch jobs.")


def fail_if_dispatched(job_id: UUID) -> None:
    assert isinstance(job_id, UUID)
    raise AssertionError("Upload initiation does not dispatch jobs.")


def test_initiate_upload_creates_record_and_returns_upload_details() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    service = FileService(
        repository,
        storage,
        FakeProcessingJobs(),
        fail_if_dispatched,
    )
    request = UploadInitiationRequest(
        filename="report.pdf",
        file_size_bytes=512,
        content_type="application/pdf",
    )

    response = asyncio.run(service.initiate_upload(request))

    assert repository.created_file is not None
    assert response.file_id == repository.created_file["file_id"]
    assert storage.staging_key == f"staging/{response.file_id}.pdf"
    assert repository.created_file["storage_key"] == (
        f"files/{response.file_id}.pdf"
    )
    assert response.upload_url == "https://storage.example/presigned"
    assert response.upload_method == "PUT"
    assert response.required_headers == {
        "Content-Type": "application/pdf"
    }
