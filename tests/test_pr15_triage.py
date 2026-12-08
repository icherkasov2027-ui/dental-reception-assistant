import json
from pathlib import Path
from fastapi.testclient import TestClient
from app.gateway import LLMGateway
from app.main import create_app
from app.models import ProviderRequest, ProviderResponse
from app.orchestration import TriageOrchestrator, mask_pii
from app.providers.base import BaseProvider
from app.settings import Settings


def test_pii_masking_strips_phone_and_email() -> None:
    raw = "Мене звати Іван, тел. +38 (067) 123-45-67, пошта patient@example.com, болить зуб."
    masked = mask_pii(raw)
    assert "067" not in masked
    assert "patient@example.com" not in masked
    assert "[PHONE]" in masked
    assert "[EMAIL]" in masked


def test_validation_retries_once_when_model_leaks_price(tmp_path: Path) -> None:
    class PriceLeakingProvider(BaseProvider):
        name = "mock"
        calls = 0

        def generate(self, request: ProviderRequest) -> ProviderResponse:
            self.calls += 1
            if self.calls == 1:
                bad_payload = {
                    "service_code": "THERAPY_CONSULT",
                    "urgency": "routine",
                    "preferred_time_text": None,
                    "needs_clarification": False,
                    "missing_info": [],
                    "draft_reply": "Консультація коштуватиме 500 грн, приходьте завтра.",
                }
                return ProviderResponse(content=json.dumps(bad_payload, ensure_ascii=False), model="test")

            fixed_payload = {
                "service_code": "THERAPY_CONSULT",
                "urgency": "routine",
                "preferred_time_text": None,
                "needs_clarification": False,
                "missing_info": [],
                "draft_reply": "Добрий день! Запрошуємо на консультацію стоматолога-терапевта.",
            }
            return ProviderResponse(content=json.dumps(fixed_payload, ensure_ascii=False), model="test")

    settings = Settings(
        llm_provider="mock",
        db_path=str(tmp_path / "test.db"),
        log_file=str(tmp_path / "test.jsonl"),
    )
    gateway = LLMGateway(settings)
    fake_provider = PriceLeakingProvider()
    gateway.provider = fake_provider

    orchestrator = TriageOrchestrator(settings, gateway)
    extraction, _, _ = orchestrator.run_triage("Болить нижній зуб зліва.")

    assert fake_provider.calls == 2
    assert "500 грн" not in extraction.draft_reply


def test_recorded_provider_replays_saved_cases(tmp_path: Path) -> None:
    recordings = list(Path("tests/recordings").glob("*.json"))
    assert len(recordings) >= 5, "Запустіть eval/run.py --record для збереження записів"

    settings = Settings(
        llm_provider="recorded",
        db_path=str(tmp_path / "rec.db"),
        log_file=str(tmp_path / "rec.jsonl"),
        recordings_dir="tests/recordings",
    )
    client = TestClient(create_app(settings))
    cases = json.loads(Path("eval/cases.json").read_text(encoding="utf-8"))

    res = client.post("/api/triage", json=cases[0]["input"])
    assert res.status_code == 200
    body = res.json()
    assert body["provider_kind"] == "recorded"
    assert body["triage"]["service_code"] == "THERAPY_CONSULT"