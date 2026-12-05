import pytest

from app.validators.pdf_validator import (
    MAX_UPLOAD_SIZE_BYTES,
    validate_upload_metadata,
)


def test_validate_upload_metadata_accepts_pdf_at_size_limit() -> None:
    filename = validate_upload_metadata(
        filename=" report.pdf ",
        file_size_bytes=MAX_UPLOAD_SIZE_BYTES,
        content_type="application/pdf",
    )

    assert filename == "report.pdf"


@pytest.mark.parametrize(
    ("filename", "file_size_bytes", "content_type"),
    [
        (" ", 100, "application/pdf"),
        ("report.txt", 100, "application/pdf"),
        ("report.pdf", 0, "application/pdf"),
        ("report.pdf", MAX_UPLOAD_SIZE_BYTES + 1, "application/pdf"),
        ("report.pdf", 100, "text/plain"),
    ],
)
def test_validate_upload_metadata_rejects_invalid_values(
    filename: str,
    file_size_bytes: int,
    content_type: str,
) -> None:
    with pytest.raises(ValueError):
        validate_upload_metadata(
            filename=filename,
            file_size_bytes=file_size_bytes,
            content_type=content_type,
        )
