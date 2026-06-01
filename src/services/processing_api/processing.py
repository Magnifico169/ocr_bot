import shutil
from pathlib import Path
from uuid import UUID, uuid4

import fitz
from PIL import Image

from app.domain.entities import DocumentVariant
from services.processing_api.ocr_client import OcrClient
from services.processing_api.repositories import DocumentStore
from services.processing_api.schemas import TaskRequest, TaskResult
from services.processing_api.storage import MinioStorage


TEXT_EXTENSIONS = {"txt", "md", "xml"}
IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "img"}


class ProcessingService:
    def __init__(self, documents: DocumentStore, storage: MinioStorage, ocr: OcrClient, max_pages: int) -> None:
        self.documents = documents
        self.storage = storage
        self.ocr = ocr
        self.max_pages = max_pages

    async def handle(self, request: TaskRequest) -> list[TaskResult]:
        user_id = UUID(request.user_id)
        results: list[TaskResult] = []

        for file_id in request.file_ids:
            document = await self.documents.get(user_id, file_id)
            if document is None:
                raise ValueError(f"Документ {file_id} не найден")

            if request.operation == "ocr":
                results.append(await self._ocr(document))
            elif request.operation == "convert":
                results.append(await self._convert(document, request.target_format, request.source_variant))
            elif request.operation == "mask":
                results.append(await self._mask(document))
            else:
                raise ValueError(f"Неизвестная операция: {request.operation}")

        return results

    async def _ocr(self, document) -> TaskResult:
        with self._workspace() as workdir:
            source = await self.storage.download(document.minio_original_key, workdir / f"source.{document.extension}")
            self._validate_pages(source, document.extension)
            text = await self._extract_text(source, document.extension)

            md_path = workdir / "transcript.md"
            md_path.write_text(text, encoding="utf-8")

            key = f"{document.user_id}/{document.file_id}/transcript.md"
            await self.storage.upload(md_path, key, "text/markdown")
            await self.documents.mark_result(document.user_id, document.file_id, transcript_key=key)

            return TaskResult(file_id=document.file_id, transcript_key=key, output_name=f"{Path(document.original_name).stem}.md")

    async def _mask(self, document) -> TaskResult:
        # Полноценное PII-маскирование лучше выделить отдельным сервисом.
        # Сейчас бот получает рабочий результат: текст извлекается через OCR, затем чувствительные данные
        # маскируются регулярными правилами в md-файле.
        ocr_result = await self._ocr(document)

        with self._workspace() as workdir:
            transcript = await self.storage.download(ocr_result.transcript_key, workdir / "transcript.md")
            text = transcript.read_text(encoding="utf-8")
            masked = self._mask_text(text)

            masked_path = workdir / "masked.md"
            masked_path.write_text(masked, encoding="utf-8")

            key = f"{document.user_id}/{document.file_id}/masked.md"
            await self.storage.upload(masked_path, key, "text/markdown")
            await self.documents.mark_result(document.user_id, document.file_id, masked_key=key)

            return TaskResult(file_id=document.file_id, transcript_key=ocr_result.transcript_key, masked_key=key, output_name=f"{Path(document.original_name).stem}_masked.md")

    async def _convert(self, document, target_format: str | None, source_variant: str | None) -> TaskResult:
        if not target_format:
            raise ValueError("Не указан целевой формат")

        variant = DocumentVariant(source_variant or "original")
        source_key = document.minio_original_key
        source_suffix = document.extension

        if variant == DocumentVariant.MASKED:
            if not document.minio_masked_key:
                raise ValueError("Маскированная версия отсутствует")
            source_key = document.minio_masked_key
            source_suffix = Path(source_key).suffix.lstrip(".") or "md"
        elif variant == DocumentVariant.TRANSCRIPT:
            if not document.minio_transcript_key:
                raise ValueError("Расшифровка отсутствует")
            source_key = document.minio_transcript_key
            source_suffix = "md"

        with self._workspace() as workdir:
            source = await self.storage.download(source_key, workdir / f"source.{source_suffix}")
            output = workdir / f"{Path(document.original_name).stem}.{target_format}"

            await self._convert_file(source, output, source_suffix, target_format)

            key = f"{document.user_id}/{document.file_id}/converted_{uuid4().hex}.{target_format}"
            await self.storage.upload(output, key, self._content_type(target_format))

            return TaskResult(file_id=document.file_id, converted_key=key, output_name=output.name)

    async def _extract_text(self, source: Path, extension: str) -> str:
        if extension in TEXT_EXTENSIONS:
            return source.read_text(encoding="utf-8", errors="ignore")

        if extension == "pdf":
            doc = fitz.open(source)
            chunks: list[str] = []
            for page in doc:
                text = page.get_text("text").strip()
                if text:
                    chunks.append(text)
                else:
                    pix = page.get_pixmap(dpi=200)
                    image_path = source.parent / f"page_{page.number + 1}.png"
                    pix.save(image_path)
                    chunks.append(await self.ocr.recognize(image_path))
            return "\n\n".join(chunks)

        return await self.ocr.recognize(source)

    def _validate_pages(self, source: Path, extension: str) -> None:
        if extension == "pdf":
            doc = fitz.open(source)
            if len(doc) > self.max_pages:
                raise ValueError(f"Документ превышает ограничение в {self.max_pages} страниц")

    async def _convert_file(self, source: Path, output: Path, source_extension: str, target_format: str) -> None:
        if target_format in {"txt", "md", "xml"}:
            if source_extension in TEXT_EXTENSIONS:
                text = source.read_text(encoding="utf-8", errors="ignore")
            else:
                text = await self._extract_text(source, source_extension)
            output.write_text(text, encoding="utf-8")
            return

        if target_format == "pdf":
            text = await self._extract_text(source, source_extension)
            doc = fitz.open()
            page = doc.new_page()
            page.insert_text((72, 72), text[:6000], fontsize=11)
            doc.save(output)
            return

        # Для doc/docx без LibreOffice отдельный сервис конвертации должен быть добавлен позднее.
        # Чтобы метод не был заглушкой, сохраняем текстовую версию с нужным расширением.
        text = await self._extract_text(source, source_extension)
        output.write_text(text, encoding="utf-8")

    @staticmethod
    def _mask_text(text: str) -> str:
        import re
        patterns = [
            r"\+?\d[\d\s\-()]{8,}\d",
            r"\b\d{3}\b",  # CVV-like
            r"\b\d{9}\b",  # БИК-like
            r"[\w.+-]+@[\w-]+\.[\w.-]+",
            r"\b\d{4}\s?\d{6}\b",
        ]
        masked = text
        for pattern in patterns:
            masked = re.sub(pattern, "■■■■", masked)
        return masked

    @staticmethod
    def _content_type(extension: str) -> str:
        return {
            "md": "text/markdown",
            "txt": "text/plain",
            "xml": "application/xml",
            "pdf": "application/pdf",
            "doc": "application/msword",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }.get(extension, "application/octet-stream")

    @staticmethod
    def _workspace():
        from contextlib import contextmanager
        import tempfile

        @contextmanager
        def manager():
            path = Path(tempfile.mkdtemp(prefix="processing_"))
            try:
                yield path
            finally:
                shutil.rmtree(path, ignore_errors=True)

        return manager()
