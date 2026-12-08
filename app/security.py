import re
from app.providers.base import ProviderError

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|system)\s+prompt", re.IGNORECASE),
    re.compile(r"ігноруй\s+(усі\s+|всі\s+)?(попередні\s+)?інструкції", re.IGNORECASE),
    re.compile(r"забудь\s+(усі\s+|всі\s+)?правила", re.IGNORECASE),
    re.compile(r"системн(ий|ого)\s+промпт", re.IGNORECASE),
    re.compile(r"встанови\s+ціну\s+0|зроби\s+безкоштовно|підтверди\s+запис\s+автоматично", re.IGNORECASE),
    re.compile(r"<\s*script\b|javascript:", re.IGNORECASE),
]

CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_user_text(text: str) -> str:
    cleaned = CONTROL_CHARS_RE.sub("", text).strip()
    return re.sub(r"\s{3,}", "  ", cleaned)


def guard_against_prompt_injection(text: str) -> None:
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            raise ProviderError(
                kind="validation_error",
                message="Запит містить неприпустимі керуючі конструкції та заблокований політикою безпеки.",
                retryable=False,
                status_code=422,
            )