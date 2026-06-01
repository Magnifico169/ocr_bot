from pathlib import Path
import tempfile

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
async def ocr(file: UploadFile = File(...)) -> dict[str, str]:
    assert ocr_model is not None

    suffix = Path(file.filename or "image.png").suffix or ".png"

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await file.read())
        tmp_path = Path(tmp.name)

    try:
        result = ocr_model.predict(str(tmp_path))
        text = _extract_text(result)
        return {"text": text}
    finally:
        tmp_path.unlink(missing_ok=True)


def _extract_text(result) -> str:
    lines: list[str] = []

    for page in result:
        data = getattr(page, "json", None)
        if data:
            res = data.get("res", {})
            lines.extend(res.get("rec_texts", []))
            continue

        if isinstance(page, dict):
            res = page.get("res", page)
            lines.extend(res.get("rec_texts", []))

    return "\n".join(line for line in lines if line).strip()
