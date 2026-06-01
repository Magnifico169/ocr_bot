import json
from datetime import datetime, timezone
from redis.asyncio import Redis

from app.domain.entities import SessionDocument
from app.domain.ports import SessionRepository


class RedisSessionRepository(SessionRepository):
    def __init__(self, redis: Redis, ttl_seconds: int) -> None:
        self.redis = redis
        self.ttl_seconds = ttl_seconds

    def _key(self, telegram_id: int) -> str:
        return f"telegram-session:{telegram_id}:documents"

    async def add_document(self, telegram_id: int, document: SessionDocument) -> None:
        key = self._key(telegram_id)
        payload = {
            "file_id": document.file_id,
            "original_name": document.original_name,
            "extension": document.extension,
            "minio_key": document.minio_key,
            "last_used_at": document.last_used_at.isoformat(),
        }
        await self.redis.zadd(key, {json.dumps(payload, ensure_ascii=False): document.last_used_at.timestamp()})
        await self.redis.expire(key, self.ttl_seconds)

    async def list_documents(self, telegram_id: int) -> list[SessionDocument]:
        key = self._key(telegram_id)
        raw_items = await self.redis.zrevrange(key, 0, -1)
        await self.redis.expire(key, self.ttl_seconds)

        documents: list[SessionDocument] = []
        seen: set[str] = set()
        for item in raw_items:
            payload = json.loads(item)
            if payload["file_id"] in seen:
                continue
            seen.add(payload["file_id"])
            documents.append(SessionDocument(
                file_id=payload["file_id"],
                original_name=payload["original_name"],
                extension=payload["extension"],
                minio_key=payload["minio_key"],
                last_used_at=datetime.fromisoformat(payload["last_used_at"]),
            ))
        return documents

    async def touch_documents(self, telegram_id: int, file_ids: list[str]) -> None:
        documents = await self.list_documents(telegram_id)
        await self.redis.delete(self._key(telegram_id))
        now = datetime.now(timezone.utc)
        for document in documents:
            await self.add_document(telegram_id, SessionDocument(
                file_id=document.file_id,
                original_name=document.original_name,
                extension=document.extension,
                minio_key=document.minio_key,
                last_used_at=now if document.file_id in file_ids else document.last_used_at,
            ))

    async def clear(self, telegram_id: int) -> None:
        await self.redis.delete(self._key(telegram_id))
