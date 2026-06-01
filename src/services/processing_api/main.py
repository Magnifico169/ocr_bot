import logging

from fastapi import FastAPI, WebSocket

from services.processing_api.config import ProcessingSettings
from services.processing_api.ocr_client import OcrClient
from services.processing_api.processing import ProcessingService
from services.processing_api.repositories import DocumentStore
from services.processing_api.schemas import TaskRequest, TaskResponse
from services.processing_api.storage import MinioStorage

logger = logging.getLogger(__name__)

settings = ProcessingSettings()

storage = MinioStorage(
    endpoint=settings.minio_endpoint,
    access_key=settings.minio_access_key,
    secret_key=settings.minio_secret_key,
    bucket=settings.minio_bucket,
    secure=settings.minio_secure,
)
documents = DocumentStore(settings.postgres_dsn)
ocr = OcrClient(settings.ocr_service_url)
processing = ProcessingService(documents, storage, ocr, max_pages=settings.max_pages)

app = FastAPI(title="Processing API")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws/tasks")
async def task_socket(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        payload = await websocket.receive_json()
        request = TaskRequest.model_validate(payload)
        results = await processing.handle(request)
        response = TaskResponse(status="ok", results=results)
        await websocket.send_json(response.model_dump())
    except Exception as exc:
        logger.exception("Task processing failed")
        await websocket.send_json(TaskResponse(status="error", message=str(exc)).model_dump())
    finally:
        await websocket.close()
