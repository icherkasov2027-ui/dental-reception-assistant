# Dental Reception Assistant — AI-асистент адміністратора стоматологічної клініки

Вебсервіс на базі **FastAPI + SQLite + OpenAI-compatible LLM + локальний RAG** для автоматизації первинного розбору звернень пацієнтів: класифікації послуги, оцінки терміновості, пошуку правил підготовки з бази знань клініки, підбору вільних слотів із розкладу та формування чернетки відповіді під контролем адміністратора (**Human-in-the-Loop**).

## Архітектура та структура репозиторію
* `app/main.py` — HTTP-контролер FastAPI (`/api/health`, `/api/triage`, `/api/triage/{id}/confirm`), наскрізний `X-Request-ID`, rate limiting.
* `app/service.py` — прикладна бізнес-логіка розбору звернень і підтвердження запису.
* `app/orchestration.py` — маскування PII, пошук у базі знань, виклик LLM, 3-шарова валідація відповіді з автоматичним повтором.
* `app/rag.py` — локальний TF-IDF пошук по базі знань клініки (`kb/*.md`) зі стемінгом і символьними триграмами.
* `app/gateway.py` та `app/providers/` — абстракція провайдерів (`mock`, `recorded`, `openai_compat`), повторні спроби (retry) та fallback.
* `app/storage.py` — транзакційне сховище SQLite (`services`, `slots`, `triage_requests`).
* `app/security.py` — фільтр prompt-ін'єкцій та санітизація вхідного тексту.
* `kb/` — база знань клініки (правила підготовки до процедур, регламент роботи, опис послуг).
* `prompts/triage/` — версіоновані системні інструкції (`v1.md`, `v2.md`).
* `eval/` — набори контрольних прикладів (`cases.json`, `rag_cases.json`), скрипти оцінювання (`run.py`, `eval_rag.py`) та збережені звіти (`eval/runs/`).
* `docs/` — паспорт проєкту, архітектура, ADR, API-контракти, результати вимірювань, Runbook та паспорт безпеки.

## Швидкий старт

1. **Клонування та створення віртуального середовища:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Налаштування конфігурації:**
   ```bash
   cp .env.example .env
   ```
   * Для автономного запуску без зовнішнього API залиште `LLM_PROVIDER=mock` або встановіть `LLM_PROVIDER=recorded`.
   * Для роботи з реальною LLM вкажіть `LLM_PROVIDER=openai_compat`, `LLM_BASE_URL`, `LLM_MODEL` та ваш `LLM_API_KEY`.

3. **Запуск сервера:**
   ```bash
   uvicorn app.main:app --reload
   ```
   * Вебінтерфейс адміністратора: `http://127.0.0.1:8000/`
   * Перевірка стану: `GET http://127.0.0.1:8000/api/health`
   * Інтерактивна документація OpenAPI: `http://127.0.0.1:8000/docs`

4. **Запуск автоматичних тестів та оцінювання:**
   ```bash
   pytest -v
   PYTHONPATH=. python eval/eval_rag.py
   ```

## Приклад роботи через API

```bash
curl -s -X POST [http://127.0.0.1:8000/api/triage](http://127.0.0.1:8000/api/triage) \
  -H "Content-Type: application/json" \
  -d '{"message": "Потрібно видалити зуб мудрості, як підготуватися до прийому?"}'
```

## Зведені результати оцінювання якості (ПР15–ПР16)
* **Основний AI-сценарій (`openai/gpt-oss-20b`, `eval/cases.json`, $k=3$):** `pass@1 = 100.0%` (7/7), `pass^3 = 71.4%` (5/7), затримка `p50 = 859 мс`, `p95 = 1047 мс`.
* **Додатковий компонент RAG (`kb/`, `eval/rag_cases.json`, $top\_k=3$):** `hit@3 = 100.0%` (8/8), `MRR = 1.0`, медіанний час пошуку `46 мкс`.