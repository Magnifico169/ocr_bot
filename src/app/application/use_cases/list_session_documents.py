from app.domain.entities import SessionDocument
from app.domain.ports import SessionRepository


class ListSessionDocumentsUseCase:
    def __init__(self, session_repository: SessionRepository) -> None:
        self.session_repository = session_repository

    async def execute(self, telegram_id: int) -> list[SessionDocument]:
        return await self.session_repository.list_documents(telegram_id)
