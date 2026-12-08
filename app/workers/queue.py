from uuid import UUID

from kombu.exceptions import OperationalError

from app.workers.celery_app import celery_app


class ProcessingQueueUnavailableError(Exception):
    pass


def dispatch_processing_job(job_id: UUID) -> None:
    if not celery_app.conf.broker_url:
        raise ProcessingQueueUnavailableError(
            "REDIS_URL must be configured before processing can be queued."
        )

    from app.workers.tasks.pdf_tasks import process_pdf_job

    try:
        process_pdf_job.apply_async(
            args=[str(job_id)],
            task_id=str(job_id),
        )
    except (OperationalError, OSError) as error:
        raise ProcessingQueueUnavailableError(
            "The processing queue is unavailable."
        ) from error
