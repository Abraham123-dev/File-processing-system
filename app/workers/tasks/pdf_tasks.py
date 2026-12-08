from uuid import UUID

from celery import Task

from app.repositories.worker_processing_repository import (
    WorkerProcessingRepository,
)
from app.services.pdf_processing_service import (
    PdfProcessingService,
    ProcessingRetryRequested,
)
from app.workers.celery_app import celery_app


@celery_app.task(
    bind=True,
    name="app.workers.tasks.pdf_tasks.process_pdf_job",
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=2,
)
def process_pdf_job(self: Task, job_id: str) -> None:
    parsed_job_id = UUID(job_id)
    delivery_info = self.request.delivery_info or {}
    service = PdfProcessingService(WorkerProcessingRepository())

    try:
        service.process_job(
            parsed_job_id,
            redelivered=bool(delivery_info.get("redelivered")),
        )
    except ProcessingRetryRequested as retry:
        raise self.retry(
            exc=retry.error,
            countdown=retry.countdown_seconds,
            max_retries=retry.max_retries,
        )
