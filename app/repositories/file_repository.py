# a layer that handles the database operations for the files table

from dataclasses import dataclass #a decorator that helps with the special methods like init() and rerp()
from datetime import datetime
from typing import Literal
from uuid import UUID

from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool


UploadStatus = Literal["awaiting_upload", "validated", "rejected"]


@dataclass(frozen=True)
class FileRecord:       #maps returned columns to the dataclass fields
    id: UUID
    filename: str
    storage_key: str
    content_type: str
    file_size_bytes: int | None
    upload_status: UploadStatus
    created_at: datetime
    updated_at: datetime


class FileRepository:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def create_pending_file(
        self,
        *,
        file_id: UUID,
        filename: str,
        storage_key: str,
    ) -> FileRecord:
        query = """
            INSERT INTO files (id, filename, storage_key)
            VALUES (%s, %s, %s)
            RETURNING
                id,
                filename,
                storage_key,
                content_type,
                file_size_bytes,
                upload_status,
                created_at,
                updated_at
        """

        async with self._pool.connection() as connection:
            async with connection.cursor(
                row_factory=class_row(FileRecord)
            ) as cursor:
                await cursor.execute(
                    query,
                    (file_id, filename, storage_key),
                )
                file_record = await cursor.fetchone()

        if file_record is None:
            raise RuntimeError("Creating the file record returned no row.")

        return file_record

    async def get_file_by_id(self, file_id: UUID) -> FileRecord | None:
        query = """
            SELECT
                id,
                filename,
                storage_key,
                content_type,
                file_size_bytes,
                upload_status,
                created_at,
                updated_at
            FROM files
            WHERE id = %s
        """

        async with self._pool.connection() as connection:
            async with connection.cursor(
                row_factory=class_row(FileRecord)
            ) as cursor:
                await cursor.execute(query, (file_id,))
                return await cursor.fetchone()

    async def mark_file_validated(
        self,
        *,
        file_id: UUID,
        file_size_bytes: int,
    ) -> FileRecord | None:
        query = """
            UPDATE files
            SET
                file_size_bytes = %s,
                upload_status = 'validated',
                updated_at = now()
            WHERE id = %s AND upload_status = 'awaiting_upload'
            RETURNING
                id,
                filename,
                storage_key,
                content_type,
                file_size_bytes,
                upload_status,
                created_at,
                updated_at
        """

        async with self._pool.connection() as connection:
            async with connection.cursor(
                row_factory=class_row(FileRecord)
            ) as cursor:
                await cursor.execute(query, (file_size_bytes, file_id))
                return await cursor.fetchone()

    async def mark_file_rejected(self, file_id: UUID) -> bool:
        query = """
            UPDATE files
            SET upload_status = 'rejected', updated_at = now()
            WHERE id = %s AND upload_status = 'awaiting_upload'
            RETURNING id
        """

        async with self._pool.connection() as connection:
            async with connection.cursor() as cursor:
                await cursor.execute(query, (file_id,))
                return await cursor.fetchone() is not None