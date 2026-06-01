import re
from dataclasses import dataclass

MASK_REPLACEMENT = "■■■■"
_FLAGS = re.IGNORECASE
MIN_DIGIT_COUNT = 9
LONG_DIGIT_SEQUENCE = re.compile(r"\d{9,}")
SEPARATED_DIGIT_RUN = re.compile(r"(?<!\d)(?:\d[\s\-.]*){8,}\d(?!\d)")


@dataclass(frozen=True)
class PiiPattern:
    name: str
    pattern: re.Pattern[str]


def _compile(name: str, pattern: str) -> PiiPattern:
    return PiiPattern(name=name, pattern=re.compile(pattern, _FLAGS))


# Formats that are not a plain digit run (phones, emails, mixed alphanumeric).
PII_PATTERNS: tuple[PiiPattern, ...] = (
    _compile(
        "cvv",
        r"(?:CVV|CVC|CVV2|код)\s*[:\s]?\d{3}\b",
    ),
    _compile(
        "driver_license",
        r"\b\d{2}[АВЕКМНОРСТУХABEKMHOPCTYX]{2}\s?\d{6}\b",
    ),
    _compile(
        "phone_ru",
        r"(?:\+7|8)[\s\-]?(?:\(\d{3,5}\)|\d{3,5})[\s\-]*\d{3}[\s\-]?\d{2}[\s\-]?\d{2}\b",
    ),
    _compile(
        "phone_ru_area",
        r"\(\d{3,5}\)\s*\d{3}[\s\-]?\d{2}[\s\-]?\d{2}\b",
    ),
    _compile(
        "email",
        r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}",
    ),
)


def _digit_count(value: str) -> int:
    return sum(char.isdigit() for char in value)


def _collect_digit_spans(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []

    for match in LONG_DIGIT_SEQUENCE.finditer(text):
        spans.append((match.start(), match.end(), match.group(0)))

    for match in SEPARATED_DIGIT_RUN.finditer(text):
        value = match.group(0).strip()
        if _digit_count(value) >= MIN_DIGIT_COUNT:
            spans.append((match.start(), match.end(), value))

    return spans


def _collect_spans(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for item in PII_PATTERNS:
        for match in item.pattern.finditer(text):
            value = match.group(0).strip()
            if value:
                spans.append((match.start(), match.end(), value))
    spans.extend(_collect_digit_spans(text))
    return spans


def _dedupe_spans(spans: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    spans.sort(key=lambda item: (item[1] - item[0], item[0]), reverse=True)
    selected: list[tuple[int, int, str]] = []
    for start, end, value in spans:
        if any(not (end <= other_start or start >= other_end) for other_start, other_end, _ in selected):
            continue
        selected.append((start, end, value))
    return selected


def find_matches(text: str) -> list[str]:
    spans = _dedupe_spans(_collect_spans(text))
    return sorted({value for _, _, value in spans}, key=len, reverse=True)


def contains_pii(text: str) -> bool:
    if any(item.pattern.search(text) for item in PII_PATTERNS):
        return True
    return any(_digit_count(match.group(0)) >= MIN_DIGIT_COUNT for match in LONG_DIGIT_SEQUENCE.finditer(text)) or any(
        _digit_count(match.group(0)) >= MIN_DIGIT_COUNT for match in SEPARATED_DIGIT_RUN.finditer(text)
    )


def mask_text(text: str) -> str:
    spans = _dedupe_spans(_collect_spans(text))
    if not spans:
        return text

    masked = text
    for start, end, _ in sorted(spans, key=lambda item: item[0], reverse=True):
        masked = masked[:start] + MASK_REPLACEMENT + masked[end:]
    return masked
