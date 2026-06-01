from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message

from app.presentation.telegram.keyboards import main_menu, upload_more_menu
from app.presentation.telegram.safe_edit import safe_edit_text

router = Router()


@router.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer(
        "👋 Привет! Я помогу распознать, замаскировать и конвертировать документы.\n\n"
        "Отправьте один или несколько файлов, а затем выберите действие в меню.",
        reply_markup=main_menu(),
    )


@router.callback_query(F.data == "menu")
async def menu(callback: CallbackQuery) -> None:
    await safe_edit_text(
        callback.message,
        "🏠 Главное меню\n\nВыберите действие или отправьте новый документ.",
        reply_markup=main_menu(),
    )
    await callback.answer()


@router.callback_query(F.data == "upload:more")
async def upload_more(callback: CallbackQuery) -> None:
    await safe_edit_text(
        callback.message,
        "➕ Отправьте ещё один или несколько документов сообщением в этот чат.",
        reply_markup=upload_more_menu(),
    )
    await callback.answer()


@router.callback_query(F.data == "help")
async def help_message(callback: CallbackQuery) -> None:
    await safe_edit_text(
        callback.message,
        "ℹ️ Как пользоваться ботом:\n\n"
        "1. Отправьте файлы или изображения.\n"
        "2. Откройте список документов.\n"
        "3. Отметьте нужные файлы галочками.\n"
        "4. Выберите OCR, маскирование или конвертацию.\n\n"
        "История хранит обработанные документы за последний месяц.",
        reply_markup=main_menu(),
    )
    await callback.answer()
