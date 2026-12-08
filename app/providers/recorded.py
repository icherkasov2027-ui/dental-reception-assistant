import hashlib
from pathlib import Path
from app.models import ProviderRequest, ProviderResponse
from app.providers.base import BaseProvider, ProviderError
from app.settings import Settings


def recording_key_for_request(request: ProviderRequest) -> str:
    user_text = ""
    for msg in reversed(request.messages):
        if msg.role == "user":
            user_text = msg.content.strip()
            break
    return hashlib.sha256(user_text.encode("utf-8")).hexdigest()[:16]


class RecordedProvider(BaseProvider):
    name = "recorded"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        key = recording_key_for_request(request)
        rec_path = Path(self.settings.recordings_dir) / f"{key}.json"
        if not rec_path.exists():
            raise ProviderError(
                kind="unavailable",
                message=f"Запис відповіді для офлайн-тесту не знайдено: {rec_path.name}",
                retryable=False,
                status_code=503,
            )
        return ProviderResponse.model_validate_json(rec_path.read_text(encoding="utf-8"))