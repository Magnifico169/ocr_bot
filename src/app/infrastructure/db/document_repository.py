from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.entities import Document
from app.domain.ports import DocumentRepository
from app.infrastructure.db.mappers import map_document
from app.infrastructure.db.models import DocumentModel


class SqlAlchemyDocumentRepository(DocumentRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def create_uploaded(
        self,
        user_id: UUID,
        file_id: str,
        original_name: str,
        extension: str,
        minio_original_key: str,
    ) -> Document:
        async with self.session_factory() as session:
            model = DocumentModel(
                user_id=user_id,
                file_id=file_id,
                original_name=original_name,
                extension=extension,
                minio_original_key=minio_original_key,
            )
            session.add(model)
            await session.commit()
            await session.refresh(model)
            return map_document(model)

    async def get_by_user_and_file_id(self, user_id: UUID, file_id: str) -> Document | None:
        async with self.session_factory() as session:
            result = await session.execute(
                select(DocumentModel).where(
                    DocumentModel.user_id == user_id,
                    DocumentModel.file_id == file_id,
                )
            )
            model = result.scalar_one_or_none()
            return map_document(model) if model else None

    async def list_history(self, user_id: UUID, days: int, limit: int, offset: int) -> list[Document]:
        threshold = datetime.now(timezone.utc) - timedelta(days=days)

        async with self.session_factory() as session:
            result = await session.execute(
                select(DocumentModel)
                .where(
                    DocumentModel.user_id == user_id,
                    DocumentModel.deleted_at.is_(None),
                    DocumentModel.created_at >= threshold,
                )
                .order_by(DocumentModel.processed_at.desc().nullslast(), DocumentModel.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return [map_document(model) for model in result.scalars().all()]

    async def mark_processed(
        self,
        user_id: UUID,
        file_id: str,
        transcript_key: str | None = None,
        masked_key: str | None = None,
    ) -> None:
        values = {"processed_at": datetime.now(timezone.utc)}
        if transcript_key is not None:
            values["minio_transcript_key"] = transcript_key
        if masked_key is not None:
            values["minio_masked_key"] = masked_key

        async with self.session_factory() as session:
            await session.execute(
                update(DocumentModel)
                .where(DocumentModel.user_id == user_id, DocumentModel.file_id == file_id)
                .values(**values)
            )
            await session.commit()

    async def soft_delete(self, user_id: UUID, file_ids: list[str]) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(DocumentModel)
                .where(DocumentModel.user_id == user_id, DocumentModel.file_id.in_(file_ids))
                .values(deleted_at=datetime.now(timezone.utc))
            )
            await session.commit()


PgDocumentRepository = SqlAlchemyDocumentRepository
