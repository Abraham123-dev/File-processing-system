from uuid import UUID

import pymupdf
import pytest
from botocore.exceptions import ClientError

from app.services.pdf_processing_service import PdfProcessingService
from app.workers.celery_app import celery_app
from app.workers.queue import (
    ProcessingQueueUnavailableError,
    dispatch_processing_job,
)


def test_extract_pages_returns_text_in_page_order() -> None:
    document = pymupdf.open()
    first_page = document.new_page()
    first_page.insert_text((72, 72), "First page")
    second_page = document.new_page()
    second_page.insert_text((72, 72), "Second page")
    content = document.tobytes()
    document.close()

    assert PdfProcessingService._extract_pages(content) == [
        (1, "First page\n"),
        (2, "Second page\n"),
    ]


def test_retryable_storage_server_errors_and_not_invalid_pdf_errors() -> None:
    storage_error = ClientError(
        {
            "Error": {"Code": "InternalError"},
            "ResponseMetadata": {"HTTPStatusCode": 503},
        },
        "GetObject",
    )

    assert PdfProcessingService._is_retryable(storage_error)
    assert not PdfProcessingService._is_retryable(ValueError("invalid PDF"))


def test_dispatch_fails_clearly_when_redis_is_not_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(celery_app.conf, "broker_url", None)

    with pytest.raises(
        ProcessingQueueUnavailableError,
        match="REDIS_URL must be configured",
    ):
        dispatch_processing_job(UUID("11111111-1111-1111-1111-111111111111"))
