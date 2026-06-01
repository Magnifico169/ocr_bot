import asyncio
import os
import tempfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from fastapi import FastAPI, File, UploadFile
from PIL import Image
from surya.inference import SuryaInferenceManager
from surya.recognition import RecognitionPredictor
from surya.recognition.schema import BlockOCRResult, PageOCRResult

app = FastAPI(title="Surya OCR Service")

ocr_model_name = os.getenv("SURYA_MODEL_CHECKPOINT", "datalab-to/surya-ocr-2")
recognizer: RecognitionPredictor | None = None


def _surya_version() -> str:
    try:
        return version("surya-ocr")
    except PackageNotFoundError:
        return "unknown"


def _html_to_text(html: str) -> str:
    if not html.strip():
        return ""
    return BeautifulSoup(html, "html.parser").get_text(separator=" ", strip=True)


def _block_to_api(block: BlockOCRResult) -> dict[str, Any] | None:
    if block.skipped or block.error:
        return None

    text = _html_to_text(block.html)
    if not text:
        return None

    bbox = block.bbox
    return {
        "text": text,
        "bbox": [int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])],
        "confidence": block.confidence,
    }


def _page_to_payload(page: PageOCRResult) -> tuple[str, list[dict[str, Any]]]:
    api_blocks: list[dict[str, Any]] = []
    text_chunks: list[str] = []

    for block in sorted(page.blocks, key=lambda item: item.reading_order):
        api_block = _block_to_api(block)
        if api_block is None:
            continue
        api_blocks.append(api_block)
        text_chunks.append(api_block["text"])

    return "\n".join(text_chunks).strip(), api_blocks


@app.on_event("startup")
async def startup() -> None:
    global recognizer
    manager = SuryaInferenceManager(lazy=False)
    recognizer = RecognitionPredictor(manager)


@app.get("/health")
async def health() -> dict[str, str]:
    return {
        "status": "ok" if recognizer is not None else "starting",
        "backend": "vllm",
        "model": ocr_model_name,
        "surya_version": _surya_version(),
    }


@app.post("/ocr")
async def ocr(file: UploadFile = File(...)) -> dict[str, Any]:
    assert recognizer is not None

    suffix = Path(file.filename or "image.png").suffix or ".png"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await file.read())
        tmp_path = Path(tmp.name)

    try:
        image = Image.open(tmp_path).convert("RGB")
        pages = await asyncio.to_thread(recognizer, [image])
        text, blocks = _page_to_payload(pages[0])
        return {"text": text, "blocks": blocks}
    finally:
        tmp_path.unlink(missing_ok=True)
