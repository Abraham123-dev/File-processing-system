# a layer that handles the database operations for the files table

from dataclasses import dataclass #a decorator that helps with the special methods like init() and rerp()
from datetime import datetime
from typing import Literal
from uuid import UUID

from psycopg.rows import class_row
from psycopg_pool import ConnectionPool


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
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def create_pending_file(
        self,
        *,
        filename: str,
        storage_key: str,
    ) -> FileRecord:
        query = """
            INSERT INTO files (filename, storage_key)
            VALUES (%s, %s)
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

        with self._pool.connection() as connection:
            with connection.cursor(row_factory=class_row(FileRecord)) as cursor:
                cursor.execute(query, (filename, storage_key))
                file_record = cursor.fetchone()

        if file_record is None:
            raise RuntimeError("Creating the file record returned no row.")

        return file_record

    def get_file_by_id(self, file_id: UUID) -> FileRecord | None:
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

        with self._pool.connection() as connection:
            with connection.cursor(row_factory=class_row(FileRecord)) as cursor:
                cursor.execute(query, (file_id,))
                return cursor.fetchone()