import shutil
from pathlib import Path
from uuid import UUID, uuid4

import fitz
from PIL import Image, ImageDraw

from app.domain.entities import DocumentVariant
from services.processing_api import pii
from services.processing_api.ocr_client import OcrClient
from services.processing_api.repositories import DocumentStore
from services.processing_api.schemas import TaskRequest, TaskResult
from services.processing_api.storage import MinioStorage


TEXT_EXTENSIONS = {"txt", "md", "xml"}
IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "img"}
PDF_RENDER_DPI = 250
LARGE_BLOCK_AREA_RATIO = 0.08
MIN_REOCR_BLOCK_SIZE = 180
TILE_WIDTH = 700
TILE_HEIGHT = 420
TILE_OVERLAP = 60
MAX_REOCR_DEPTH = 1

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

    async def _mask(self, document) -> TaskResult:
        if document.minio_masked_key:
            return TaskResult(
                file_id=document.file_id,
                transcript_key=document.minio_transcript_key,
                masked_key=document.minio_masked_key,
                output_name=f"{Path(document.original_name).stem}_masked{Path(document.minio_masked_key).suffix}",
            )

        mode = "all"

        with self._workspace() as workdir:
            source = await self.storage.download(document.minio_original_key, workdir / f"source.{document.extension}")
            self._validate_pages(source, document.extension)

            if document.extension in IMAGE_EXTENSIONS:
                ocr_payload = await self.ocr.recognize(source)
                masked_path = await self._mask_image_with_blocks(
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
                masked_text = pii.mask_text(text)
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
            self._text_to_pdf(pii.mask_text(text), masked_path)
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
                    continue

                # OCR only for scanned pages. If OCR is unstable, do not fail the whole PDF.
                try:
                    pix = page.get_pixmap(dpi=PDF_RENDER_DPI, alpha=False)
                    image_path = source.parent / f"page_{page.number + 1}.png"
                    pix.save(image_path)
                    chunks.append((await self.ocr.recognize(image_path)).get("text", ""))
                except Exception as exc:
                    chunks.append(f"[OCR page {page.number + 1} failed: {exc}]")
            doc.close()
            return "\n\n".join(chunks)

        return (await self.ocr.recognize(source)).get("text", "")

    async def _mask_image_with_blocks(
        self,
        source: Path,
        output: Path,
        blocks: list[dict],
    ) -> Path:
        image = Image.open(source).convert("RGB")
        draw = ImageDraw.Draw(image)

        await self._redact_image_blocks_adaptive(
            image=image,
            draw=draw,
            blocks=blocks,
            offset=(0, 0),
            workdir=source.parent,
            depth=0,
        )

        save_format = "JPEG" if output.suffix.lower() in {".jpg", ".jpeg"} else None
        image.save(output, format=save_format)
        image.close()
        return output

    async def _mask_pdf(self, source: Path, output: Path, mask_mode: str) -> tuple[Path, str]:
        """CPU-safe PDF masking.

        This method no longer OCRs every page unconditionally. For complex PDFs it first uses the
        native text layer and applies PyMuPDF redactions. OCR is used only for scanned pages or,
        in image/all mode, as best-effort visual masking. OCR failures are recorded in transcript
        but do not fail the entire document.
        """
        doc = fitz.open(source)
        if len(doc) > self.max_pages:
            doc.close()
            raise ValueError(f"Документ превышает ограничение в {self.max_pages} страниц")

        transcript_chunks: list[str] = []

        for page_index, page in enumerate(doc):
            page_text = page.get_text("text").strip()
            if page_text:
                transcript_chunks.append(page_text)

            redactions_added = 0

            if mask_mode in {"text", "all", None} and page_text:
                redactions_added += self._add_pdf_text_redactions(page, page_text)

            # OCR visual masking is best-effort. It is intentionally skipped for text-only mode.
            # For complex PDFs this masks text rendered inside images, but if OCR fails,
            # the native text-layer redactions above are still saved.
            should_try_visual_ocr = mask_mode in {"images", "all", None} or not page_text
            if should_try_visual_ocr:
                try:
                    ocr_payload = await self._ocr_pdf_page_as_image(page, source.parent, page_index)
                    ocr_text = ocr_payload.get("text", "").strip()
                    if ocr_text and not page_text:
                        transcript_chunks.append(ocr_text)

                    redactions_added += self._add_pdf_ocr_redactions(page, ocr_payload.get("blocks", []))
                except Exception as exc:
                    transcript_chunks.append(f"[OCR page {page_index + 1} failed: {exc}]")

            if redactions_added:
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)

        doc.save(output, garbage=4, deflate=True)
        doc.close()
        return output, "\n\n".join(transcript_chunks)

    def _add_pdf_text_redactions(self, page: fitz.Page, page_text: str) -> int:
        redactions_added = 0
        for matched_text in pii.find_matches(page_text):
            # search_for works well for exact substrings from the text layer.
            for rect in page.search_for(matched_text):
                page.add_redact_annot(rect, fill=(0, 0, 0))
                redactions_added += 1
        return redactions_added

    async def _ocr_pdf_page_as_image(self, page: fitz.Page, workdir: Path, page_index: int) -> dict:
        pix = page.get_pixmap(dpi=PDF_RENDER_DPI, alpha=False)
        image_path = workdir / f"pdf_page_{page_index + 1}.png"
        pix.save(image_path)
        return await self.ocr.recognize(image_path)

    def _add_pdf_ocr_redactions(self, page: fitz.Page, blocks: list[dict]) -> int:
        redactions_added = 0
        page_rect = page.rect
        pix_width, pix_height = self._page_pixel_size(page, PDF_RENDER_DPI)
        scale_x = page_rect.width / pix_width
        scale_y = page_rect.height / pix_height

        for block in blocks:
            text = block.get("text", "")
            bbox = block.get("bbox")
            if not bbox or not pii.contains_pii(text):
                continue

            x1, y1, x2, y2 = [float(value) for value in bbox]

            area_ratio = ((x2 - x1) * (y2 - y1)) / (pix_width * pix_height)
            if area_ratio >= LARGE_BLOCK_AREA_RATIO:
                continue

            rect = fitz.Rect(
                x1 * scale_x,
                y1 * scale_y,
                x2 * scale_x,
                y2 * scale_y,
            )

            rect = rect + (-2, -2, 2, 2)
            page.add_redact_annot(rect, fill=(0, 0, 0))
            redactions_added += 1

        return redactions_added

    @staticmethod
    def _page_pixel_size(page: fitz.Page, dpi: int) -> tuple[float, float]:
        zoom = dpi / 72
        return page.rect.width * zoom, page.rect.height * zoom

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
            try:
                if len(doc) > self.max_pages:
                    raise ValueError(f"Документ превышает ограничение в {self.max_pages} страниц")
            finally:
                doc.close()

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
        try:
            page = doc.new_page()
            page.insert_text((72, 72), text[:6000], fontsize=11)
            doc.save(output)
        finally:
            doc.close()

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

    async def _redact_image_blocks_adaptive(
        self,
        image: Image.Image,
        draw: ImageDraw.ImageDraw,
        blocks: list[dict],
        offset: tuple[int, int],
        workdir: Path,
        depth: int,
    ) -> int:
        redactions = 0

        for block in blocks:
            text = block.get("text", "")
            bbox = block.get("bbox")

            if not bbox or not pii.contains_pii(text):
                continue

            global_bbox = self._offset_bbox(bbox, offset)
            global_bbox = self._clamp_bbox(global_bbox, image.size)

            if self._should_reocr_bbox(global_bbox, image.size, depth):
                redactions += await self._redact_large_image_bbox_by_tiles(
                    image=image,
                    draw=draw,
                    bbox=global_bbox,
                    workdir=workdir,
                    depth=depth + 1,
                )
                continue

            draw.rectangle(self._expand_bbox(global_bbox, image.size), fill="black")
            redactions += 1

        return redactions


    async def _redact_large_image_bbox_by_tiles(
        self,
        image: Image.Image,
        draw: ImageDraw.ImageDraw,
        bbox: tuple[int, int, int, int],
        workdir: Path,
        depth: int,
    ) -> int:
        redactions = 0
        x1, y1, x2, y2 = bbox

        for tile_bbox in self._iter_tiles_in_bbox(bbox):
            tx1, ty1, tx2, ty2 = tile_bbox

            crop = image.crop((tx1, ty1, tx2, ty2))
            tile_path = workdir / f"tile_{tx1}_{ty1}_{tx2}_{ty2}.png"
            crop.save(tile_path)

            try:
                payload = await self.ocr.recognize(tile_path)
            finally:
                tile_path.unlink(missing_ok=True)

            tile_blocks = payload.get("blocks", [])

            if tile_blocks:
                redactions += await self._redact_image_blocks_adaptive(
                    image=image,
                    draw=draw,
                    blocks=tile_blocks,
                    offset=(tx1, ty1),
                    workdir=workdir,
                    depth=depth,
                )
            elif pii.contains_pii(payload.get("text", "")):
                # Последний fallback: маскируем плитку, но не весь исходный huge block.
                draw.rectangle(self._expand_bbox(tile_bbox, image.size), fill="black")
                redactions += 1

        return redactions


    def _should_reocr_bbox(
        self,
        bbox: tuple[int, int, int, int],
        image_size: tuple[int, int],
        depth: int,
    ) -> bool:
        if depth >= MAX_REOCR_DEPTH:
            return False

        x1, y1, x2, y2 = bbox
        width = x2 - x1
        height = y2 - y1

        if width < MIN_REOCR_BLOCK_SIZE or height < MIN_REOCR_BLOCK_SIZE:
            return False

        return self._bbox_area_ratio(bbox, image_size) >= LARGE_BLOCK_AREA_RATIO


    @staticmethod
    def _bbox_area_ratio(
        bbox: tuple[int, int, int, int],
        image_size: tuple[int, int],
    ) -> float:
        image_width, image_height = image_size
        x1, y1, x2, y2 = bbox

        if image_width <= 0 or image_height <= 0:
            return 0.0

        return max(0, x2 - x1) * max(0, y2 - y1) / (image_width * image_height)


    @staticmethod
    def _offset_bbox(
        bbox: list[int] | tuple[int, int, int, int],
        offset: tuple[int, int],
    ) -> tuple[int, int, int, int]:
        ox, oy = offset
        x1, y1, x2, y2 = [int(value) for value in bbox]
        return x1 + ox, y1 + oy, x2 + ox, y2 + oy


    @staticmethod
    def _clamp_bbox(
        bbox: tuple[int, int, int, int],
        image_size: tuple[int, int],
    ) -> tuple[int, int, int, int]:
        width, height = image_size
        x1, y1, x2, y2 = bbox

        return (
            max(0, min(width, x1)),
            max(0, min(height, y1)),
            max(0, min(width, x2)),
            max(0, min(height, y2)),
        )


    @staticmethod
    def _iter_tiles_in_bbox(
        bbox: tuple[int, int, int, int],
        tile_width: int = TILE_WIDTH,
        tile_height: int = TILE_HEIGHT,
        overlap: int = TILE_OVERLAP,
    ):
        x1, y1, x2, y2 = bbox

        step_x = max(1, tile_width - overlap)
        step_y = max(1, tile_height - overlap)

        y = y1
        while y < y2:
            x = x1
            tile_y2 = min(y + tile_height, y2)

            while x < x2:
                tile_x2 = min(x + tile_width, x2)
                yield x, y, tile_x2, tile_y2

                if tile_x2 >= x2:
                    break
                x += step_x

            if tile_y2 >= y2:
                break
            y += step_y
