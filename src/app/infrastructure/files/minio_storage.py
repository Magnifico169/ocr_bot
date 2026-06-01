import asyncio
from pathlib import Path
from minio import Minio
from minio.error import S3Error

from app.domain.errors import StorageError
from app.domain.ports import ObjectStorage


class MinioObjectStorage(ObjectStorage):
    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str, secure: bool) -> None:
        self.client = Minio(endpoint=endpoint, access_key=access_key, secret_key=secret_key, secure=secure)
        self.bucket = bucket

    async def _ensure_bucket(self) -> None:
        def ensure() -> None:
            if not self.client.bucket_exists(self.bucket):
                self.client.make_bucket(self.bucket)
        await asyncio.to_thread(ensure)

    async def upload_file(self, local_path: Path, object_key: str, content_type: str) -> None:
        await self._ensure_bucket()
        try:
            await asyncio.to_thread(
                self.client.fput_object,
                self.bucket,
                object_key,
                str(local_path),
                content_type=content_type,
            )
        except S3Error as exc:
            raise StorageError(str(exc)) from exc

    async def download_file(self, object_key: str, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            await asyncio.to_thread(self.client.fget_object, self.bucket, object_key, str(destination))
            return destination
        except S3Error as exc:
            raise StorageError(str(exc)) from exc

    async def remove_prefix(self, prefix: str) -> None:
        await self._ensure_bucket()

        def remove() -> None:
            for obj in self.client.list_objects(self.bucket, prefix=prefix, recursive=True):
                self.client.remove_object(self.bucket, obj.object_name)

        try:
            await asyncio.to_thread(remove)
        except S3Error as exc:
            raise StorageError(str(exc)) from exc
