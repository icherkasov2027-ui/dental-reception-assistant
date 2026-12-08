# API-контракти проєкту (ПР14)

## 1. HTTP-маршрути

### `GET /api/health`
Повертає стан застосунку та активну конфігурацію без виклику моделі й без розкриття ключа:
```json
{
  "status": "ok",
  "version": "dev",
  "provider": "mock",
  "model": "gemini-2.5-flash",
  "mode": "mock",
  "storage": "ok",
  "extra": {"rag": "not_loaded"},
  "uptime_s": 3
}
```

### `POST /api/triage`
Приймає звернення пацієнта (`message`: 5–1500 символів, `preferred_date`: опційно `YYYY-MM-DD`) і повертає картку у стані `awaiting_confirmation` зі структурою `triage`, підібраними кодом ціною й слотами (`pricing_and_slots`) та чернеткою `draft_reply`.

### `POST /api/triage/{request_id}/confirm`
Приймає `slot_id` та `final_reply`, переводить звернення зі стану `awaiting_confirmation` у `confirmed` і позначає слот зайнятим.

## 2. Єдиний формат помилки
```json
{
  "error": {
    "kind": "unavailable",
    "message": "AI-провайдер тимчасово недоступний. Спробуйте повторити запит.",
    "retryable": true,
    "request_id": "req_a1b2c3d4"
  }
}
```
Види помилок: `validation_error` (`422`), `not_found` (`404`), `conflict` (`409`), `rate_limit` (`429`), `not_implemented` (`501`), `invalid_output` (`502`), `unavailable` (`503`), `timeout` (`504`).

## 3. Контракт провайдера та схема структурованого виходу
* `ProviderRequest`: `messages`, `model`, `temperature`, `max_tokens`, `response_schema`, `request_id`.
* `ProviderResponse`: `content`, `model`, `prompt_tokens`, `completion_tokens`, `latency_ms`.
* `TriageExtraction` (структурований вихід моделі): `service_code`, `urgency`, `preferred_time_text`, `needs_clarification`, `missing_info`, `draft_reply`.