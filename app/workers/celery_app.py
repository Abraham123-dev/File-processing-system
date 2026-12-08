# my celery configuration

import os
from pathlib import Path

from celery import Celery
from celery.signals import worker_init
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

celery_app = Celery(
    "pdf_processing",
    broker=os.environ.get("REDIS_URL"),
    include=["app.workers.tasks.pdf_tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
)


@worker_init.connect
def require_redis_broker(**signal_args: object) -> None:
    if not celery_app.conf.broker_url:
        worker_name = getattr(signal_args.get("sender"), "hostname", "unknown")
        raise RuntimeError(
            "REDIS_URL must be configured before starting a Celery worker "
            f"(worker: {worker_name})."
        )
