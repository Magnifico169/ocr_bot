from pathlib import Path
import tempfile
from typing import Any

from fastapi import FastAPI, File, UploadFile
from paddleocr import PaddleOCR

app = FastAPI(title="PaddleOCR Service")

ocr_model: PaddleOCR | None = None


@app.on_event("startup")
async def startup() -> None:
    global ocr_model
    ocr_model = PaddleOCR(
        lang="ru",
        device="cpu",
        enable_mkldnn=False,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/ocr")
async def ocr(file: UploadFile = File(...)) -> dict[str, Any]:
    assert ocr_model is not None

    suffix = Path(file.filename or "image.png").suffix or ".png"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await file.read())
        tmp_path = Path(tmp.name)

    try:
        result = ocr_model.predict(str(tmp_path))
        blocks = _extract_blocks(result)
        text = "\n".join(block["text"] for block in blocks if block["text"]).strip()
        return {"text": text, "blocks": blocks}
    finally:
        tmp_path.unlink(missing_ok=True)


def _extract_blocks(result: Any) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []

    for page in result:
        data = getattr(page, "json", None)
        if callable(data):
            data = data()

        if data:
            page_data = data.get("res", data)
        elif isinstance(page, dict):
            page_data = page.get("res", page)
        else:
            continue

        texts = page_data.get("rec_texts", []) or []
        scores = page_data.get("rec_scores", []) or []
        boxes = (
            page_data.get("rec_boxes")
            or page_data.get("dt_boxes")
            or page_data.get("dt_polys")
            or page_data.get("rec_polys")
            or []
        )

        for index, text in enumerate(texts):
            if not text:
                continue

            raw_box = boxes[index] if index < len(boxes) else None
            blocks.append(
                {
                    "text": str(text),
                    "bbox": _normalize_bbox(raw_box),
                    "confidence": float(scores[index]) if index < len(scores) else None,
                }
            )

    return blocks


def _normalize_bbox(raw_box: Any) -> list[int] | None:
    if raw_box is None:
        return None

    if isinstance(raw_box, (list, tuple)) and len(raw_box) == 4 and all(
        isinstance(value, (int, float)) for value in raw_box
    ):
        x1, y1, x2, y2 = raw_box
        return [int(x1), int(y1), int(x2), int(y2)]

    if isinstance(raw_box, (list, tuple)):
        points: list[tuple[float, float]] = []
        for point in raw_box:
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                points.append((float(point[0]), float(point[1])))

        if points:
            xs = [point[0] for point in points]
            ys = [point[1] for point in points]
            return [int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))]

    return None
