import time
import httpx
from app.models import ProviderRequest, ProviderResponse
from app.providers.base import BaseProvider, ProviderError
from app.settings import Settings


class OpenAICompatProvider(BaseProvider):
    name = "openai_compat"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        api_key = self.settings.llm_api_key.get_secret_value().strip()
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "X-Request-ID": request.request_id,
        }
        body = {
            "model": request.model,
            "messages": [m.model_dump() for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "response_format": {"type": "json_object"},
        }

        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.settings.llm_timeout_s) as client:
                response = client.post(url, headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                kind="timeout",
                message="Перевищено час очікування відповіді від LLM API.",
                retryable=True,
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                kind="unavailable",
                message="Не вдалося з'єднатися із сервером LLM API.",
                retryable=True,
                status_code=503,
            ) from exc

        latency_ms = int((time.perf_counter() - started) * 1000)

        if response.status_code == 429:
            raise ProviderError(
                kind="rate_limit",
                message="Перевищено ліміт запитів до зовнішнього AI-провайдера.",
                retryable=True,
                status_code=429,
            )
        if response.status_code >= 500:
            raise ProviderError(
                kind="unavailable",
                message="Зовнішній AI-провайдер тимчасово недоступний.",
                retryable=True,
                status_code=503,
            )
        if response.status_code >= 400:
            detail = response.text[:200]
            raise ProviderError(
                kind="invalid_output",
                message=f"Провайдер відхилив запит ({response.status_code}): {detail}",
                retryable=False,
                status_code=502,
            )

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens", 0))
            completion_tokens = int(usage.get("completion_tokens", 0))
            used_model = str(data.get("model") or request.model)
        except Exception as exc:
            raise ProviderError(
                kind="invalid_output",
                message="Некоректний формат конверта відповіді від LLM API.",
                retryable=False,
                status_code=502,
            ) from exc

        return ProviderResponse(
            content=content,
            model=used_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
        )