# Dental Reception Assistant

AI-асистент адміністратора стоматологічної клініки для первинного розбору звернень пацієнтів, пошуку правил підготовки за регламентом клініки та формування чернетки відповіді перед підтвердженням запису.

## Структура репозиторію
- `docs/passport.md` — паспорт проєкту (проблема, роль користувача, сценарій, baseline, межа модель/код/людина, вибір моделі, ризики та бюджет).
- `docs/backlog.md` — план розробки за етапами ПР14–ПР20, відсортований за ризиком.
- `eval/cases.json` — початковий набір прикладів для оцінювання якості моделі.
- `AI_USAGE.md` — журнал використання AI-інструментів під час розробки.

## Запуск проєкту (ПР14)

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env
    uvicorn app.main:app --reload

Перевірка стану: GET http://127.0.0.1:8000/api/health, інтерфейс: http://127.0.0.1:8000/, тести: pytest.

## Запуск проєкту (ПР14)

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env
    uvicorn app.main:app --reload

Перевірка стану: GET http://127.0.0.1:8000/api/health, інтерфейс: http://127.0.0.1:8000/, тести: pytest.
