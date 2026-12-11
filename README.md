# PDF Processing Service

A backend service intended to let other applications upload PDF files, process
them asynchronously, check processing status, and retrieve extracted text.
The API is designed to be integrated into other applications; it does not
include a frontend.

## Project status

The current implementation covers the upload lifecycle and asynchronous
processing: preparing an upload, validating and finalizing it, creating a
processing job, dispatching that job to Celery through Redis, and extracting
page text in a worker.

- FastAPI application startup and shutdown manage an asynchronous PostgreSQL
  connection pool and an asynchronous Cloudflare R2 client.
- `POST /files/initiate` validates the request metadata, creates a pending
  PostgreSQL file row, and returns a temporary presigned upload URL.
- `POST /files/{file_id}/complete` checks the uploaded object's actual size
  and content type, opens the PDF with PyMuPDF, copies it from a staging key
  to its final R2 key, records its verified size and status in PostgreSQL,
  creates or reuses one processing job, and publishes the job ID to Celery.
- `GET /processing-jobs/{job_id}` returns the job's status and attempt counts
  from PostgreSQL.
- `GET /processing-jobs/{job_id}/pages` returns extracted page text from
  PostgreSQL after the job succeeds, with pagination.
- A synchronous Celery worker downloads the finalized object, extracts text
  per page with PyMuPDF, and stores page results and job status in PostgreSQL.
- Temporary worker failures are retried up to the job's configured attempt
  limit. Repeated completion requests reuse the existing job; invalid uploads
  are marked rejected and the staging object is retained.
- The upload metadata validator requires a `.pdf` filename, the
  `application/pdf` content type, and a declared size from 1 byte to 10 MiB.
- The R2 bucket is intended to remain private. Uploads use a presigned URL
  rather than making the bucket public.

The API provides processing-status and extracted-text retrieval endpoints.
Extracted pages are persisted in PostgreSQL.

## Technology stack

| Area | Technology |
| --- | --- |
| API | Python, FastAPI, Uvicorn |
| Request/response validation | Pydantic |
| Database | PostgreSQL, using Psycopg 3 async connection pooling and parameterized SQL |
| Object storage | Cloudflare R2 through its S3-compatible API and `aioboto3` |
| Background processing | Celery with Redis as the broker |
| PDF validation and text extraction | PyMuPDF |
| Tests | pytest |

The SQL schema includes `files`, `processing_jobs`, and `extracted_pages`.
The application creates processing jobs, clients can retrieve job status, and
the worker writes extracted pages that clients can retrieve after processing
succeeds.

## Architecture and upload lifecycle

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

The route handles HTTP input and response codes. The controller passes work to
the service. The service coordinates validation, persistence, and storage;
the repository owns SQL operations, while the R2 adapter owns object-storage
operations.

The upload itself follows this sequence:

1. **Request upload instructions.** The client sends a filename, claimed
   content type, and claimed size to `POST /files/initiate`. Pydantic checks
   the request shape, and the service validates the metadata.
2. **Prepare the upload.** The service creates a UUID and two R2 object keys:
   `staging/<file-id>.pdf` for the client's upload and `files/<file-id>.pdf`
   for the finalized object. It asks R2 for a presigned `PUT` URL scoped to
   the staging key and `application/pdf`, then saves the final key and
   `awaiting_upload` status in PostgreSQL.
3. **Upload directly to R2.** The API returns the UUID, URL, required header,
   method, and expiry. The client sends the PDF bytes directly to R2 using
   that URL. The PDF does not pass through the FastAPI server during this PUT.
4. **Ask the API to complete the upload.** After the PUT succeeds, the client
   calls `POST /files/{file_id}/complete`. The service looks up the file row,
   checks staging-object metadata from R2, downloads at most 10 MiB plus one
   byte, and checks that the bytes can be opened as a PDF. The bounded read
   protects the API even if the object changes between the metadata check and
   download. It enforces the actual object size limit of 1 byte to 10 MiB; it
   does not compare the actual size with the size claimed at initiation.
5. **Finalize and create a job.** If the staged object is valid, the service
   copies it to the final R2 key and verifies the final object too. The
   repository records the actual byte size and changes the file status to
   `validated`. The processing-job repository creates or reuses the unique
   job for that file.
6. **Dispatch and respond.** The API publishes the processing-job ID to
   Celery using Redis as the broker. Once publication succeeds, the completion
   endpoint returns `202 Accepted`. If Redis is unavailable, the endpoint
   returns `503`; the client can retry completion, which reuses the same
   database job and tries dispatch again.
7. **Process in the worker.** The Celery worker looks up the final R2 key,
   downloads the PDF, extracts text page by page, and writes the text and
   `succeeded` status to PostgreSQL. Temporary storage/database failures are
   retried up to the job's `max_attempts`; permanent errors end in `failed`.

The staging key is derived from the UUID and is not stored separately. The
final key is persisted in the `files` table. PostgreSQL stores metadata and
status, not the PDF bytes.

The API uses async I/O for database and R2 network operations. PDF validation
still happens synchronously in the completion request and is bounded by the
10 MiB limit; text extraction happens in the worker. Neither path has been
load-tested.

The Celery task and processing service are synchronous. PDF parsing with
PyMuPDF is called synchronously, and declaring the task as `async def` would
require an async-compatible worker setup; it would not make the regular Celery
task run asynchronously by itself. The worker reuses the async R2 adapter by
running its download coroutine with `asyncio.run()`. This keeps asynchronous
storage I/O at the adapter boundary without changing the task execution model.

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

Example response:

```json
{
  "file_id": "00000000-0000-0000-0000-000000000000",
  "upload_url": "<temporary-presigned-url>",
  "upload_method": "PUT",
  "required_headers": {
    "Content-Type": "application/pdf"
  },
  "expires_in_seconds": 900
}
```

The client must upload the PDF bytes to `upload_url` using `upload_method` and
all `required_headers`. The URL expires after 15 minutes. It is a temporary
credential: keep it private and do not write it to logs.

The service creates a staging key (`staging/<file-id>.pdf`) for the upload and
stores the final key (`files/<file-id>.pdf`) in the `files` table.

### `POST /files/{file_id}/complete`

Call this after uploading the PDF to the presigned URL. The endpoint checks
that the staging object exists, is within the 10 MiB limit, has the expected
content type, and can be opened as a PDF by PyMuPDF. It then copies the object
to its final key, verifies the final object, and marks the database record as
validated with the actual byte size. It creates or reuses the processing job
for this file, then publishes the job ID to Celery through Redis.

After the broker accepts the job, it returns `202 Accepted` with the file ID,
verified file size, processing-job ID, and current processing status. Calling
it before the object is available returns `409 Conflict`. An invalid file is
marked rejected and returns `422 Unprocessable Entity`; a file ID with no
database record returns `404 Not Found`. If Redis is unavailable, the endpoint
returns `503 Service Unavailable`; the client should retry the same completion
request. The existing job row is reused, preventing multiple jobs for a file.

Example success response:

```json
{
  "file_id": "00000000-0000-0000-0000-000000000000",
  "upload_status": "validated",
  "file_size_bytes": 2048,
  "processing_job_id": "11111111-1111-1111-1111-111111111111",
  "processing_status": "queued"
}
```

### `GET /processing-jobs/{job_id}`

Returns the processing job identified by the job ID returned from upload
completion. The response includes the job ID, associated file ID, current
status, attempt counts, and dispatch time. It does not expose the worker's raw
internal error message.

Example response:

```json
{
  "id": "11111111-1111-1111-1111-111111111111",
  "file_id": "00000000-0000-0000-0000-000000000000",
  "status": "processing",
  "attempts": 1,
  "max_attempts": 3,
  "dispatched_at": "2026-12-09T12:00:00Z"
}
```

If no job exists for the supplied ID, the endpoint returns `404 Not Found`.

### `GET /processing-jobs/{job_id}/pages`

Returns the extracted text for a succeeded processing job. Pages are ordered
by page number and paginated with `limit` (default 50, maximum 100) and
`offset` (default 0).

Example request:

```http
GET /processing-jobs/11111111-1111-1111-1111-111111111111/pages?limit=50&offset=0
```

Example response:

```json
{
  "job_id": "11111111-1111-1111-1111-111111111111",
  "status": "succeeded",
  "limit": 50,
  "offset": 0,
  "pages": [
    {
      "page_number": 1,
      "extracted_text": "Text extracted from the first page."
    }
  ]
}
```

An unknown job returns `404 Not Found`. If processing is queued or in progress,
the endpoint returns `409 Conflict` with the current status. A failed job also
returns `409 Conflict`; its raw internal error is not included in the response.

### Client integration sequence

An integrating application should:

1. Call `POST /files/initiate` with the PDF metadata.
2. Upload the PDF bytes to the returned presigned URL with the returned
   method and headers.
3. Only after the storage upload succeeds, call
   `POST /files/{file_id}/complete`.
4. Treat `202 Accepted` as “processing was accepted,” not “PDF processing
   finished.” Save the returned processing-job ID and poll
   `GET /processing-jobs/{job_id}` to check its status.
5. After the job status is `succeeded`, retrieve page text from
   `GET /processing-jobs/{job_id}/pages`; use `limit` and `offset` to page
   through documents with many pages.

If the upload URL expires before the client uploads, the client must request
new upload instructions; the current API does not include an endpoint to
refresh an existing URL. If completion returns `409` because the object is not
available yet, the client can retry completion after confirming its R2 PUT
finished. If completion returns `503`, retry it when Redis is available;
invalid uploads are rejected rather than automatically retried.

## Current guarantees and limits

- **Metadata checks are not byte verification.** The initiation request's
  size and content type are client claims. Completion checks the R2 object's
  actual size and content type and parses the bytes as a PDF.
- **The size limit is checked at completion.** A client can still upload an
  oversized object to R2 before completion rejects it; the current API does
  not enforce a storage-side upload-size condition.
- **Job creation is unique per file.** The database's unique `file_id` on
  `processing_jobs` means completion retries reuse the existing job.
- **Broker dispatch is not transactional with PostgreSQL.** The database job
  is saved before publishing to Redis. If the broker is unavailable, the API
  returns `503` and relies on the client retrying completion. This first
  version does not have a background outbox/relay that recovers jobs if the
  client never retries.
- **Workers may receive a task more than once.** The worker writes pages with
  a unique `(file_id, page_number)` key and only transitions an active job to
  `succeeded`, so repeated deliveries do not create duplicate page rows.
- **Authentication is not implemented.** Do not expose this API publicly as
  a production service until access control, abuse protection, and related
  operational controls have been designed.
- **Tests use fakes for external services.** They exercise service behavior
  but do not prove credentials, live R2 permissions, PostgreSQL deployment
  configuration, bucket CORS, or end-to-end network behavior.

FastAPI's interactive API documentation is available at `/docs` when the
application is running.

## Local setup

### Requirements

- Python
- A PostgreSQL database
- A Redis server reachable by the API and Celery worker
- A private Cloudflare R2 bucket and credentials with access to that bucket

Docker is optional; Redis can be local or managed. The API can start without
Redis configured, but upload completion cannot return `202` until Celery can
publish the processing job.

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
| `REDIS_URL` | Redis broker URL, for example `redis://localhost:6379/0` |
| `R2_ACCOUNT_ID` | Cloudflare account ID used to form the R2 endpoint |
| `R2_BUCKET_NAME` | Private R2 bucket name |
| `R2_ACCESS_KEY_ID` | R2 S3 API access key ID |
| `R2_SECRET_ACCESS_KEY` | R2 S3 API secret access key |

Keep `.env` and its values private. Do not commit credentials.

### Initialize the database

Apply [`sql/schema.sql`](sql/schema.sql) to the PostgreSQL database once. It
creates the tables used by upload and processing; it is not an idempotent
migration script.

### Run the API

```powershell
python -m uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000/docs` to inspect the API.

Run a Celery worker in a second PowerShell window:

```powershell
celery -A app.workers.celery_app:celery_app worker --loglevel=INFO --pool=solo
```

`--pool=solo` is suitable for local development on Windows. The worker and
API must use the same `DATABASE_URL`, `REDIS_URL`, and R2 credentials.

## Tests

Run the test suite with:

```powershell
python -m pytest
```

## Remaining work

1. Add authentication/authorization and operational protections before
   exposing the upload API to untrusted clients.
2. Add a background dispatch relay/outbox if processing jobs must recover
   automatically when Redis is unavailable and clients do not retry.
3. Add operational configuration, deployment support, live R2/PostgreSQL/
   Redis integration tests, and load testing when ready.

nitiate an upload, upload directly to R2, complete and validate it, queue a job through Celery/Redis, extract pages in the worker, check job status, and retrieve extracted text by job ID.  done