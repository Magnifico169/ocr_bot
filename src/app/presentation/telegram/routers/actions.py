from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from app.application.use_cases.list_session_documents import ListSessionDocumentsUseCase
from app.application.use_cases.process_documents import ProcessDocumentsCommand, ProcessDocumentsUseCase
from app.domain.entities import OperationType, User
from app.domain.errors import AppError
from app.presentation.telegram.di import Container
from app.presentation.telegram.keyboards import session_documents_keyboard, target_formats_keyboard

router = Router()


async def _selected(state: FSMContext) -> set[str]:
    data = await state.get_data()
    return set(data.get("selected_file_ids", []))


async def _save_selected(state: FSMContext, selected: set[str]) -> None:
    await state.update_data(selected_file_ids=sorted(selected))


@router.callback_query(F.data == "session:list")
async def list_session_documents(callback: CallbackQuery, container: Container, state: FSMContext) -> None:
    documents = await ListSessionDocumentsUseCase(container.session_repo).execute(callback.from_user.id)
    selected = await _selected(state)

    if not documents:
        await callback.message.edit_text("В текущей сессии нет документов. Отправьте файл боту.")
        await callback.answer()
        return

    await callback.message.edit_text("Выберите один или несколько документов:", reply_markup=session_documents_keyboard(documents, selected))
    await callback.answer()


@router.callback_query(F.data.startswith("select:"))
async def toggle_document(callback: CallbackQuery, container: Container, state: FSMContext) -> None:
    value = callback.data.split(":", 1)[1]
    selected = set() if value == "clear" else await _selected(state)

    if value != "clear":
        selected.remove(value) if value in selected else selected.add(value)

    await _save_selected(state, selected)
    documents = await ListSessionDocumentsUseCase(container.session_repo).execute(callback.from_user.id)
    await callback.message.edit_reply_markup(reply_markup=session_documents_keyboard(documents, selected))
    await callback.answer()


@router.callback_query(F.data.startswith("process:"))
async def process_selected(callback: CallbackQuery, container: Container, state: FSMContext, user: User) -> None:
    operation = OperationType(callback.data.split(":", 1)[1])
    selected = await _selected(state)

    if not selected:
        await callback.answer("Выберите хотя бы один документ", show_alert=True)
        return

    use_case = ProcessDocumentsUseCase(container.processing_client, container.document_repo, container.session_repo)

    try:
        await use_case.execute(ProcessDocumentsCommand(user_id=user.id, telegram_id=callback.from_user.id, file_ids=sorted(selected), operation=operation))
    except AppError as exc:
        await callback.message.edit_text(f"Ошибка: {exc}")
        await callback.answer()
        return

    await state.update_data(selected_file_ids=[])
    await callback.message.edit_text("Обработка завершена. Результаты доступны в истории.")
    await callback.answer()


@router.callback_query(F.data == "convert:formats")
async def show_convert_formats(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _selected(state):
        await callback.answer("Выберите хотя бы один документ", show_alert=True)
        return
    await callback.message.edit_text("Выберите целевой формат:", reply_markup=target_formats_keyboard())
    await callback.answer()


@router.callback_query(F.data.startswith("convert:to:"))
async def convert_selected(callback: CallbackQuery, container: Container, state: FSMContext, user: User) -> None:
    target_format = callback.data.split(":")[-1]
    selected = await _selected(state)

    if not selected:
        await callback.answer("Выберите хотя бы один документ", show_alert=True)
        return

    use_case = ProcessDocumentsUseCase(container.processing_client, container.document_repo, container.session_repo)

    try:
        await use_case.execute(ProcessDocumentsCommand(user_id=user.id, telegram_id=callback.from_user.id, file_ids=sorted(selected), operation=OperationType.CONVERT, target_format=target_format))
    except AppError as exc:
        await callback.message.edit_text(f"Ошибка: {exc}")
        await callback.answer()
        return

    await state.update_data(selected_file_ids=[])
    await callback.message.edit_text("Конвертация завершена. Результаты доступны в истории.")
    await callback.answer()
