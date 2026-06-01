from pathlib import Path

from aiogram import F, Router
from aiogram.types import CallbackQuery, FSInputFile

from app.application.use_cases.history import (
    DeleteDocumentsUseCase,
    DownloadDocumentCommand,
    DownloadDocumentUseCase,
    ListHistoryUseCase,
)
from app.application.use_cases.process_documents import ProcessDocumentsCommand, ProcessDocumentsUseCase
from app.domain.entities import DocumentVariant, OperationType, User
from app.domain.errors import AppError, DocumentNotFoundError
from app.presentation.telegram.di import Container
from app.presentation.telegram.keyboards import (
    document_detail_keyboard,
    history_convert_formats_keyboard,
    history_keyboard,
    main_menu,
)
from app.presentation.telegram.progress import ProgressAnimator
from app.presentation.telegram.safe_edit import safe_edit_text

router = Router()
PAGE_SIZE = 10


@router.callback_query(F.data.startswith("history:"))
async def history(callback: CallbackQuery, container: Container, user: User) -> None:
    page = int(callback.data.split(":")[1])
    documents = await ListHistoryUseCase(
        container.document_repo,
        container.settings.history_days,
    ).execute(user.id, page, PAGE_SIZE)

    if not documents:
        await safe_edit_text(
            callback.message,
            "🕘 История пуста." if page == 0 else "На этой странице нет документов.",
            reply_markup=main_menu(),
        )
        await callback.answer()
        return

    await safe_edit_text(
        callback.message,
        "🕘 История документов за последний месяц:",
        reply_markup=history_keyboard(documents, page),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("history-doc:"))
async def history_document(callback: CallbackQuery, container: Container, user: User) -> None:
    _, file_id, page = callback.data.split(":")
    document = await container.document_repo.get_by_user_and_file_id(user.id, file_id)

    if document is None or document.deleted_at is not None:
        await callback.answer("Документ не найден", show_alert=True)
        return

    await safe_edit_text(
        callback.message,
        f"📄 <b>{document.original_name}</b>\n\nВыберите действие:",
        reply_markup=document_detail_keyboard(document, int(page)),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("download:"))
async def download_document(callback: CallbackQuery, container: Container, user: User) -> None:
    _, file_id, variant_raw = callback.data.split(":")
    variant = DocumentVariant(variant_raw)
    destination_dir = Path(container.settings.bot_download_dir) / str(callback.from_user.id) / "out"

    try:
        path = await DownloadDocumentUseCase(container.document_repo, container.object_storage).execute(
            DownloadDocumentCommand(
                user_id=user.id,
                file_id=file_id,
                variant=variant,
                destination_dir=destination_dir,
            )
        )
    except AppError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    await callback.message.answer_document(FSInputFile(path))
    path.unlink(missing_ok=True)
    await callback.answer()


@router.callback_query(F.data.startswith("history-convert:"))
async def history_convert_choose_format(callback: CallbackQuery) -> None:
    _, file_id, source = callback.data.split(":")
    await safe_edit_text(
        callback.message,
        "🔁 Выберите целевой формат:",
        reply_markup=history_convert_formats_keyboard(file_id, source),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("history-convert-to:"))
async def history_convert_download(callback: CallbackQuery, container: Container, user: User) -> None:
    _, file_id, source, target_format = callback.data.split(":")
    source_variant = DocumentVariant.MASKED if source == "masked" else DocumentVariant.ORIGINAL

    use_case = ProcessDocumentsUseCase(
        container.processing_client,
        container.document_repo,
        container.session_repo,
    )

    async with ProgressAnimator(callback.message, base_text="⏳ Конвертирую документ") as progress:
        try:
            results = await use_case.execute(
                ProcessDocumentsCommand(
                    user_id=user.id,
                    telegram_id=callback.from_user.id,
                    file_ids=[file_id],
                    operation=OperationType.CONVERT,
                    target_format=target_format,
                    source_variant=source_variant,
                )
            )
            result = results[0]

            if not result.converted_key:
                raise DocumentNotFoundError("Сервис не вернул сконвертированный файл")

            out_dir = Path(container.settings.bot_download_dir) / str(callback.from_user.id) / "converted"
            out_dir.mkdir(parents=True, exist_ok=True)
            out_name = result.output_name or f"{file_id}.{target_format}"
            path = await container.object_storage.download_file(result.converted_key, out_dir / out_name)
        except AppError as exc:
            await progress.finish(
                f"⚠️ Ошибка конвертации:\n\n<code>{exc}</code>",
                reply_markup=main_menu(),
            )
            await callback.answer()
            return

        await progress.finish(
            "✅ Конвертация завершена. Отправляю файл.",
            reply_markup=main_menu(),
        )

    await callback.message.answer_document(FSInputFile(path))
    path.unlink(missing_ok=True)
    await callback.answer()


@router.callback_query(F.data.startswith("delete:"))
async def delete_document(callback: CallbackQuery, container: Container, user: User) -> None:
    file_id = callback.data.split(":")[1]

    try:
        await DeleteDocumentsUseCase(container.document_repo, container.object_storage).execute(user.id, [file_id])
    except AppError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    await safe_edit_text(
        callback.message,
        "🗑 Документ удалён.",
        reply_markup=main_menu(),
    )
    await callback.answer()
