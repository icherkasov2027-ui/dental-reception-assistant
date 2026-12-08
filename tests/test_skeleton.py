import json
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app
from app.settings import Settings


def _build_client(tmp_path: Path, **overrides) -> tuple[TestClient, Path]:
    db_file = tmp_path / "test_clinic.db"
    log_file = tmp_path / "test_app.jsonl"
    settings = Settings(
        llm_provider="mock",
        db_path=str(db_file),
        log_file=str(log_file),
        app_version="test-v1",
        **overrides,
    )
    app = create_app(settings)
    return TestClient(app), log_file


def test_health_endpoint_returns_active_config(tmp_path: Path) -> None:
    client, _ = _build_client(tmp_path)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID", "").startswith("req_")

    body = response.json()
    assert body["status"] == "ok"
    assert body["provider"] == "mock"
    assert body["mode"] == "mock"
    assert body["storage"] == "ok"
    assert body["extra"] == {"rag": "not_loaded"}


def test_triage_and_confirm_traverses_all_layers_with_same_request_id(tmp_path: Path) -> None:
    client, log_file = _build_client(tmp_path)
    custom_req_id = "req_trace_e2e_01"

    triage_res = client.post(
        "/api/triage",
        headers={"X-Request-ID": custom_req_id},
        json={
            "message": "Добрий день! Ниє нижній зуб зліва, чи можна у четвер після 18:00?",
            "preferred_date": "2026-12-10",
        },
    )
    assert triage_res.status_code == 200
    assert triage_res.headers["X-Request-ID"] == custom_req_id

    data = triage_res.json()
    assert data["request_id"] == custom_req_id
    assert data["status"] == "awaiting_confirmation"
    assert data["provider_kind"] == "mock"
    assert data["triage"]["service_code"] == "THERAPY_CONSULT"
    assert len(data["pricing_and_slots"]["available_slots"]) >= 1

    lines = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    layers_seen = {entry["layer"] for entry in lines if entry["request_id"] == custom_req_id}
    assert {"controller", "service", "orchestration", "gateway", "storage"}.issubset(layers_seen)

    slot_id = data["pricing_and_slots"]["available_slots"][0]["slot_id"]
    confirm_res = client.post(
        f"/api/triage/{custom_req_id}/confirm",
        json={"slot_id": slot_id, "final_reply": "Записали вас на четвер о 18:30."},
    )
    assert confirm_res.status_code == 200
    assert confirm_res.json()["status"] == "confirmed"


def test_validation_and_simulated_provider_timeout(tmp_path: Path) -> None:
    client_ok, _ = _build_client(tmp_path)
    bad_res = client_ok.post("/api/triage", json={"message": "hi"})
    assert bad_res.status_code == 422
    assert bad_res.json()["error"]["kind"] == "validation_error"

    client_fail, _ = _build_client(
        tmp_path,
        mock_failure_rate=1.0,
        mock_failure_kind="timeout",
    )
    fail_res = client_fail.post(
        "/api/triage",
        json={"message": "Потрібна консультація терапевта щодо пломби."},
    )
    assert fail_res.status_code == 504
    err = fail_res.json()["error"]
    assert err["kind"] == "timeout"
    assert err["retryable"] is True