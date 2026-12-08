import re
from pydantic import ValidationError
from app.gateway import LLMGateway
from app.models import ProviderMessage, ProviderRequest, TriageExtraction
from app.providers.base import ProviderError
from app.settings import Settings
from app.telemetry import get_request_id, log_event


PHONE_RE = re.compile(r"(\+?\d[\d\s\-\(\)]{8,}\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def mask_pii(text: str) -> str:
    masked = PHONE_RE.sub("[PHONE]", text)
    return EMAIL_RE.sub("[EMAIL]", masked)


class TriageOrchestrator:
    def __init__(self, settings: Settings, gateway: LLMGateway) -> None:
        self.settings = settings
        self.gateway = gateway

    def run_triage(
        self,
        message: str,
        preferred_date: str | None = None,
    ) -> tuple[TriageExtraction, str]:
        log_event(self.settings, layer="orchestration", event="triage_orchestration_start")
        sanitized = mask_pii(message)
        date_hint = preferred_date or "не вказано"

        request = ProviderRequest(
            messages=[
                ProviderMessage(
                    role="system",
                    content=(
                        "Ти помічник адміністратора стоматологічної клініки. "
                        "Класифікуй звернення пацієнта за довідником послуг, визнач терміновість "
                        "і склади ввічливу чернетку відповіді українською мовою без вигаданих цін."
                    ),
                ),
                ProviderMessage(
                    role="user",
                    content=f"Бажана дата: {date_hint}\nЗвернення:\n<<<{sanitized}>>>",
                ),
            ],
            model=self.settings.llm_model,
            temperature=0.0,
            max_tokens=512,
            response_schema=TriageExtraction.model_json_schema(),
            request_id=get_request_id(),
        )

        raw_response, provider_kind = self.gateway.complete(request)
        try:
            extraction = TriageExtraction.model_validate_json(raw_response.content)
        except ValidationError as exc:
            raise ProviderError(
                kind="invalid_output",
                message="Модель повернула структуру, що не відповідає контракту.",
                retryable=False,
                status_code=502,
            ) from exc

        log_event(
            self.settings,
            layer="orchestration",
            event="triage_orchestration_done",
            service_code=extraction.service_code.value,
            urgency=extraction.urgency.value,
        )
        return extraction, provider_kind