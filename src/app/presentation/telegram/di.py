from dataclasses import dataclass

from app.domain.ports import DocumentRepository, ObjectStorage, ProcessingClient, SessionRepository, UserRepository
from app.infrastructure.config import Settings


@dataclass(frozen=True)
class Container:
    settings: Settings
    user_repo: UserRepository
    document_repo: DocumentRepository
    session_repo: SessionRepository
    object_storage: ObjectStorage
    processing_client: ProcessingClient
