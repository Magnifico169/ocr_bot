import re
import shutil
from pathlib import Path
from uuid import UUID, uuid4

import fitz
from PIL import Image, ImageDraw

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
                results.append(await self._mask(document, request.source_variant))
            else:
                raise ValueError(f"Неизвестная операция: {request.operation}")

        return results

    async def _ocr(self, document) -> TaskResult:
        if document.minio_transcript_key:
            return TaskResult(
                file_id=document.file_id,
                transcript_key=document.minio_transcript_key,
                output_name=f"{Path(document.original_name).stem}.md",
            )

        with self._workspace() as workdir:
            source = await self.storage.download(document.minio_original_key, workdir / f"source.{document.extension}")
            self._validate_pages(source, document.extension)
            text = await self._extract_text(source, document.extension)
            transcript_key = await self._save_transcript(document, workdir, text)

            return TaskResult(
                file_id=document.file_id,
                transcript_key=transcript_key,
                output_name=f"{Path(document.original_name).stem}.md",
            )

    async def _mask(self, document, mask_mode: str | None = None) -> TaskResult:
        if document.minio_masked_key:
            return TaskResult(
                file_id=document.file_id,
                transcript_key=document.minio_transcript_key,
                masked_key=document.minio_masked_key,
                output_name=f"{Path(document.original_name).stem}_masked{Path(document.minio_masked_key).suffix}",
            )

        mode = mask_mode or "all"

        with self._workspace() as workdir:
            source = await self.storage.download(document.minio_original_key, workdir / f"source.{document.extension}")
            self._validate_pages(source, document.extension)

            if document.extension in IMAGE_EXTENSIONS:
                ocr_payload = await self.ocr.recognize(source)
                masked_path = self._mask_image_with_blocks(
                    source=source,
                    output=workdir / f"masked.{document.extension}",
                    blocks=ocr_payload.get("blocks", []),
                )
                masked_key = f"{document.user_id}/{document.file_id}/masked.{document.extension}"
                await self.storage.upload(masked_path, masked_key, self._content_type(document.extension))

                transcript_key = document.minio_transcript_key
                if not transcript_key:
                    transcript_key = await self._save_transcript(document, workdir, ocr_payload.get("text", ""))

                await self.documents.mark_result(
                    document.user_id,
                    document.file_id,
                    transcript_key=transcript_key,
                    masked_key=masked_key,
                )

                return TaskResult(
                    file_id=document.file_id,
                    transcript_key=transcript_key,
                    masked_key=masked_key,
                    output_name=f"{Path(document.original_name).stem}_masked.{document.extension}",
                )

            if document.extension == "pdf":
                masked_path, transcript_text = await self._mask_pdf(source, workdir / "masked.pdf", mode)
                masked_key = f"{document.user_id}/{document.file_id}/masked.pdf"
                await self.storage.upload(masked_path, masked_key, "application/pdf")

                transcript_key = document.minio_transcript_key
                if not transcript_key and transcript_text.strip():
                    transcript_key = await self._save_transcript(document, workdir, transcript_text)

                await self.documents.mark_result(
                    document.user_id,
                    document.file_id,
                    transcript_key=transcript_key,
                    masked_key=masked_key,
                )

                return TaskResult(
                    file_id=document.file_id,
                    transcript_key=transcript_key,
                    masked_key=masked_key,
                    output_name=f"{Path(document.original_name).stem}_masked.pdf",
                )

            if document.extension in TEXT_EXTENSIONS:
                text = source.read_text(encoding="utf-8", errors="ignore")
                masked_text = self._mask_text(text)
                masked_path = workdir / f"masked.{document.extension}"
                masked_path.write_text(masked_text, encoding="utf-8")

                masked_key = f"{document.user_id}/{document.file_id}/masked.{document.extension}"
                await self.storage.upload(masked_path, masked_key, self._content_type(document.extension))

                transcript_key = document.minio_transcript_key
                if not transcript_key:
                    transcript_key = await self._save_transcript(document, workdir, text)

                await self.documents.mark_result(
                    document.user_id,
                    document.file_id,
                    transcript_key=transcript_key,
                    masked_key=masked_key,
                )

                return TaskResult(
                    file_id=document.file_id,
                    transcript_key=transcript_key,
                    masked_key=masked_key,
                    output_name=f"{Path(document.original_name).stem}_masked.{document.extension}",
                )

            text = await self._extract_text(source, document.extension)
            masked_path = workdir / "masked.pdf"
            self._text_to_pdf(self._mask_text(text), masked_path)
            masked_key = f"{document.user_id}/{document.file_id}/masked.pdf"
            await self.storage.upload(masked_path, masked_key, "application/pdf")

            transcript_key = document.minio_transcript_key
            if not transcript_key:
                transcript_key = await self._save_transcript(document, workdir, text)

            await self.documents.mark_result(
                document.user_id,
                document.file_id,
                transcript_key=transcript_key,
                masked_key=masked_key,
            )

            return TaskResult(
                file_id=document.file_id,
                transcript_key=transcript_key,
                masked_key=masked_key,
                output_name=f"{Path(document.original_name).stem}_masked.pdf",
            )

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
            source_suffix = Path(source_key).suffix.lstrip(".") or document.extension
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
                    pix = page.get_pixmap(dpi=120)
                    image_path = source.parent / f"page_{page.number + 1}.png"
                    pix.save(image_path)
                    chunks.append((await self.ocr.recognize(image_path)).get("text", ""))
            return "\n\n".join(chunks)

        return (await self.ocr.recognize(source)).get("text", "")

    def _mask_image_with_blocks(self, source: Path, output: Path, blocks: list[dict]) -> Path:
        image = Image.open(source).convert("RGB")
        draw = ImageDraw.Draw(image)

        for block in blocks:
            text = block.get("text", "")
            bbox = block.get("bbox")
            if bbox and self._contains_pii(text):
                draw.rectangle(self._expand_bbox(bbox, image.size), fill="black")

        save_format = "JPEG" if output.suffix.lower() in {".jpg", ".jpeg"} else None
        image.save(output, format=save_format)
        return output

    async def _mask_pdf(self, source: Path, output: Path, mask_mode: str) -> tuple[Path, str]:
        src_doc = fitz.open(source)
        if len(src_doc) > self.max_pages:
            raise ValueError(f"Документ превышает ограничение в {self.max_pages} страниц")

        out_doc = fitz.open()
        transcript_chunks: list[str] = []

        for page_index, page in enumerate(src_doc):
            pix = page.get_pixmap(dpi=120)
            image_path = source.parent / f"pdf_page_{page_index + 1}.png"
            pix.save(image_path)

            ocr_payload = await self.ocr.recognize(image_path)
            transcript_chunks.append(ocr_payload.get("text", ""))

            masked_page = self._mask_image_with_blocks(
                source=image_path,
                output=source.parent / f"masked_page_{page_index + 1}.png",
                blocks=ocr_payload.get("blocks", []),
            )

            image = Image.open(masked_page)
            rect = fitz.Rect(0, 0, image.width, image.height)
            new_page = out_doc.new_page(width=image.width, height=image.height)
            new_page.insert_image(rect, filename=str(masked_page))

        out_doc.save(output)
        return output, "\n\n".join(transcript_chunks)

    async def _save_transcript(self, document, workdir: Path, text: str) -> str:
        md_path = workdir / "transcript.md"
        md_path.write_text(text, encoding="utf-8")
        key = f"{document.user_id}/{document.file_id}/transcript.md"
        await self.storage.upload(md_path, key, "text/markdown")
        await self.documents.mark_result(document.user_id, document.file_id, transcript_key=key)
        return key

    def _validate_pages(self, source: Path, extension: str) -> None:
        if extension == "pdf":
            doc = fitz.open(source)
            if len(doc) > self.max_pages:
                raise ValueError(f"Документ превышает ограничение в {self.max_pages} страниц")

    async def _convert_file(self, source: Path, output: Path, source_extension: str, target_format: str) -> None:
        if target_format in {"txt", "md", "xml"}:
            text = source.read_text(encoding="utf-8", errors="ignore") if source_extension in TEXT_EXTENSIONS else await self._extract_text(source, source_extension)
            output.write_text(text, encoding="utf-8")
            return

        if target_format == "pdf":
            text = await self._extract_text(source, source_extension)
            self._text_to_pdf(text, output)
            return

        text = await self._extract_text(source, source_extension)
        output.write_text(text, encoding="utf-8")

    @staticmethod
    def _text_to_pdf(text: str, output: Path) -> None:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), text[:6000], fontsize=11)
        doc.save(output)

    @staticmethod
    def _contains_pii(text: str) -> bool:
        patterns = [
            r"\+?\d[\d\s\-()]{8,}\d",
            r"\b\d{3}\b",
            r"\b\d{9}\b",
            r"[\w.+-]+@[\w-]+\.[\w.-]+",
            r"\b\d{4}\s?\d{6}\b",
            r"\b\d{12}\b",
            r"\b\d{11}\b",
            r"\b\d{4}\s?\d{4}\s?\d{4}\s?\d{4}\b",
        ]
        return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in patterns)

    @classmethod
    def _mask_text(cls, text: str) -> str:
        masked = text
        patterns = [
            r"\+?\d[\d\s\-()]{8,}\d",
            r"\b\d{3}\b",
            r"\b\d{9}\b",
            r"[\w.+-]+@[\w-]+\.[\w.-]+",
            r"\b\d{4}\s?\d{6}\b",
            r"\b\d{12}\b",
            r"\b\d{11}\b",
            r"\b\d{4}\s?\d{4}\s?\d{4}\s?\d{4}\b",
        ]
        for pattern in patterns:
            masked = re.sub(pattern, "■■■■", masked, flags=re.IGNORECASE)
        return masked

    @staticmethod
    def _expand_bbox(bbox: list[int], image_size: tuple[int, int], padding: int = 4) -> tuple[int, int, int, int]:
        width, height = image_size
        x1, y1, x2, y2 = [int(value) for value in bbox]
        return (
            max(0, x1 - padding),
            max(0, y1 - padding),
            min(width, x2 + padding),
            min(height, y2 + padding),
        )

    @staticmethod
    def _content_type(extension: str) -> str:
        return {
            "md": "text/markdown",
            "txt": "text/plain",
            "xml": "application/xml",
            "pdf": "application/pdf",
            "png": "image/png",
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "img": "application/octet-stream",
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
