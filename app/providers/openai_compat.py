from app.models import ProviderRequest, ProviderResponse
from app.providers.base import BaseProvider, ProviderError
from app.settings import Settings


class OpenAICompatProvider(BaseProvider):
    name = "openai_compat"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        raise ProviderError(
            kind="not_implemented",
            message="Реальний OpenAI-сумісний провайдер буде підключено на етапі ПР15.",
            retryable=False,
            status_code=501,
        )