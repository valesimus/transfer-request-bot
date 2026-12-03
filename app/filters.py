"""Простые правила без нейросети: ключевые слова, телефоны, проверка полей."""
from __future__ import annotations

import re
from datetime import datetime

PHONE_RE = re.compile(r"(?<![\w.])\+?\d[\d \-()]{6,}\d(?![\w.])")


def norm(s: str | None) -> str:
    return (s or "").lower().replace("ё", "е")


def keyword_hit(text: str, keywords: list[str], stop_words: list[str] | None = None) -> bool:
    t = norm(text)
    if stop_words and any(norm(s) in t for s in stop_words):
        return False
    return any(norm(k) in t for k in keywords)


def mask_phones(text: str) -> str:
    """Телефоны не отправляем во внешние нейросети."""
    return PHONE_RE.sub("[PHONE]", text or "")


def extract_phone(text: str) -> str | None:
    for m in PHONE_RE.finditer(text or ""):
        digits = re.sub(r"\D", "", m.group())
        if 9 <= len(digits) <= 15:
            return "+" + digits if m.group().lstrip().startswith("+") else digits
    return None


def valid_date(value) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip()[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return None


def valid_time(value) -> str | None:
    if not isinstance(value, str):
        return None
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", value)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def to_int(value) -> int | None:
    try:
        n = int(float(value))
        return n if 0 < n < 100 else None
    except (TypeError, ValueError):
        return None


def clean_str(value, limit: int = 200) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:limit] if value and value.lower() not in ("null", "none", "unknown", "-") else None


def to_price(value) -> float | None:
    try:
        n = float(str(value).replace(",", ".").replace(" ", "").strip("€$"))
        return n if 0 < n < 10000 else None
    except (TypeError, ValueError):
        return None
