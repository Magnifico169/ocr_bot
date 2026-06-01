from dataclasses import dataclass
from uuid import UUID

from app.application.validation import validate_target_format
from app.domain.entities import DocumentVariant, OperationType, ProcessingResult
from app.domain.errors import DocumentNotFoundError
from app.domain.ports import DocumentRepository, ProcessingClient, SessionRepository


@dataclass(frozen=True)
class ProcessDocumentsCommand:
    user_id: UUID
    telegram_id: int
    file_ids: list[str]
    operation: OperationType
    target_format: str | None = None
    source_variant: DocumentVariant | None = None


class ProcessDocumentsUseCase:
    def __init__(self, processing_client: ProcessingClient, document_repository: DocumentRepository, session_repository: SessionRepository) -> None:
        self.processing_client = processing_client
        self.document_repository = document_repository
        self.session_repository = session_repository

    async def execute(self, command: ProcessDocumentsCommand) -> list[ProcessingResult]:
        if not command.file_ids:
            raise DocumentNotFoundError("Не выбраны документы")

        target_format = (
            validate_target_format(command.target_format)
            if command.operation == OperationType.CONVERT and command.target_format
            else command.target_format
        )

        for file_id in command.file_ids:
            document = await self.document_repository.get_by_user_and_file_id(command.user_id, file_id)
            if document is None or document.deleted_at is not None:
                raise DocumentNotFoundError(f"Документ {file_id} не найден")

        results = await self.processing_client.process(
            user_id=command.user_id,
            file_ids=command.file_ids,
            operation=command.operation,
            target_format=target_format,
            source_variant=command.source_variant,
        )

        for result in results:
            await self.document_repository.mark_processed(
                user_id=command.user_id,
                file_id=result.file_id,
                transcript_key=result.transcript_key,
                masked_key=result.masked_key,
            )

        await self.session_repository.touch_documents(command.telegram_id, command.file_ids)
        return results
