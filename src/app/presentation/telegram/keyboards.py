from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.application.validation import SUPPORTED_TARGET_EXTENSIONS
from app.domain.entities import Document, DocumentVariant, OperationType, SessionDocument


def main_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📄 Документы в сессии", callback_data="session:list")
    builder.button(text="🕘 История", callback_data="history:0")
    builder.button(text="ℹ️ Помощь", callback_data="help")
    builder.adjust(1)
    return builder.as_markup()


def after_upload_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📄 Открыть список документов", callback_data="session:list")
    builder.button(text="➕ Загрузить ещё", callback_data="upload:more")
    builder.button(text="🕘 История", callback_data="history:0")
    builder.adjust(1)
    return builder.as_markup()


def upload_more_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📄 Документы в сессии", callback_data="session:list")
    builder.button(text="🕘 История", callback_data="history:0")
    builder.button(text="⬅️ Главное меню", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


def session_documents_keyboard(documents: list[SessionDocument], selected: set[str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    for document in documents:
        mark = "✅" if document.file_id in selected else "☐"
        builder.button(
            text=f"{mark} {document.original_name}",
            callback_data=f"select:{document.file_id}",
        )

    if documents:
        builder.button(text="🎭 Маскировать", callback_data=f"process:{OperationType.MASK.value}")
        builder.button(text="🧾 Расшифровать OCR", callback_data=f"process:{OperationType.OCR.value}")
        builder.button(text="🔁 Конвертировать", callback_data="convert:formats")
        builder.button(text="🧹 Очистить выбор", callback_data="select:clear")

    builder.button(text="➕ Загрузить ещё", callback_data="upload:more")
    builder.button(text="⬅️ Главное меню", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


def processing_result_keyboard(file_ids: list[str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    if len(file_ids) == 1:
        file_id = file_ids[0]
        builder.button(text="⬇️ Скачать исходный", callback_data=f"download:{file_id}:{DocumentVariant.ORIGINAL.value}")
        builder.button(text="🧾 Расшифровка", callback_data=f"download:{file_id}:{DocumentVariant.TRANSCRIPT.value}")
        builder.button(text="🎭 Маскированный", callback_data=f"download:{file_id}:{DocumentVariant.MASKED.value}")

    builder.button(text="📄 Назад к списку документов", callback_data="session:list")
    builder.button(text="➕ Загрузить ещё", callback_data="upload:more")
    builder.button(text="⬅️ Главное меню", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


def processing_error_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📄 Вернуться к выбранным документам", callback_data="session:list")
    builder.button(text="➕ Загрузить ещё", callback_data="upload:more")
    builder.button(text="⬅️ Главное меню", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


def target_formats_keyboard(prefix: str = "convert:to") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for fmt in sorted(SUPPORTED_TARGET_EXTENSIONS):
        builder.button(text=fmt, callback_data=f"{prefix}:{fmt}")
    builder.button(text="📄 Назад к документам", callback_data="session:list")
    builder.adjust(3, 1)
    return builder.as_markup()


def history_keyboard(documents: list[Document], page: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    for document in documents:
        builder.button(text=document.original_name, callback_data=f"history-doc:{document.file_id}:{page}")

    nav_buttons: list[tuple[str, str]] = []
    if page > 0:
        nav_buttons.append(("⬅️ Предыдущая", f"history:{page - 1}"))
    if len(documents) >= 10:
        nav_buttons.append(("➡️ Следующая", f"history:{page + 1}"))

    for text, callback_data in nav_buttons:
        builder.button(text=text, callback_data=callback_data)

    builder.button(text="⬅️ Главное меню", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


def document_detail_keyboard(document: Document, page: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    builder.button(
        text="⬇️ Скачать исходный",
        callback_data=f"download:{document.file_id}:{DocumentVariant.ORIGINAL.value}",
    )

    if document.minio_transcript_key:
        builder.button(
            text="🧾 Расшифровка",
            callback_data=f"download:{document.file_id}:{DocumentVariant.TRANSCRIPT.value}",
        )

    if document.minio_masked_key:
        builder.button(
            text="🎭 Маскированный",
            callback_data=f"download:{document.file_id}:{DocumentVariant.MASKED.value}",
        )
        builder.button(
            text="🔁 Конвертировать маскированный",
            callback_data=f"history-convert:{document.file_id}:masked",
        )

    builder.button(
        text="🔁 Конвертировать исходный",
        callback_data=f"history-convert:{document.file_id}:original",
    )
    builder.button(text="🗑 Удалить", callback_data=f"delete:{document.file_id}")
    builder.button(text="⬅️ К истории", callback_data=f"history:{page}")
    builder.button(text="⬅️ Главное меню", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


def history_convert_formats_keyboard(file_id: str, source: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for fmt in sorted(SUPPORTED_TARGET_EXTENSIONS):
        builder.button(text=fmt, callback_data=f"history-convert-to:{file_id}:{source}:{fmt}")
    builder.button(text="⬅️ Назад к документу", callback_data=f"history-doc:{file_id}:0")
    builder.adjust(3, 1)
    return builder.as_markup()
