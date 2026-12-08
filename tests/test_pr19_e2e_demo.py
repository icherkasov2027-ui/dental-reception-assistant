from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app
from app.settings import Settings


def test_full_reception_demo_lifecycle(tmp_path: Path) -> None:
    db_file = tmp_path / "demo_clinic.db"
    log_file = tmp_path / "demo_app.jsonl"
    settings = Settings(
        llm_provider="mock",
        db_path=str(db_file),
        log_file=str(log_file),
        kb_dir="kb",
    )
    client = TestClient(create_app(settings))

    # 1. Перевірка вебінтерфейсу та стану системи
    home = client.get("/")
    assert home.status_code == 200
    assert "Асистент адміністратора клініки" in home.text

    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["storage"] == "ok"
    assert health["extra"]["rag"] == "ready"

    # 2. Первинний розбір звернення з телефоном (PII) та пошуком правил підготовки (RAG)
    triage_res = client.post(
        "/api/triage",
        headers={"X-Request-ID": "req_demo_flow_01"},
        json={
            "message": "Добрий день! Потрібно видалити зуб мудрості, мій тел. +380671112233, як підготуватися?",
            "preferred_date": "2026-12-10",
        },
    )
    assert triage_res.status_code == 200
    card = triage_res.json()
    assert card["status"] == "awaiting_confirmation"
    assert card["triage"]["service_code"] == "SURGERY_EXTRACTION"
    assert card["sources"][0]["doc_id"] == "preparation_rules#s1"
    assert len(card["pricing_and_slots"]["available_slots"]) == 1

    # 3. Підтвердження запису адміністратором (Human-in-the-Loop)
    slot_id = card["pricing_and_slots"]["available_slots"][0]["slot_id"]
    confirm_res = client.post(
        f"/api/triage/{card['request_id']}/confirm",
        json={
            "slot_id": slot_id,
            "final_reply": "Записали вас на видалення зуба 10 грудня о 14:00. Поїжте за 1.5–2 години до візиту.",
        },
    )
    assert confirm_res.status_code == 200
    assert confirm_res.json()["status"] == "confirmed"

    # 4. Перевірка, що зайнятий слот більше не пропонується новим пацієнтам
    next_triage = client.post(
        "/api/triage",
        json={"message": "Хочу записатися на видалення вісімки."},
    ).json()
    assert next_triage["pricing_and_slots"]["available_slots"] == []

    # 5. Перевірка журналу: наскрізний ID є, а відкритий номер телефону не потрапив у лог
    log_text = log_file.read_text(encoding="utf-8")
    assert "req_demo_flow_01" in log_text
    assert "0671112233" not in log_text