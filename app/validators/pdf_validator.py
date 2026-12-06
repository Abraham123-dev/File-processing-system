import pymupdf


MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024
PDF_CONTENT_TYPE = "application/pdf"


def validate_upload_metadata(
    *,
    filename: str,
    file_size_bytes: int,
    content_type: str,
) -> str:
    normalized_filename = filename.strip()
    if not normalized_filename:
        raise ValueError("Filename must not be empty.")
    if not normalized_filename.lower().endswith(".pdf"):
        raise ValueError("Filename must end with .pdf.")
    if isinstance(file_size_bytes, bool) or file_size_bytes <= 0:
        raise ValueError("File size must be greater than zero.")
    if file_size_bytes > MAX_UPLOAD_SIZE_BYTES:
        raise ValueError("File size exceeds the 10 MiB upload limit.")
    if content_type != PDF_CONTENT_TYPE:
        raise ValueError("Content type must be application/pdf.")

    return normalized_filename


def validate_uploaded_object_metadata(
    *,
    content_length: int,
    content_type: str | None,
) -> None:
    if content_length <= 0:
        raise ValueError("Uploaded file must not be empty.")
    if content_length > MAX_UPLOAD_SIZE_BYTES:
        raise ValueError("Uploaded file exceeds the 10 MiB size limit.")
    if content_type != PDF_CONTENT_TYPE:
        raise ValueError("Uploaded object content type must be application/pdf.")


def validate_pdf_content(
    *,
    content: bytes,
    expected_content_length: int,
) -> None:
    if len(content) != expected_content_length:
        raise ValueError("Uploaded file size changed while being verified.")

    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass:
                raise ValueError("Password-protected PDFs are not supported.")
    except pymupdf.FileDataError as error:
        raise ValueError("Uploaded object is not a readable PDF.") from error
