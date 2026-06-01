from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message

from app.presentation.telegram.keyboards import main_menu
from app.presentation.telegram.safe_edit import safe_edit_text

router = Router()


@router.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer("Привет! Отправьте один или несколько документов, затем выберите действие.", reply_markup=main_menu())


@router.callback_query(F.data == "menu")
async def menu(callback: CallbackQuery) -> None:
    await safe_edit_text(callback.message, "Главное меню. Загрузите документы или откройте историю.", reply_markup=main_menu())
    await callback.answer()
