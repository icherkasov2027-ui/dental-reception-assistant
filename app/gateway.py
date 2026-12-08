from app.models import ProviderRequest, ProviderResponse
from app.providers.base import BaseProvider
from app.providers.mock import MockProvider
from app.providers.openai_compat import OpenAICompatProvider
from app.settings import Settings
from app.telemetry import log_event


class LLMGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.provider: BaseProvider = self._build_provider()

    def _build_provider(self) -> BaseProvider:
        if self.settings.llm_provider == "mock":
            return MockProvider(self.settings)
        return OpenAICompatProvider(self.settings)

    def complete(self, request: ProviderRequest) -> tuple[ProviderResponse, str]:
        log_event(
            self.settings,
            layer="gateway",
            event="provider_call_start",
            provider=self.provider.name,
            model=request.model,
        )
        response = self.provider.generate(request)
        provider_kind = "mock" if self.provider.name == "mock" else "main"
        log_event(
            self.settings,
            layer="gateway",
            event="provider_call_done",
            provider=self.provider.name,
            latency_ms=response.latency_ms,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
        )
        return response, provider_kind