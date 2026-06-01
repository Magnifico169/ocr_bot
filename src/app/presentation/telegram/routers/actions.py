from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from app.application.use_cases.list_session_documents import ListSessionDocumentsUseCase
from app.application.use_cases.process_documents import ProcessDocumentsCommand, ProcessDocumentsUseCase
from app.domain.entities import OperationType, User
from app.domain.errors import AppError
from app.presentation.telegram.di import Container
from app.presentation.telegram.keyboards import (
    processing_error_keyboard,
    processing_result_keyboard,
    session_documents_keyboard,
    target_formats_keyboard,
)
from app.presentation.telegram.progress import ProgressAnimator
from app.presentation.telegram.safe_edit import safe_edit_reply_markup, safe_edit_text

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
        await safe_edit_text(
            callback.message,
            "📄 В текущей сессии пока нет документов.\n\nОтправьте файл или изображение в этот чат.",
            reply_markup=session_documents_keyboard([], selected),
        )
        await callback.answer()
        return

    await safe_edit_text(
        callback.message,
        "📄 Документы в текущей сессии\n\n"
        "Отметьте один или несколько файлов галочками, затем выберите действие.",
        reply_markup=session_documents_keyboard(documents, selected),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("select:"))
async def toggle_document(callback: CallbackQuery, container: Container, state: FSMContext) -> None:
    value = callback.data.split(":", 1)[1]
    selected = set() if value == "clear" else await _selected(state)

    if value != "clear":
        if value in selected:
            selected.remove(value)
        else:
            selected.add(value)

    await _save_selected(state, selected)

    documents = await ListSessionDocumentsUseCase(container.session_repo).execute(callback.from_user.id)
    await safe_edit_reply_markup(
        callback.message,
        reply_markup=session_documents_keyboard(documents, selected),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("process:"))
async def process_selected(
    callback: CallbackQuery,
    container: Container,
    state: FSMContext,
    user: User,
) -> None:
    operation = OperationType(callback.data.split(":", 1)[1])
    selected = await _selected(state)

    if not selected:
        await callback.answer("Выберите хотя бы один документ", show_alert=True)
        return

    file_ids = sorted(selected)
    use_case = ProcessDocumentsUseCase(
        container.processing_client,
        container.document_repo,
        container.session_repo,
    )

    async with ProgressAnimator(callback.message, base_text="⏳ Обработка документов") as progress:
        try:
            await use_case.execute(
                ProcessDocumentsCommand(
                    user_id=user.id,
                    telegram_id=callback.from_user.id,
                    file_ids=file_ids,
                    operation=operation,
                )
            )
        except AppError as exc:
            await progress.finish(
                f"⚠️ Ошибка обработки:\n\n<code>{exc}</code>\n\n"
                "Вы можете вернуться к списку документов и повторить действие.",
                reply_markup=processing_error_keyboard(),
            )
            await callback.answer()
            return

        await progress.finish(
            "✅ Обработка завершена.\n\n"
            "Результаты доступны в истории и в карточке документа.",
            reply_markup=processing_result_keyboard(file_ids),
        )

    await state.update_data(selected_file_ids=[])
    await callback.answer()


@router.callback_query(F.data == "convert:formats")
async def show_convert_formats(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _selected(state):
        await callback.answer("Выберите хотя бы один документ", show_alert=True)
        return

    await safe_edit_text(
        callback.message,
        "🔁 Выберите целевой формат:",
        reply_markup=target_formats_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("convert:to:"))
async def convert_selected(
    callback: CallbackQuery,
    container: Container,
    state: FSMContext,
    user: User,
) -> None:
    target_format = callback.data.split(":")[-1]
    selected = await _selected(state)

    if not selected:
        await callback.answer("Выберите хотя бы один документ", show_alert=True)
        return

    file_ids = sorted(selected)
    use_case = ProcessDocumentsUseCase(
        container.processing_client,
        container.document_repo,
        container.session_repo,
    )

    async with ProgressAnimator(callback.message, base_text="⏳ Конвертация документов") as progress:
        try:
            await use_case.execute(
                ProcessDocumentsCommand(
                    user_id=user.id,
                    telegram_id=callback.from_user.id,
                    file_ids=file_ids,
                    operation=OperationType.CONVERT,
                    target_format=target_format,
                )
            )
        except AppError as exc:
            await progress.finish(
                f"⚠️ Ошибка конвертации:\n\n<code>{exc}</code>\n\n"
                "Вы можете вернуться к списку документов и повторить действие.",
                reply_markup=processing_error_keyboard(),
            )
            await callback.answer()
            return

        await progress.finish(
            "✅ Конвертация завершена.\n\nРезультаты доступны в истории.",
            reply_markup=processing_result_keyboard(file_ids),
        )

    await state.update_data(selected_file_ids=[])
    await callback.answer()
