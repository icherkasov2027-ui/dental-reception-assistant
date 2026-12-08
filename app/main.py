import time
from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from app.gateway import LLMGateway
from app.models import (
    ConfirmRequestInput,
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    TriageRequestInput,
    TriageResponse,
)
from app.orchestration import TriageOrchestrator
from app.providers.base import ProviderError
from app.rag import ClinicKnowledgeBase
from app.service import TriageService
from app.settings import Settings, get_settings
from app.storage import Storage
from app.telemetry import get_request_id, log_event, set_request_id


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or get_settings()
    start_time = time.monotonic()

    storage = Storage(settings)
    gateway = LLMGateway(settings)
    kb = ClinicKnowledgeBase(settings.kb_dir)
    orchestrator = TriageOrchestrator(settings, gateway, kb=kb)
    triage_service = TriageService(settings, storage, orchestrator)

    application = FastAPI(
        title="Dental Reception Assistant",
        version=settings.app_version,
    )

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        req_id = incoming_id or f"req_{uuid4().hex[:12]}"
        set_request_id(req_id)
        log_event(
            settings,
            layer="controller",
            event="http_request_in",
            method=request.method,
            path=request.url.path,
        )
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        log_event(
            settings,
            layer="controller",
            event="http_request_out",
            status_code=response.status_code,
        )
        return response

    @application.exception_handler(ProviderError)
    async def provider_error_handler(request: Request, exc: ProviderError):
        payload = ErrorResponse(
            error=ErrorDetail(
                kind=exc.kind,
                message=exc.message,
                retryable=exc.retryable,
                request_id=get_request_id(),
            )
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        payload = ErrorResponse(
            error=ErrorDetail(
                kind="validation_error",
                message="Некоректні вхідні дані запиту.",
                retryable=False,
                request_id=get_request_id(),
            )
        )
        return JSONResponse(status_code=422, content=payload.model_dump())

    @application.get("/", include_in_schema=False)
    def index():
        return FileResponse("app/static/index.html")

    @application.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        storage_ok = storage.check_health()
        return HealthResponse(
            status="ok" if storage_ok else "degraded",
            version=settings.app_version,
            provider=settings.llm_provider,
            model=settings.llm_model,
            mode=settings.llm_provider,
            storage="ok" if storage_ok else "error",
            extra={"rag": "ready" if kb.ready else "not_loaded"},
            uptime_s=int(time.monotonic() - start_time),
        )

    @application.post("/api/triage", response_model=TriageResponse)
    def create_triage(body: TriageRequestInput) -> TriageResponse:
        return triage_service.process_triage(body)

    @application.post("/api/triage/{request_id}/confirm", response_model=TriageResponse)
    def confirm_triage(request_id: str, body: ConfirmRequestInput) -> TriageResponse:
        return triage_service.confirm_triage(request_id, body)

    return application


app = create_app()