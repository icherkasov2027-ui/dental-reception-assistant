import re
from pathlib import Path
from pydantic import ValidationError
from app.gateway import LLMGateway
from app.models import (
    ProviderMessage,
    ProviderRequest,
    TriageExtraction,
    UrgencyLevel,
)
from app.providers.base import ProviderError
from app.settings import Settings
from app.telemetry import get_request_id, log_event

PHONE_RE = re.compile(r"(\+?\d[\d\s\-\(\)]{8,}\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PRICE_MENTION_RE = re.compile(r"\b\d+\s*(?:грн|uah|₴|гривень|гривні)\b", re.IGNORECASE)
FORBIDDEN_WORDS = ("безкоштовно", "0 грн", "знижка 100%")
URGENT_TRIGGERS = ("набряк", "розпухл", "температура 38", "температура 39", "боляче ковтати", "травма щелепи")

PROMPT_PATH = Path("prompts/triage/v1.md")


def mask_pii(text: str) -> str:
    masked = PHONE_RE.sub("[PHONE]", text)
    return EMAIL_RE.sub("[EMAIL]", masked)


def load_system_prompt() -> str:
    if PROMPT_PATH.exists():
        return PROMPT_PATH.read_text(encoding="utf-8")
    return (
        "Ти — асистент адміністратора стоматологічної клініки. "
        "Поверни JSON за схемою TriageExtraction українською мовою без вигаданих цін."
    )


def _strip_markdown_fences(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3:
            cleaned = "\n".join(lines[1:-1]).strip()
    return cleaned


class TriageOrchestrator:
    def __init__(self, settings: Settings, gateway: LLMGateway) -> None:
        self.settings = settings
        self.gateway = gateway

    def _validate_three_layers(
        self,
        raw_content: str,
        sanitized_message: str,
    ) -> TriageExtraction:
        # Шар 1: синтаксис JSON та схема Pydantic
        cleaned = _strip_markdown_fences(raw_content)
        try:
            extraction = TriageExtraction.model_validate_json(cleaned)
        except ValidationError as exc:
            raise ValueError(f"Помилка схеми JSON: {exc.errors()[0]['msg']}") from exc

        # Шар 2: бізнес-логіка полів (якщо потрібне уточнення — список не може бути порожнім)
        if extraction.needs_clarification and not extraction.missing_info:
            extraction.missing_info = ["Уточніть скарги або бажану стоматологічну послугу"]

        # Шар 3: антигалюцинація цін і детермінована перевірка червоних прапорців терміновості
        reply_lower = extraction.draft_reply.lower()
        if PRICE_MENTION_RE.search(extraction.draft_reply) or any(
            w in reply_lower for w in FORBIDDEN_WORDS
        ):
            raise ValueError(
                "У draft_reply заборонено вказувати ціни, знижки або обіцяти безкоштовний прийом."
            )

        msg_lower = sanitized_message.lower()
        if any(trigger in msg_lower for trigger in URGENT_TRIGGERS):
            extraction.urgency = UrgencyLevel.URGENT

        return extraction

    def run_triage(
        self,
        message: str,
        preferred_date: str | None = None,
    ) -> tuple[TriageExtraction, str]:
        log_event(self.settings, layer="orchestration", event="triage_orchestration_start")
        sanitized = mask_pii(message)
        date_hint = preferred_date or "не вказано"

        messages = [
            ProviderMessage(role="system", content=load_system_prompt()),
            ProviderMessage(
                role="user",
                content=f"Бажана дата: {date_hint}\nЗвернення:\n<<<{sanitized}>>>",
            ),
        ]

        last_error_reason = "Невідома помилка валідації"
        for attempt in range(1, 3):
            request = ProviderRequest(
                messages=messages,
                model=self.settings.llm_model,
                temperature=0.0,
                max_tokens=2048,
                response_schema=TriageExtraction.model_json_schema(),
                request_id=get_request_id(),
            )
            raw_response, provider_kind = self.gateway.complete(request)
            try:
                extraction = self._validate_three_layers(raw_response.content, sanitized)
                log_event(
                    self.settings,
                    layer="orchestration",
                    event="triage_orchestration_done",
                    attempt=attempt,
                    service_code=extraction.service_code.value,
                    urgency=extraction.urgency.value,
                )
                return extraction, provider_kind
            except ValueError as err:
                last_error_reason = str(err)
                log_event(
                    self.settings,
                    layer="orchestration",
                    event="validation_retry",
                    level="WARNING",
                    attempt=attempt,
                    reason=last_error_reason,
                )
                if attempt == 1:
                    messages.append(
                        ProviderMessage(role="assistant", content=raw_response.content)
                    )
                    messages.append(
                        ProviderMessage(
                            role="user",
                            content=(
                                f"Попередня відповідь не пройшла перевірку: {last_error_reason}. "
                                "Виправ помилку і поверни лише валідний JSON за схемою."
                            ),
                        )
                    )

        raise ProviderError(
            kind="invalid_output",
            message=f"Модель двічі повернула невалідну відповідь ({last_error_reason}).",
            retryable=False,
            status_code=502,
        )