from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.application.validation import SUPPORTED_TARGET_EXTENSIONS
from app.domain.entities import Document, DocumentVariant, OperationType, SessionDocument


def main_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📄 Документы в сессии", callback_data="session:list")
    builder.button(text="🕘 История", callback_data="history:0")
    builder.adjust(1)
    return builder.as_markup()


def session_documents_keyboard(documents: list[SessionDocument], selected: set[str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for document in documents:
        mark = "✅" if document.file_id in selected else "☐"
        builder.button(text=f"{mark} {document.original_name}", callback_data=f"select:{document.file_id}")

    if documents:
        builder.button(text="🎭 Маскирование", callback_data=f"process:{OperationType.MASK.value}")
        builder.button(text="🧾 OCR-расшифровка", callback_data=f"process:{OperationType.OCR.value}")
        builder.button(text="🔁 Конвертация", callback_data="convert:formats")
        builder.button(text="🧹 Очистить выбор", callback_data="select:clear")
    builder.button(text="⬅️ Назад", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


def target_formats_keyboard(prefix: str = "convert:to") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for fmt in sorted(SUPPORTED_TARGET_EXTENSIONS):
        builder.button(text=fmt, callback_data=f"{prefix}:{fmt}")
    builder.button(text="⬅️ Назад", callback_data="session:list")
    builder.adjust(3, 1)
    return builder.as_markup()


def history_keyboard(documents: list[Document], page: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for document in documents:
        builder.button(text=document.original_name, callback_data=f"history-doc:{document.file_id}:{page}")
    if page > 0:
        builder.button(text="⬅️", callback_data=f"history:{page - 1}")
    if len(documents) >= 10:
        builder.button(text="➡️", callback_data=f"history:{page + 1}")
    builder.button(text="⬅️ Назад", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


def document_detail_keyboard(file_id: str, page: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="⬇️ Скачать исходный", callback_data=f"download:{file_id}:{DocumentVariant.ORIGINAL.value}")
    builder.button(text="🧾 Расшифровка md", callback_data=f"download:{file_id}:{DocumentVariant.TRANSCRIPT.value}")
    builder.button(text="🎭 Маскированный", callback_data=f"download:{file_id}:{DocumentVariant.MASKED.value}")
    builder.button(text="🔁 Конвертировать исходный", callback_data=f"history-convert:{file_id}:original")
    builder.button(text="🔁 Конвертировать маскированный", callback_data=f"history-convert:{file_id}:masked")
    builder.button(text="🗑 Удалить", callback_data=f"delete:{file_id}")
    builder.button(text="⬅️ К истории", callback_data=f"history:{page}")
    builder.adjust(1)
    return builder.as_markup()


def history_convert_formats_keyboard(file_id: str, source: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for fmt in sorted(SUPPORTED_TARGET_EXTENSIONS):
        builder.button(text=fmt, callback_data=f"history-convert-to:{file_id}:{source}:{fmt}")
    builder.button(text="⬅️ Назад", callback_data=f"history-doc:{file_id}:0")
    builder.adjust(3, 1)
    return builder.as_markup()
