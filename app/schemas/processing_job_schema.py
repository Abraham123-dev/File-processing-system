from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class ProcessingJobResponse(BaseModel):
    id: UUID
    file_id: UUID
    status: Literal[
        "queued",
        "processing",
        "succeeded",
        "failed",
    ]
    attempts: int
    max_attempts: int
    dispatched_at: datetime | None
