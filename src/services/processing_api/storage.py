import asyncio
from pathlib import Path

from minio import Minio


class MinioStorage:
    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str, secure: bool) -> None:
        self.client = Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=secure)
        self.bucket = bucket

    async def ensure_bucket(self) -> None:
        def ensure() -> None:
            if not self.client.bucket_exists(self.bucket):
                self.client.make_bucket(self.bucket)
        await asyncio.to_thread(ensure)

    async def download(self, key: str, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(self.client.fget_object, self.bucket, key, str(path))
        return path

    async def upload(self, path: Path, key: str, content_type: str = "application/octet-stream") -> str:
        await self.ensure_bucket()
        await asyncio.to_thread(
            self.client.fput_object,
            self.bucket,
            key,
            str(path),
            content_type=content_type,
        )
        return key
