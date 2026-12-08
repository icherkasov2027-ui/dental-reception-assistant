from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class ServiceCode(str, Enum):
    THERAPY_CONSULT = "THERAPY_CONSULT"
    HYGIENE_PRO = "HYGIENE_PRO"
    SURGERY_EXTRACTION = "SURGERY_EXTRACTION"
    IMPLANT_CONSULT = "IMPLANT_CONSULT"
    UNSUPPORTED = "UNSUPPORTED"


class UrgencyLevel(str, Enum):
    ROUTINE = "routine"
    URGENT = "urgent"


class RequestStatus(str, Enum):
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    CONFIRMED = "confirmed"


class TriageRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=5, max_length=1500)
    preferred_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class ConfirmRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot_id: str = Field(min_length=1, max_length=64)
    final_reply: str = Field(min_length=5, max_length=2000)


class TriageExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_code: ServiceCode
    urgency: UrgencyLevel
    preferred_time_text: str | None
    needs_clarification: bool
    missing_info: list[str]
    draft_reply: str = Field(min_length=1)


class SlotItem(BaseModel):
    slot_id: str
    doctor: str
    start_at: str


class PricingAndSlots(BaseModel):
    estimated_price_uah: int
    duration_min: int
    available_slots: list[SlotItem]


class TriageDetails(BaseModel):
    service_code: ServiceCode
    service_title: str
    urgency: UrgencyLevel
    preferred_time_text: str | None
    needs_clarification: bool
    missing_info: list[str]


class SourceItem(BaseModel):
    doc_id: str
    title: str
    snippet: str


class TriageResponse(BaseModel):
    request_id: str
    status: RequestStatus
    provider_kind: Literal["mock", "main", "fallback", "cache", "recorded"]
    triage: TriageDetails
    pricing_and_slots: PricingAndSlots
    draft_reply: str
    sources: list[SourceItem]


class ErrorDetail(BaseModel):
    kind: str
    message: str
    retryable: bool
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class ProviderMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ProviderRequest(BaseModel):
    messages: list[ProviderMessage]
    model: str
    temperature: float = 0.0
    max_tokens: int = 512
    response_schema: dict[str, Any]
    request_id: str


class ProviderResponse(BaseModel):
    content: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    provider: str
    model: str
    mode: str
    storage: Literal["ok", "error"]
    extra: dict[str, str]
    uptime_s: int