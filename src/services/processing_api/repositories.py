from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.infrastructure.db.models import DocumentModel


class DocumentStore:
    def __init__(self, dsn: str) -> None:
        engine = create_async_engine(dsn.replace("postgresql://", "postgresql+asyncpg://", 1), pool_pre_ping=True)
        self.session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def get(self, user_id: UUID, file_id: str) -> DocumentModel | None:
        async with self.session_factory() as session:
            result = await session.execute(
                select(DocumentModel).where(
                    DocumentModel.user_id == user_id,
                    DocumentModel.file_id == file_id,
                    DocumentModel.deleted_at.is_(None),
                )
            )
            return result.scalar_one_or_none()

    async def mark_result(
        self,
        user_id: UUID,
        file_id: str,
        transcript_key: str | None = None,
        masked_key: str | None = None,
    ) -> None:
        values = {}
        if transcript_key:
            values["minio_transcript_key"] = transcript_key
        if masked_key:
            values["minio_masked_key"] = masked_key
        if values:
            async with self.session_factory() as session:
                await session.execute(
                    update(DocumentModel)
                    .where(DocumentModel.user_id == user_id, DocumentModel.file_id == file_id)
                    .values(**values)
                )
                await session.commit()
