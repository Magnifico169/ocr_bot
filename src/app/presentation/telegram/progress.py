import asyncio
from contextlib import suppress

from aiogram.types import InlineKeyboardMarkup, Message

from app.presentation.telegram.safe_edit import safe_edit_text


class ProgressAnimator:
    def __init__(
        self,
        message: Message,
        base_text: str = "⏳ Обработка документов",
        interval_seconds: float = 0.7,
    ) -> None:
        self.message = message
        self.base_text = base_text
        self.interval_seconds = interval_seconds
        self._task: asyncio.Task | None = None
        self._running = False

    async def __aenter__(self) -> "ProgressAnimator":
        self._running = True
        self._task = asyncio.create_task(self._run())
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task

    async def finish(self, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        await safe_edit_text(self.message, text, reply_markup=reply_markup)

    async def _run(self) -> None:
        dots = ["", ".", "..", "..."]
        index = 0
        while self._running:
            await safe_edit_text(self.message, f"{self.base_text}{dots[index % len(dots)]}")
            index += 1
            await asyncio.sleep(self.interval_seconds)
