import time
from pathlib import Path
from app.models import ProviderRequest, ProviderResponse
from app.providers.base import BaseProvider, ProviderError
from app.providers.mock import MockProvider
from app.providers.openai_compat import OpenAICompatProvider
from app.providers.recorded import RecordedProvider, recording_key_for_request
from app.settings import Settings
from app.telemetry import log_event


class LLMGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.provider: BaseProvider = self._build_provider()
        self.fallback_provider: BaseProvider = MockProvider(
            Settings(
                llm_provider="mock",
                db_path=settings.db_path,
                log_file=settings.log_file,
                mock_delay_ms=0,
                mock_failure_rate=0.0,
                mock_failure_kind="none",
            )
        )

    def _build_provider(self) -> BaseProvider:
        if self.settings.llm_provider == "mock":
            return MockProvider(self.settings)
        if self.settings.llm_provider == "recorded":
            return RecordedProvider(self.settings)
        return OpenAICompatProvider(self.settings)

    def complete(self, request: ProviderRequest) -> tuple[ProviderResponse, str]:
        max_attempts = 1 + self.settings.llm_max_retries
        last_error: ProviderError | None = None

        for attempt in range(1, max_attempts + 1):
            log_event(
                self.settings,
                layer="gateway",
                event="provider_call_start",
                provider=self.provider.name,
                model=request.model,
                attempt=attempt,
            )
            try:
                response = self.provider.generate(request)
                if self.settings.record_responses and self.provider.name == "openai_compat":
                    rec_dir = Path(self.settings.recordings_dir)
                    rec_dir.mkdir(parents=True, exist_ok=True)
                    key = recording_key_for_request(request)
                    (rec_dir / f"{key}.json").write_text(
                        response.model_dump_json(indent=2),
                        encoding="utf-8",
                    )

                provider_kind = (
                    self.provider.name
                    if self.provider.name in ("mock", "recorded")
                    else "main"
                )
                log_event(
                    self.settings,
                    layer="gateway",
                    event="provider_call_done",
                    provider=self.provider.name,
                    attempt=attempt,
                    latency_ms=response.latency_ms,
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                )
                return response, provider_kind
            except ProviderError as exc:
                last_error = exc
                log_event(
                    self.settings,
                    layer="gateway",
                    event="provider_call_error",
                    level="WARNING",
                    provider=self.provider.name,
                    attempt=attempt,
                    kind=exc.kind,
                    retryable=exc.retryable,
                )
                if not exc.retryable or attempt == max_attempts:
                    break
                sleep_s = self.settings.llm_retry_backoff_s * (2 ** (attempt - 1))
                if sleep_s > 0:
                    time.sleep(sleep_s)

        if self.settings.llm_fallback_to_mock and last_error is not None:
            log_event(
                self.settings,
                layer="gateway",
                event="provider_fallback_used",
                level="WARNING",
                reason=last_error.kind,
            )
            fallback_resp = self.fallback_provider.generate(request)
            return fallback_resp, "fallback"

        assert last_error is not None
        raise last_error