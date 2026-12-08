import json
import random
import time
from app.models import ProviderRequest, ProviderResponse
from app.providers.base import BaseProvider, ProviderError
from app.settings import Settings


class MockProvider(BaseProvider):
    name = "mock"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        if self.settings.mock_delay_ms > 0:
            time.sleep(self.settings.mock_delay_ms / 1000.0)

        if (
            self.settings.mock_failure_kind != "none"
            and random.random() < self.settings.mock_failure_rate
        ):
            self._raise_simulated_failure(self.settings.mock_failure_kind)

        user_text = ""
        for msg in reversed(request.messages):
            if msg.role == "user":
                user_text = msg.content.lower()
                break

        payload = self._build_mock_payload(user_text)
        return ProviderResponse(
            content=json.dumps(payload, ensure_ascii=False),
            model=request.model,
            prompt_tokens=180,
            completion_tokens=95,
            latency_ms=max(5, self.settings.mock_delay_ms),
        )

    def _raise_simulated_failure(self, kind: str) -> None:
        if kind == "timeout":
            raise ProviderError(
                kind="timeout",
                message="Перевищено час очікування відповіді моделі.",
                retryable=True,
                status_code=504,
            )
        if kind == "rate_limit":
            raise ProviderError(
                kind="rate_limit",
                message="Перевищено ліміт запитів до AI-провайдера.",
                retryable=True,
                status_code=429,
            )
        if kind == "unavailable":
            raise ProviderError(
                kind="unavailable",
                message="AI-провайдер тимчасово недоступний.",
                retryable=True,
                status_code=503,
            )
        raise ProviderError(
            kind="invalid_output",
            message="Модель повернула некоректний JSON.",
            retryable=False,
            status_code=502,
        )

    def _build_mock_payload(self, text: str) -> dict:
        urgent_words = ("терміново", "розпухла", "набряк", "температура", "травма")
        urgency = "urgent" if any(w in text for w in urgent_words) else "routine"

        if any(w in text for w in ("зір", "лінзи", "офтальмолог", "лор")):
            return {
                "service_code": "UNSUPPORTED",
                "urgency": "routine",
                "preferred_time_text": None,
                "needs_clarification": False,
                "missing_info": [],
                "draft_reply": "Добрий день! Наша клініка спеціалізується виключно на стоматологічних послугах і не проводить перевірку зору.",
            }

        if any(w in text for w in ("гігієн", "чистк", "камінь")):
            return {
                "service_code": "HYGIENE_PRO",
                "urgency": urgency,
                "preferred_time_text": "зранку" if "зранку" in text else None,
                "needs_clarification": False,
                "missing_info": [],
                "draft_reply": "Добрий день! Рекомендуємо запис на професійну гігієну порожнини рота. Оберіть зручний вільний час зі списку.",
            }

        if any(w in text for w in ("видал", "вісімку", "мудрост")):
            return {
                "service_code": "SURGERY_EXTRACTION",
                "urgency": urgency,
                "preferred_time_text": None,
                "needs_clarification": False,
                "missing_info": [],
                "draft_reply": "Добрий день! Для видалення зуба потрібен прийом стоматолога-хірурга. Перед візитом бажано поїсти за 1.5–2 години та взяти знімок КТ за наявності.",
            }

        if "імплант" in text:
            return {
                "service_code": "IMPLANT_CONSULT",
                "urgency": urgency,
                "preferred_time_text": None,
                "needs_clarification": False,
                "missing_info": [],
                "draft_reply": "Добрий день! Запрошуємо на первинну консультацію стоматолога-імплантолога для складання плану лікування.",
            }

        symptom_words = ("зуб", "біль", "ниє", "пломб", "карієс", "кровот", "щелеп")
        if not any(w in text for w in symptom_words):
            return {
                "service_code": "THERAPY_CONSULT",
                "urgency": "routine",
                "preferred_time_text": None,
                "needs_clarification": True,
                "missing_info": [
                    "Опис симптомів або бажана стоматологічна послуга",
                    "Зручний день тижня та час візиту",
                ],
                "draft_reply": "Добрий день! Підкажіть, будь ласка, що саме турбує пацієнта (біль, плановий огляд чи гігієна) та у які дні зручно підійти?",
            }

        return {
            "service_code": "THERAPY_CONSULT",
            "urgency": urgency,
            "preferred_time_text": "четвер після 18:00" if "четвер" in text else None,
            "needs_clarification": False,
            "missing_info": [],
            "draft_reply": "Добрий день! Для огляду зуба рекомендуємо консультацію стоматолога-терапевта. Нижче наведені найближчі вільні вікна.",
        }