import json
from uuid import UUID

import websockets
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.domain.entities import DocumentVariant, OperationType, ProcessingResult
from app.domain.errors import ProcessingFailedError
from app.domain.ports import ProcessingClient


class WsProcessingClient(ProcessingClient):
    def __init__(self, url: str) -> None:
        self.url = url

    @retry(
        retry=retry_if_exception_type((OSError, TimeoutError, websockets.WebSocketException)),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    async def process(
        self,
        user_id: UUID,
        file_ids: list[str],
        operation: OperationType,
        target_format: str | None = None,
        source_variant: DocumentVariant | None = None,
    ) -> list[ProcessingResult]:
        request = {
            "user_id": str(user_id),
            "file_ids": file_ids,
            "operation": operation.value,
            "target_format": target_format,
            "source_variant": source_variant.value if source_variant else None,
        }
        async with websockets.connect(self.url, open_timeout=10, close_timeout=10) as websocket:
            await websocket.send(json.dumps(request, ensure_ascii=False))
            raw_response = await websocket.recv()

        payload = json.loads(raw_response)
        if payload.get("status") != "ok":
            raise ProcessingFailedError(payload.get("message", "Ошибка обработки"))

        return [
            ProcessingResult(
                file_id=item["file_id"],
                operation=operation,
                original_key=item.get("original_key"),
                transcript_key=item.get("transcript_key"),
                masked_key=item.get("masked_key"),
                converted_key=item.get("converted_key"),
                output_name=item.get("output_name"),
            )
            for item in payload.get("results", [])
        ]
