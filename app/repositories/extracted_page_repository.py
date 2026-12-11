from dataclasses import dataclass
from uuid import UUID

from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool


@dataclass(frozen=True)
class ExtractedPageRecord:
    page_number: int
    extracted_text: str


class ExtractedPageRepository:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def get_for_file(
        self,
        file_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[ExtractedPageRecord]:
        query = """
            SELECT page_number, extracted_text
            FROM extracted_pages
            WHERE file_id = %s
            ORDER BY page_number
            LIMIT %s
            OFFSET %s
        """

        async with self._pool.connection() as connection:
            async with connection.cursor(
                row_factory=class_row(ExtractedPageRecord)
            ) as cursor:
                await cursor.execute(query, (file_id, limit, offset))
                pages = await cursor.fetchall()

        return pages