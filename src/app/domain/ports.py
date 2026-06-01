from abc import ABC, abstractmethod
from pathlib import Path
from uuid import UUID

from app.domain.entities import Document, DocumentVariant, OperationType, ProcessingResult, SessionDocument, User


class UserRepository(ABC):
    @abstractmethod
    async def get_or_create_by_telegram_id(self, telegram_id: int) -> User:
        raise NotImplementedError


class SessionRepository(ABC):
    @abstractmethod
    async def add_document(self, telegram_id: int, document: SessionDocument) -> None:
        raise NotImplementedError

    @abstractmethod
    async def list_documents(self, telegram_id: int) -> list[SessionDocument]:
        raise NotImplementedError

    @abstractmethod
    async def touch_documents(self, telegram_id: int, file_ids: list[str]) -> None:
        raise NotImplementedError

    @abstractmethod
    async def clear(self, telegram_id: int) -> None:
        raise NotImplementedError


class DocumentRepository(ABC):
    @abstractmethod
    async def create_uploaded(self, user_id: UUID, file_id: str, original_name: str, extension: str, minio_original_key: str) -> Document:
        raise NotImplementedError

    @abstractmethod
    async def get_by_user_and_file_id(self, user_id: UUID, file_id: str) -> Document | None:
        raise NotImplementedError

    @abstractmethod
    async def list_history(self, user_id: UUID, days: int, limit: int, offset: int) -> list[Document]:
        raise NotImplementedError

    @abstractmethod
    async def mark_processed(self, user_id: UUID, file_id: str, transcript_key: str | None = None, masked_key: str | None = None) -> None:
        raise NotImplementedError

    @abstractmethod
    async def soft_delete(self, user_id: UUID, file_ids: list[str]) -> None:
        raise NotImplementedError


class ObjectStorage(ABC):
    @abstractmethod
    async def upload_file(self, local_path: Path, object_key: str, content_type: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def download_file(self, object_key: str, destination: Path) -> Path:
        raise NotImplementedError

    @abstractmethod
    async def remove_prefix(self, prefix: str) -> None:
        raise NotImplementedError


class ProcessingClient(ABC):
    @abstractmethod
    async def process(
        self,
        user_id: UUID,
        file_ids: list[str],
        operation: OperationType,
        target_format: str | None = None,
        source_variant: DocumentVariant | None = None,
    ) -> list[ProcessingResult]:
        raise NotImplementedError
