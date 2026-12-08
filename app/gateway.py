from pathlib import Path
from app.models import ProviderRequest, ProviderResponse
from app.providers.base import BaseProvider
from app.providers.mock import MockProvider
from app.providers.openai_compat import OpenAICompatProvider
from app.providers.recorded import RecordedProvider, recording_key_for_request
from app.settings import Settings
from app.telemetry import log_event


class LLMGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.provider: BaseProvider = self._build_provider()

    def _build_provider(self) -> BaseProvider:
        if self.settings.llm_provider == "mock":
            return MockProvider(self.settings)
        if self.settings.llm_provider == "recorded":
            return RecordedProvider(self.settings)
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

        if self.settings.record_responses and self.provider.name == "openai_compat":
            rec_dir = Path(self.settings.recordings_dir)
            rec_dir.mkdir(parents=True, exist_ok=True)
            key = recording_key_for_request(request)
            (rec_dir / f"{key}.json").write_text(
                response.model_dump_json(indent=2),
                encoding="utf-8",
            )

        if self.provider.name in ("mock", "recorded"):
            provider_kind = self.provider.name
        else:
            provider_kind = "main"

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