import json
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app
from app.rag import ClinicKnowledgeBase
from app.settings import Settings


def test_kb_retrieves_relevant_preparation_and_regulation_chunks() -> None:
    kb = ClinicKnowledgeBase("kb")
    assert kb.ready is True
    assert len(kb.chunks) == 8

    surgery_hits = kb.search("Чи треба їсти перед видаленням зуба мудрості?")
    assert len(surgery_hits) >= 1
    assert surgery_hits[0].doc_id == "preparation_rules#s1"

    minor_hits = kb.search("Чи може прийти дитина 16 років без батьків?")
    assert len(minor_hits) >= 1
    assert minor_hits[0].doc_id == "clinic_regulations#s2"


def test_triage_endpoint_attaches_rag_sources_and_logs(tmp_path: Path) -> None:
    log_file = tmp_path / "rag_app.jsonl"
    settings = Settings(
        llm_provider="mock",
        db_path=str(tmp_path / "rag.db"),
        log_file=str(log_file),
        kb_dir="kb",
    )
    client = TestClient(create_app(settings))
    req_id = "req_rag_trace_01"

    res = client.post(
        "/api/triage",
        headers={"X-Request-ID": req_id},
        json={"message": "Потрібно видалити зуб мудрості, як підготуватися до прийому?"},
    )
    assert res.status_code == 200
    body = res.json()
    assert len(body["sources"]) >= 1
    assert body["sources"][0]["doc_id"] == "preparation_rules#s1"

    entries = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    rag_logs = [e for e in entries if e["request_id"] == req_id and e["layer"] == "rag"]
    assert len(rag_logs) == 1
    assert "preparation_rules#s1" in rag_logs[0]["doc_ids"]


def test_health_reports_not_loaded_when_kb_directory_missing(tmp_path: Path) -> None:
    settings = Settings(
        llm_provider="mock",
        db_path=str(tmp_path / "empty.db"),
        log_file=str(tmp_path / "empty.jsonl"),
        kb_dir=str(tmp_path / "nonexistent_kb"),
    )
    client = TestClient(create_app(settings))
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["extra"] == {"rag": "not_loaded"}