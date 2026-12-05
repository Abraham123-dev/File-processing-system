import os
from dataclasses import dataclass
from pathlib import Path

import boto3
from botocore.config import Config
from dotenv import load_dotenv


UPLOAD_URL_EXPIRY_SECONDS = 15 * 60
PDF_CONTENT_TYPE = "application/pdf"


@dataclass(frozen=True)
class ObjectMetadata:
    content_length: int
    content_type: str | None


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
        self._client = boto3.client(
            "s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=settings["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=settings["R2_SECRET_ACCESS_KEY"],
            region_name="auto",
            config=Config(signature_version="s3v4"),
        )

    def generate_upload_url(self, staging_key: str) -> str:
        return self._client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self._bucket_name,
                "Key": staging_key,
                "ContentType": PDF_CONTENT_TYPE,
            },
            ExpiresIn=UPLOAD_URL_EXPIRY_SECONDS,
        )

    def get_object_metadata(self, key: str) -> ObjectMetadata:
        response = self._client.head_object(
            Bucket=self._bucket_name,
            Key=key,
        )
        return ObjectMetadata(
            content_length=response["ContentLength"],
            content_type=response.get("ContentType"),
        )

    def copy_object(self, source_key: str, destination_key: str) -> None:
        self._client.copy_object(
            Bucket=self._bucket_name,
            Key=destination_key,
            CopySource={
                "Bucket": self._bucket_name,
                "Key": source_key,
            },
            MetadataDirective="COPY",
        )

    def download_object(self, key: str) -> bytes:
        response = self._client.get_object(
            Bucket=self._bucket_name,
            Key=key,
        )
        body = response["Body"]
        try:
            return body.read()
        finally:
            body.close()
