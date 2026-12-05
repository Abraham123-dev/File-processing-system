-- my database schema 

BEGIN;

CREATE TABLE files (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    filename TEXT NOT NULL CHECK (btrim(filename) <> ''),
    storage_key TEXT NOT NULL UNIQUE CHECK (btrim(storage_key) <> ''),
    content_type TEXT NOT NULL DEFAULT 'application/pdf'
        CHECK (content_type = 'application/pdf'),
    file_size_bytes BIGINT,
    upload_status TEXT NOT NULL DEFAULT 'awaiting_upload'
        CHECK (upload_status IN ('awaiting_upload', 'validated', 'rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT file_size_positive
        CHECK (file_size_bytes IS NULL OR file_size_bytes > 0),
    CONSTRAINT validated_files_within_size_limit
        CHECK (
            upload_status <> 'validated'
            OR (
                file_size_bytes IS NOT NULL
                AND file_size_bytes BETWEEN 1 AND 10485760
            )
        )
);


CREATE TABLE processing_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    file_id UUID NOT NULL UNIQUE REFERENCES files (id),
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'succeeded', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    error_message TEXT,
    dispatched_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,

    CONSTRAINT processing_jobs_attempts_valid
        CHECK (
            max_attempts > 0
            AND attempts >= 0
            AND attempts <= max_attempts
        ),
    CONSTRAINT processing_jobs_completion_matches_status
        CHECK (
            (status IN ('succeeded', 'failed'))
            = (completed_at IS NOT NULL)
        )
);

CREATE TABLE extracted_pages (
    file_id UUID NOT NULL REFERENCES files (id),
    page_number INTEGER NOT NULL CHECK (page_number > 0),
    extracted_text TEXT NOT NULL,

    PRIMARY KEY (file_id, page_number)
);

COMMIT;