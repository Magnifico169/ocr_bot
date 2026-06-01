from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import magic

from app.application.validation import validate_input_extension
from app.domain.entities import Document, SessionDocument, User
from app.domain.ports import DocumentRepository, ObjectStorage, SessionRepository


@dataclass(frozen=True)
class UploadDocumentCommand:
    user: User
    telegram_id: int
    local_path: Path
    original_name: str


class UploadDocumentUseCase:
    def __init__(self, object_storage: ObjectStorage, document_repository: DocumentRepository, session_repository: SessionRepository) -> None:
        self.object_storage = object_storage
        self.document_repository = document_repository
        self.session_repository = session_repository

    async def execute(self, command: UploadDocumentCommand) -> Document:
        extension = validate_input_extension(command.original_name)
        file_id = uuid4().hex
        object_key = f"{command.user.id}/{file_id}/original.{extension}"
        content_type = magic.from_file(str(command.local_path), mime=True) or "application/octet-stream"

        await self.object_storage.upload_file(command.local_path, object_key, content_type)
        document = await self.document_repository.create_uploaded(
            user_id=command.user.id,
            file_id=file_id,
            original_name=command.original_name,
            extension=extension,
            minio_original_key=object_key,
        )
        await self.session_repository.add_document(
            telegram_id=command.telegram_id,
            document=SessionDocument(
                file_id=file_id,
                original_name=command.original_name,
                extension=extension,
                minio_key=object_key,
                last_used_at=datetime.now(timezone.utc),
            ),
        )
        return document
