from pathlib import Path
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential


class OcrClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    @retry(
        retry=retry_if_exception_type((httpx.HTTPError, TimeoutError)),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def recognize(self, path: Path) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=180) as client:
            with path.open("rb") as file:
                response = await client.post(
                    f"{self.base_url}/ocr",
                    files={"file": (path.name, file, "application/octet-stream")},
                )
            response.raise_for_status()
            payload = response.json()
            return {
                "text": payload.get("text", ""),
                "blocks": payload.get("blocks", []),
            }
