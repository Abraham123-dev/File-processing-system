#this contains the pydantic schema for file upload init requests and responses

from typing import Literal
from uuid import UUID

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.validators.pdf_validator import validate_upload_metadata


class UploadInitiationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str
    file_size_bytes: int = Field(strict=True)
    content_type: str

    @model_validator(mode="after")
    def validate_pdf_metadata(self) -> Self:
        self.filename = validate_upload_metadata(
            filename=self.filename,
            file_size_bytes=self.file_size_bytes,
            content_type=self.content_type,
        )
        return self


class UploadInitiationResponse(BaseModel):
    file_id: UUID
    upload_url: str
    upload_method: Literal["PUT"]
    required_headers: dict[str, str]
    expires_in_seconds: int


class UploadCompletionResponse(BaseModel):
    file_id: UUID
    upload_status: Literal["validated"]
    file_size_bytes: int
    processing_job_id: UUID
    processing_status: Literal[
        "queued",
        "processing",
        "succeeded",
        "failed",
    ]
