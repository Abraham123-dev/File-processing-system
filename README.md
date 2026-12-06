# PDF Processing Service

A backend service intended to let other applications upload PDF files, process
them asynchronously, check processing status, and retrieve extracted text.
The API is designed to be integrated into other applications; it does not
include a frontend.

## Project status

The current implementation covers upload initiation and completion:

- FastAPI application startup and shutdown manage an asynchronous PostgreSQL
  connection pool and an asynchronous Cloudflare R2 client.
- `POST /files/initiate` validates upload metadata, creates a pending file row,
  and returns a temporary presigned upload URL.
- `POST /files/{file_id}/complete` checks the uploaded object's actual size
  and content type, parses the PDF with PyMuPDF, copies it from staging to its
  final R2 key, and records the verified size and status in PostgreSQL.
- Repeating completion for an already validated file returns the validated
  result without copying the object again. Invalid files are marked rejected;
  the staging object is retained.
- The upload metadata validator requires a `.pdf` filename, the
  `application/pdf` content type, and a declared size from 1 byte to 10 MiB.
- The R2 bucket is intended to remain private. Uploads use a presigned URL
  rather than making the bucket public.

The API does **not** yet start PDF processing or provide processing status or
extracted-text endpoints. Celery and Redis are listed as dependencies, but the
worker and extraction workflow have not been implemented. PyMuPDF is used by
the completion endpoint to check that the uploaded file can be opened as a
PDF; page-text extraction is still planned.

## Technology stack

| Area | Technology |
| --- | --- |
| API | Python, FastAPI, Uvicorn |
| Request/response validation | Pydantic |
| Database | PostgreSQL, using Psycopg 3 async connection pooling and parameterized SQL |
| Object storage | Cloudflare R2 through its S3-compatible API and `aioboto3` |
| Background processing target | Celery with Redis as the broker (not wired up yet) |
| PDF extraction target | PyMuPDF (extraction code not implemented yet) |
| Tests | pytest |

The SQL schema includes `files`, `processing_jobs`, and `extracted_pages`.
The latter two tables are for the planned processing workflow; their
application-side queueing, worker, and result APIs are still to be built.

## Architecture

The application separates HTTP handling, business orchestration, persistence,
and storage:

```text
HTTP request
    -> FastAPI route
    -> controller
    -> service
       -> file repository -> PostgreSQL
       -> R2 storage adapter -> Cloudflare R2
```

The API uses async I/O for database and R2 operations. The planned PDF
extraction work is separate: after upload completion is verified, the API
should enqueue a Celery task and respond without waiting for extraction.
PostgreSQL will track the job status and extracted page text.

## Current API

### `POST /files/initiate`

Creates a pending upload and returns instructions for uploading the PDF
directly to R2.

Example request:

```json
{
  "filename": "report.pdf",
  "file_size_bytes": 2048,
  "content_type": "application/pdf"
}
```

The endpoint responds with `201 Created` and a JSON object containing:

- `file_id`
- `upload_url`
- `upload_method` (`PUT`)
- `required_headers`
- `expires_in_seconds`

The client must upload to the returned URL using the returned method and
headers. The URL expires after 15 minutes. Treat it as a temporary credential:
do not publish it or include it in logs.

The service creates a staging key (`staging/<file-id>.pdf`) for the upload and
stores the final key (`files/<file-id>.pdf`) in the `files` table.

### `POST /files/{file_id}/complete`

Call this after uploading the PDF to the presigned URL. The endpoint checks
that the staging object exists, is within the 10 MiB limit, has the expected
content type, and can be opened as a PDF by PyMuPDF. It then copies the object
to its final key, verifies the final object, and marks the database record as
validated with the actual byte size.

It returns `200 OK` with the file ID, validated status, and verified file size.
Calling it before the object is available returns `409 Conflict`. An invalid
file is marked rejected and returns `422 Unprocessable Entity`; a file ID with
no database record returns `404 Not Found`. Completion does not enqueue a
processing job yet.

FastAPI's interactive API documentation is available at `/docs` when the
application is running.

## Local setup

### Requirements

- Python
- A PostgreSQL database
- A private Cloudflare R2 bucket and credentials with access to that bucket

Docker is not part of the current local development workflow.

### Install dependencies

In PowerShell, from the repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

### Configure environment

Copy the example file and fill in the values locally:

```powershell
Copy-Item .env.example .env
```

Set these variables in `.env`:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection URL |
| `R2_ACCOUNT_ID` | Cloudflare account ID used to form the R2 endpoint |
| `R2_BUCKET_NAME` | Private R2 bucket name |
| `R2_ACCESS_KEY_ID` | R2 S3 API access key ID |
| `R2_SECRET_ACCESS_KEY` | R2 S3 API secret access key |

Keep `.env` and its values private. Do not commit credentials.

### Initialize the database

Apply [`sql/schema.sql`](sql/schema.sql) to the PostgreSQL database once. It
creates the tables used by the current upload code and the planned processing
workflow; it is not an idempotent migration script.

### Run the API

```powershell
python -m uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000/docs` to inspect the API.

## Tests

Run the test suite with:

```powershell
python -m pytest
```

## Remaining work

1. Implement reliable job creation and dispatch to Celery/Redis. Return
   `202 Accepted` when processing has actually been accepted for asynchronous
   execution.
2. Implement a worker that extracts text per page with PyMuPDF and records
   success, failure, retries, and extracted pages in PostgreSQL.
3. Add API endpoints for clients to check processing status and retrieve
   results.
4. Decide and implement the authentication and authorization expected for
   integrating applications; add operational configuration and deployment
   support when ready.
