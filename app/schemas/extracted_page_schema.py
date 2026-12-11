from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class ExtractedPageResponse(BaseModel):
    page_number: int
    extracted_text: str


class ExtractedPagesResponse(BaseModel):
    job_id: UUID
    status: Literal["succeeded"]
    limit: int
    offset: int
    pages: list[ExtractedPageResponse]
