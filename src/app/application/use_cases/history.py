from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from app.domain.entities import Document, DocumentVariant
from app.domain.errors import DocumentNotFoundError
from app.domain.ports import DocumentRepository, ObjectStorage


class ListHistoryUseCase:
    def __init__(self, document_repository: DocumentRepository, history_days: int) -> None:
        self.document_repository = document_repository
        self.history_days = history_days

    async def execute(self, user_id: UUID, page: int, page_size: int) -> list[Document]:
        return await self.document_repository.list_history(
            user_id,
            self.history_days,
            page_size,
            max(page, 0) * page_size,
        )


@dataclass(frozen=True)
class DownloadDocumentCommand:
    user_id: UUID
    file_id: str
    variant: DocumentVariant
    destination_dir: Path


class DownloadDocumentUseCase:
    def __init__(self, document_repository: DocumentRepository, object_storage: ObjectStorage) -> None:
        self.document_repository = document_repository
        self.object_storage = object_storage

    async def execute(self, command: DownloadDocumentCommand) -> Path:
        document = await self.document_repository.get_by_user_and_file_id(command.user_id, command.file_id)
        if document is None or document.deleted_at is not None:
            raise DocumentNotFoundError("Документ не найден")

        key = self._select_key(document, command.variant)
        command.destination_dir.mkdir(parents=True, exist_ok=True)
        safe_name = document.original_name.replace("/", "_").replace("\\", "_")

        if command.variant == DocumentVariant.ORIGINAL:
            filename = safe_name
        elif command.variant == DocumentVariant.TRANSCRIPT:
            filename = f"{Path(safe_name).stem}.md"
        else:
            masked_ext = Path(document.minio_masked_key).suffix.lstrip(".") if document.minio_masked_key else document.extension
            filename = f"{Path(safe_name).stem}_masked.{masked_ext}"

        return await self.object_storage.download_file(key, command.destination_dir / filename)

    @staticmethod
    def _select_key(document: Document, variant: DocumentVariant) -> str:
        if variant == DocumentVariant.ORIGINAL:
            return document.minio_original_key
        if variant == DocumentVariant.TRANSCRIPT and document.minio_transcript_key:
            return document.minio_transcript_key
        if variant == DocumentVariant.MASKED and document.minio_masked_key:
            return document.minio_masked_key
        raise DocumentNotFoundError("Запрошенная версия документа отсутствует")


class DeleteDocumentsUseCase:
    def __init__(self, document_repository: DocumentRepository, object_storage: ObjectStorage) -> None:
        self.document_repository = document_repository
        self.object_storage = object_storage

    async def execute(self, user_id: UUID, file_ids: list[str]) -> None:
        for file_id in file_ids:
            await self.object_storage.remove_prefix(f"{user_id}/{file_id}/")
        await self.document_repository.soft_delete(user_id, file_ids)
