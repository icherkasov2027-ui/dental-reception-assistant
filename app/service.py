from app.models import (
    ConfirmRequestInput,
    PricingAndSlots,
    RequestStatus,
    ServiceCode,
    TriageDetails,
    TriageRequestInput,
    TriageResponse,
)
from app.orchestration import TriageOrchestrator
from app.settings import Settings
from app.storage import Storage
from app.telemetry import get_request_id, log_event


class TriageService:
    def __init__(
        self,
        settings: Settings,
        storage: Storage,
        orchestrator: TriageOrchestrator,
    ) -> None:
        self.settings = settings
        self.storage = storage
        self.orchestrator = orchestrator

    def process_triage(self, payload: TriageRequestInput) -> TriageResponse:
        log_event(self.settings, layer="service", event="process_triage_start")
        extraction, provider_kind, sources = self.orchestrator.run_triage(
            message=payload.message,
            preferred_date=payload.preferred_date,
        )

        service_info = self.storage.get_service(extraction.service_code.value)
        if extraction.service_code == ServiceCode.UNSUPPORTED or not service_info:
            service_title = "Послуга поза профілем клініки"
            pricing_and_slots = PricingAndSlots(
                estimated_price_uah=0,
                duration_min=0,
                available_slots=[],
            )
        else:
            service_title = service_info["title"]
            slots = self.storage.get_available_slots(
                service_code=extraction.service_code.value,
                preferred_date=payload.preferred_date,
                limit=3,
            )
            pricing_and_slots = PricingAndSlots(
                estimated_price_uah=service_info["price_uah"],
                duration_min=service_info["duration_min"],
                available_slots=slots,
            )

        response = TriageResponse(
            request_id=get_request_id(),
            status=RequestStatus.AWAITING_CONFIRMATION,
            provider_kind=provider_kind,
            triage=TriageDetails(
                service_code=extraction.service_code,
                service_title=service_title,
                urgency=extraction.urgency,
                preferred_time_text=extraction.preferred_time_text,
                needs_clarification=extraction.needs_clarification,
                missing_info=extraction.missing_info,
            ),
            pricing_and_slots=pricing_and_slots,
            draft_reply=extraction.draft_reply,
            sources=sources,
        )

        self.storage.save_triage_request(response, payload.message)
        log_event(self.settings, layer="service", event="process_triage_done")
        return response

    def confirm_triage(
        self,
        request_id: str,
        payload: ConfirmRequestInput,
    ) -> TriageResponse:
        log_event(
            self.settings,
            layer="service",
            event="confirm_triage_start",
            target_request_id=request_id,
        )
        updated = self.storage.confirm_booking(
            request_id=request_id,
            slot_id=payload.slot_id,
            final_reply=payload.final_reply,
        )
        log_event(
            self.settings,
            layer="service",
            event="confirm_triage_done",
            target_request_id=request_id,
        )
        return updated