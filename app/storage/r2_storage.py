# this file handles cloudfare R2 operations like generating presigned upload URLS

import os
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path

import aioboto3
from aiobotocore.client import AioBaseClient
from aiobotocore.config import AioConfig
from botocore.exceptions import ClientError
from dotenv import load_dotenv


UPLOAD_URL_EXPIRY_SECONDS = 15 * 60
PDF_CONTENT_TYPE = "application/pdf"


@dataclass(frozen=True)
class ObjectMetadata:
    content_length: int
    content_type: str | None


class R2ObjectNotFoundError(Exception):
    pass


class R2ObjectTooLargeError(Exception):
    pass


class R2Storage:
    def __init__(self) -> None:
        project_root = Path(__file__).resolve().parents[2]
        load_dotenv(project_root / ".env")

        required_settings = (
            "R2_ACCOUNT_ID",
            "R2_BUCKET_NAME",
            "R2_ACCESS_KEY_ID",
            "R2_SECRET_ACCESS_KEY",
        )
        settings = {
            name: os.environ.get(name, "").strip()
            for name in required_settings
        }
        missing_settings = [
            name for name, value in settings.items() if not value
        ]
        if missing_settings:
            raise RuntimeError(
                "Missing required R2 environment variables: "
                + ", ".join(missing_settings)
            )

        account_id = settings["R2_ACCOUNT_ID"]
        self._bucket_name = settings["R2_BUCKET_NAME"]
        self._endpoint_url = (
            f"https://{account_id}.r2.cloudflarestorage.com"
        )
        self._session = aioboto3.Session(
            aws_access_key_id=settings["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=settings["R2_SECRET_ACCESS_KEY"],
            region_name="auto",
        )
        self._client: AioBaseClient | None = None
        self._exit_stack = AsyncExitStack()

    async def open(self) -> None:
        if self._client is not None:
            raise RuntimeError("The R2 client is already open.")

        self._client = await self._exit_stack.enter_async_context(
            self._session.client(
                "s3",
                endpoint_url=self._endpoint_url,
                config=AioConfig(signature_version="s3v4"),
            )
        )

    async def close(self) -> None:
        try:
            await self._exit_stack.aclose()
        finally:
            self._client = None

    def _get_client(self) -> AioBaseClient:
        if self._client is None:
            raise RuntimeError("The R2 client must be opened before use.")
        return self._client

    @staticmethod
    def _raise_if_object_not_found(error: ClientError, key: str) -> None:
        error_code = str(error.response.get("Error", {}).get("Code", ""))
        status_code = error.response.get(
            "ResponseMetadata", {}
        ).get("HTTPStatusCode")
        if error_code in {"404", "NoSuchKey", "NotFound"} or status_code == 404:
            raise R2ObjectNotFoundError(
                f"The R2 object {key!r} does not exist."
            ) from error

    async def generate_upload_url(self, staging_key: str) -> str:
        return await self._get_client().generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self._bucket_name,
                "Key": staging_key,
                "ContentType": PDF_CONTENT_TYPE,
            },
            ExpiresIn=UPLOAD_URL_EXPIRY_SECONDS,
        )

    async def get_object_metadata(self, key: str) -> ObjectMetadata:
        try:
            response = await self._get_client().head_object(
                Bucket=self._bucket_name,
                Key=key,
            )
        except ClientError as error:
            self._raise_if_object_not_found(error, key)
            raise
        return ObjectMetadata(
            content_length=response["ContentLength"],
            content_type=response.get("ContentType"),
        )

    async def copy_object(self, source_key: str, destination_key: str) -> None:
        await self._get_client().copy_object(
            Bucket=self._bucket_name,
            Key=destination_key,
            CopySource={
                "Bucket": self._bucket_name,
                "Key": source_key,
            },
            MetadataDirective="COPY",
        )

    async def download_object(self, key: str, *, max_bytes: int) -> bytes:
        try:
            response = await self._get_client().get_object(
                Bucket=self._bucket_name,
                Key=key,
            )
        except ClientError as error:
            self._raise_if_object_not_found(error, key)
            raise
        body = response["Body"]
        content = bytearray()
        async with body:
            while len(content) <= max_bytes:
                chunk = await body.read(
                    min(64 * 1024, max_bytes + 1 - len(content))
                )
                if not chunk:
                    break
                content.extend(chunk)

        if len(content) > max_bytes:
            raise R2ObjectTooLargeError(
                f"The R2 object {key!r} exceeds the allowed download size."
            )
        return bytes(content)
