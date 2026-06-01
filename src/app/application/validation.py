from pathlib import Path
from app.domain.errors import UnsupportedFormatError

SUPPORTED_INPUT_EXTENSIONS = {"doc", "docx", "md", "txt", "pdf", "xml", "djvu", "img", "png", "jpg", "jpeg"}
SUPPORTED_TARGET_EXTENSIONS = {"doc", "docx", "md", "txt", "pdf", "xml"}


def normalize_extension(filename: str) -> str:
    suffix = Path(filename).suffix.lower().lstrip(".")
    return "jpg" if suffix == "jpeg" else suffix


def validate_input_extension(filename: str) -> str:
    extension = normalize_extension(filename)
    if extension not in SUPPORTED_INPUT_EXTENSIONS:
        raise UnsupportedFormatError(extension or "unknown")
    return extension


def validate_target_format(target_format: str) -> str:
    normalized = target_format.lower().lstrip(".")
    if normalized not in SUPPORTED_TARGET_EXTENSIONS:
        raise UnsupportedFormatError(normalized)
    return normalized
