import json
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from app.settings import Settings

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")


def get_request_id() -> str:
    return request_id_ctx.get()


def set_request_id(request_id: str) -> None:
    request_id_ctx.set(request_id)


def log_event(
    settings: Settings,
    layer: str,
    event: str,
    level: str = "INFO",
    **fields: Any,
) -> None:
    log_path = Path(settings.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    secret = settings.llm_api_key.get_secret_value().strip()
    record: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "request_id": get_request_id(),
        "layer": layer,
        "event": event,
    }
    for key, value in fields.items():
        text_val = str(value)
        if secret and secret in text_val:
            text_val = text_val.replace(secret, "***")
        record[key] = value if not isinstance(value, str) else text_val

    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")