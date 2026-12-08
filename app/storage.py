import sqlite3
from pathlib import Path
from app.models import RequestStatus, SlotItem, TriageResponse
from app.providers.base import ProviderError
from app.settings import Settings
from app.telemetry import log_event


DEFAULT_SERVICES = [
    ("THERAPY_CONSULT", "Консультація стоматолога-терапевта", 500, 30),
    ("HYGIENE_PRO", "Професійна гігієна порожнини рота", 1400, 60),
    ("SURGERY_EXTRACTION", "Видалення зуба (хірургічний прийом)", 1800, 45),
    ("IMPLANT_CONSULT", "Консультація стоматолога-імплантолога", 700, 40),
]

DEFAULT_SLOTS = [
    ("s_101", "THERAPY_CONSULT", "Коваленко О.В.", "2026-12-10T18:30:00", 0),
    ("s_102", "THERAPY_CONSULT", "Коваленко О.В.", "2026-12-11T10:00:00", 0),
    ("s_103", "HYGIENE_PRO", "Мельник І.С.", "2026-12-10T09:30:00", 0),
    ("s_104", "HYGIENE_PRO", "Мельник І.С.", "2026-12-11T11:00:00", 0),
    ("s_105", "SURGERY_EXTRACTION", "Бондаренко А.М.", "2026-12-10T14:00:00", 0),
    ("s_106", "IMPLANT_CONSULT", "Ткаченко Д.Р.", "2026-12-12T12:00:00", 0),
]


class Storage:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db_path = Path(settings.db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        conn = self._connect()
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS services (
                    service_code TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    price_uah INTEGER NOT NULL,
                    duration_min INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS slots (
                    slot_id TEXT PRIMARY KEY,
                    service_code TEXT NOT NULL,
                    doctor TEXT NOT NULL,
                    start_at TEXT NOT NULL,
                    is_booked INTEGER NOT NULL DEFAULT 0,
                    booked_by_request_id TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS triage_requests (
                    request_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    raw_message TEXT NOT NULL,
                    booked_slot_id TEXT,
                    payload_json TEXT NOT NULL
                )
                """
            )
            slot_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(slots)").fetchall()
            }
            if "booked_by_request_id" not in slot_cols:
                conn.execute("ALTER TABLE slots ADD COLUMN booked_by_request_id TEXT")

            req_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(triage_requests)").fetchall()
            }
            if "booked_slot_id" not in req_cols:
                conn.execute("ALTER TABLE triage_requests ADD COLUMN booked_slot_id TEXT")

            count = conn.execute("SELECT COUNT(*) FROM services").fetchone()[0]
            if count == 0:
                conn.executemany(
                    "INSERT INTO services (service_code, title, price_uah, duration_min) VALUES (?, ?, ?, ?)",
                    DEFAULT_SERVICES,
                )
                conn.executemany(
                    "INSERT INTO slots (slot_id, service_code, doctor, start_at, is_booked) VALUES (?, ?, ?, ?, ?)",
                    DEFAULT_SLOTS,
                )
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def check_health(self) -> bool:
        try:
            conn = self._connect()
            try:
                conn.execute("SELECT 1").fetchone()
            finally:
                conn.close()
            return True
        except Exception:
            return False

    def get_service(self, service_code: str) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT service_code, title, price_uah, duration_min FROM services WHERE service_code = ?",
                (service_code,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_available_slots(
        self,
        service_code: str,
        preferred_date: str | None = None,
        limit: int = 3,
    ) -> list[SlotItem]:
        log_event(
            self.settings,
            layer="storage",
            event="query_available_slots",
            service_code=service_code,
        )
        conn = self._connect()
        try:
            rows = []
            if preferred_date:
                rows = conn.execute(
                    """
                    SELECT slot_id, doctor, start_at
                    FROM slots
                    WHERE service_code = ? AND is_booked = 0 AND start_at LIKE ?
                    ORDER BY start_at ASC
                    LIMIT ?
                    """,
                    (service_code, f"{preferred_date}%", limit),
                ).fetchall()
            if not rows:
                rows = conn.execute(
                    """
                    SELECT slot_id, doctor, start_at
                    FROM slots
                    WHERE service_code = ? AND is_booked = 0
                    ORDER BY start_at ASC
                    LIMIT ?
                    """,
                    (service_code, limit),
                ).fetchall()
            return [
                SlotItem(slot_id=r["slot_id"], doctor=r["doctor"], start_at=r["start_at"])
                for r in rows
            ]
        finally:
            conn.close()

    def save_triage_request(self, response: TriageResponse, raw_message: str) -> None:
        log_event(
            self.settings,
            layer="storage",
            event="save_triage_request",
            status=response.status.value,
        )
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                INSERT INTO triage_requests (request_id, status, raw_message, payload_json)
                VALUES (?, ?, ?, ?)
                """,
                (
                    response.request_id,
                    response.status.value,
                    raw_message,
                    response.model_dump_json(),
                ),
            )
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def confirm_booking(
        self,
        request_id: str,
        slot_id: str,
        final_reply: str,
    ) -> TriageResponse:
        log_event(
            self.settings,
            layer="storage",
            event="confirm_booking",
            target_request_id=request_id,
            slot_id=slot_id,
        )
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            req_row = conn.execute(
                "SELECT status, booked_slot_id, payload_json FROM triage_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            if not req_row:
                conn.execute("ROLLBACK;")
                raise ProviderError(
                    kind="not_found",
                    message="Звернення з таким request_id не знайдено.",
                    retryable=False,
                    status_code=404,
                )

            existing_response = TriageResponse.model_validate_json(req_row["payload_json"])
            if req_row["status"] == RequestStatus.CONFIRMED.value:
                if (
                    req_row["booked_slot_id"] == slot_id
                    and existing_response.draft_reply == final_reply
                ):
                    conn.execute("COMMIT;")
                    return existing_response
                conn.execute("ROLLBACK;")
                raise ProviderError(
                    kind="conflict",
                    message="Запис за цим зверненням уже підтверджено на інший слот або з іншим текстом.",
                    retryable=False,
                    status_code=409,
                )

            slot_row = conn.execute(
                "SELECT slot_id, is_booked FROM slots WHERE slot_id = ?",
                (slot_id,),
            ).fetchone()
            if not slot_row:
                conn.execute("ROLLBACK;")
                raise ProviderError(
                    kind="not_found",
                    message="Обраний слот у розкладі не знайдено.",
                    retryable=False,
                    status_code=404,
                )
            if slot_row["is_booked"] == 1:
                conn.execute("ROLLBACK;")
                raise ProviderError(
                    kind="conflict",
                    message="Обраний слот уже заброньовано іншим пацієнтом.",
                    retryable=False,
                    status_code=409,
                )

            updated = conn.execute(
                "UPDATE slots SET is_booked = 1, booked_by_request_id = ? WHERE slot_id = ? AND is_booked = 0",
                (request_id, slot_id),
            )
            if updated.rowcount == 0:
                conn.execute("ROLLBACK;")
                raise ProviderError(
                    kind="conflict",
                    message="Обраний слот уже заброньовано.",
                    retryable=False,
                    status_code=409,
                )

            existing_response.status = RequestStatus.CONFIRMED
            existing_response.draft_reply = final_reply
            conn.execute(
                "UPDATE triage_requests SET status = ?, booked_slot_id = ?, payload_json = ? WHERE request_id = ?",
                (
                    RequestStatus.CONFIRMED.value,
                    slot_id,
                    existing_response.model_dump_json(),
                    request_id,
                ),
            )
            conn.execute("COMMIT;")
            return existing_response
        except ProviderError:
            raise
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()