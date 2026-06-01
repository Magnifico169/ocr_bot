from pathlib import Path
from uuid import uuid4

from aiogram import Router
from aiogram.types import Message

from app.application.use_cases.upload_document import UploadDocumentCommand, UploadDocumentUseCase
from app.domain.entities import User
from app.domain.errors import UnsupportedFormatError
from app.presentation.telegram.di import Container
from app.presentation.telegram.keyboards import after_upload_menu, main_menu
from app.presentation.telegram.progress import ProgressAnimator

router = Router()


@router.message(lambda message: message.document is not None)
async def upload_document(message: Message, container: Container, user: User) -> None:
    document = message.document
    original_name = document.file_name or f"document_{uuid4().hex}"
    download_dir = Path(container.settings.bot_download_dir) / str(message.from_user.id)
    download_dir.mkdir(parents=True, exist_ok=True)
    local_path = download_dir / f"{uuid4().hex}_{original_name}"

    status_message = await message.answer("⏳ Загружаю файл")

    async with ProgressAnimator(status_message, base_text="⏳ Загружаю файл"):
        await message.bot.download(document, destination=local_path)

        use_case = UploadDocumentUseCase(
            container.object_storage,
            container.document_repo,
            container.session_repo,
        )

        try:
            await use_case.execute(
                UploadDocumentCommand(
                    user=user,
                    telegram_id=message.from_user.id,
                    local_path=local_path,
                    original_name=original_name,
                )
            )
        except UnsupportedFormatError as exc:
            await status_message.edit_text(
                f"⚠️ Файл не принят: {exc}",
                reply_markup=main_menu(),
            )
            return
        finally:
            local_path.unlink(missing_ok=True)

    await status_message.edit_text(
        f"✅ Файл добавлен в сессию:\n\n<code>{original_name}</code>",
        reply_markup=after_upload_menu(),
    )


@router.message(lambda message: message.photo is not None)
async def upload_photo(message: Message, container: Container, user: User) -> None:
    photo = message.photo[-1]
    original_name = f"photo_{photo.file_unique_id}.jpg"

    download_dir = Path(container.settings.bot_download_dir) / str(message.from_user.id)
    download_dir.mkdir(parents=True, exist_ok=True)
    local_path = download_dir / original_name

    status_message = await message.answer("⏳ Загружаю изображение")

    async with ProgressAnimator(status_message, base_text="⏳ Загружаю изображение"):
        await message.bot.download(photo, destination=local_path)

        use_case = UploadDocumentUseCase(
            container.object_storage,
            container.document_repo,
            container.session_repo,
        )

        await use_case.execute(
            UploadDocumentCommand(
                user=user,
                telegram_id=message.from_user.id,
                local_path=local_path,
                original_name=original_name,
            )
        )
        local_path.unlink(missing_ok=True)

    await status_message.edit_text(
        "✅ Изображение добавлено в сессию.",
        reply_markup=after_upload_menu(),
    )
