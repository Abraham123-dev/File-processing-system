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
