from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class OperationType(StrEnum):
    MASK = "mask"
    OCR = "ocr"
    CONVERT = "convert"


class DocumentVariant(StrEnum):
    ORIGINAL = "original"
    TRANSCRIPT = "transcript"
    MASKED = "masked"


@dataclass(frozen=True)
class User:
    id: UUID
    telegram_id: int
    phone: str | None


@dataclass(frozen=True)
class SessionDocument:
    file_id: str
    original_name: str
    extension: str
    minio_key: str
    last_used_at: datetime


@dataclass(frozen=True)
class Document:
    id: UUID
    user_id: UUID
    file_id: str
    original_name: str
    extension: str
    minio_original_key: str
    minio_transcript_key: str | None
    minio_masked_key: str | None
    created_at: datetime
    processed_at: datetime | None
    deleted_at: datetime | None


@dataclass(frozen=True)
class ProcessingResult:
    file_id: str
    operation: OperationType
    original_key: str | None = None
    transcript_key: str | None = None
    masked_key: str | None = None
    converted_key: str | None = None
    output_name: str | None = None
