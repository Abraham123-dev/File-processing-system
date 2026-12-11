from uuid import UUID

from app.schemas.extracted_page_schema import (
    ExtractedPageResponse,
    ExtractedPagesResponse,
)
from app.services.extracted_page_service import ExtractedPageService


class ExtractedPageController:
    def __init__(self, service: ExtractedPageService) -> None:
        self._service = service

    async def get_pages(
        self,
        job_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> ExtractedPagesResponse:
        pages = await self._service.get_pages(
            job_id,
            limit=limit,
            offset=offset,
        )
        return ExtractedPagesResponse(
            job_id=job_id,
            status="succeeded",
            limit=limit,
            offset=offset,
            pages=[
                ExtractedPageResponse(
                    page_number=page.page_number,
                    extracted_text=page.extracted_text,
                )
                for page in pages
            ],
        )
