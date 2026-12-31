from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.shared.schemas import Money

from .constants import BookingStatus


class BookingCreate(BaseModel):
    unit_id: str
    check_in: date
    check_out: date
    adults: int = Field(default=1, ge=1)
    children: int = Field(default=0, ge=0)
    infants: int = Field(default=0, ge=0)
    # Airbnb: guest can write a message to the host when requesting to book.
    # Sent as the first message in the reservation conversation.
    message: str | None = Field(default=None, max_length=4000)
    # Phase 3 bindable-quote contract. quote_id binds the submission to a
    # server-issued price/terms artifact; client_request_id makes the
    # submission idempotent per guest.
    quote_id: str | None = Field(default=None, max_length=36)
    client_request_id: str | None = Field(default=None, max_length=80)
    client_contract: str | None = Field(default=None, max_length=40)

    @field_validator("check_out")
    @classmethod
    def check_out_after_check_in(cls, v: date, info: Any) -> date:
        check_in = info.data.get("check_in")
        if check_in is not None and v <= check_in:
            raise ValueError("check_out must be after check_in")
        return v


class BookingOfferCreate(BaseModel):
    """Host custom offer inside an inquiry conversation (FD-07)."""

    check_in: date
    check_out: date
    # All-inclusive guest total for the whole stay — the host quotes ONE
    # number; economics are derived server-side by the canonical engine.
    total_price_egp: Money = Field(..., gt=0)
    # Party terms the offer applies to. Nullable for pre-Phase-3 clients;
    # acceptance preserves non-null values instead of hardcoding adults=1.
    adults: int | None = Field(default=None, ge=1)
    children: int | None = Field(default=None, ge=0)
    infants: int | None = Field(default=None, ge=0)
    message: str | None = Field(default=None, max_length=1000)

    @field_validator("check_out")
    @classmethod
    def offer_check_out_after_check_in(cls, v: date, info: Any) -> date:
        check_in = info.data.get("check_in")
        if check_in is not None and v <= check_in:
            raise ValueError("check_out must be after check_in")
        return v


class BookingOfferResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    unit_id: str
    host_id: str
    guest_id: str
    check_in: date
    check_out: date
    total_price_egp: Money
    status: str
    booking_id: str | None = None
    expires_at: datetime
    created_at: datetime
    adults: int | None = None
    children: int | None = None
    infants: int | None = None


class BookingUpdate(BaseModel):
    status: BookingStatus
    reject_reason: str | None = None
    cancel_reason: str | None = None


class BookingCancelRequest(BaseModel):
    reason: str | None = None


class BookingCancellationPreview(BaseModel):
    """Financial consequence of cancelling a booking, computed but not applied.

    Lets the UI show the guest/host what cancelling will actually cost before
    they confirm — the refund amount here is exactly what `cancel_booking`
    will apply if called immediately after.
    """

    booking_id: str
    cancellable: bool
    cancelled_by: str  # "guest" | "host" | "admin" — perspective of the requester
    # Listing's cancellation tier (FLEXIBLE/MODERATE/STRICT) — null if the
    # unit has no listing yet.
    cancellation_policy: str | None = None
    total_paid_egp: Money
    refund_amount_egp: Money
    # Non-refundable guest service fee kept by StayOS on a guest-initiated
    # cancellation (V1 policy §3). Always 0 for host/admin cancellations.
    service_fee_retained_egp: Money = 0
    refund_policy_applied: str
    # Phase 3 terms-snapshot provenance. Legacy bookings without reliable
    # historical evidence are flagged for manual review instead of silently
    # treating current listing terms as historical truth.
    terms_source: str | None = None
    manual_review_required: bool = False


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    unit_id: str
    guest_id: str
    host_id: str | None = None
    status: str
    # Derived from status + dates + checked_in_at/checked_out_at — see
    # services._compute_stay_phase. One of: upcoming, check_in_ready,
    # checked_in, checkout_ready, checked_out, completed, cancelled, rejected.
    stay_phase: str
    check_in: date
    check_out: date
    adults: int
    children: int
    infants: int
    requested_at: datetime
    accepted_at: datetime | None
    rejected_at: datetime | None
    cancelled_at: datetime | None
    cancelled_by: str | None = None
    checked_in_at: datetime | None = None
    checked_out_at: datetime | None = None
    reject_reason: str | None
    cancel_reason: str | None
    created_at: datetime
    updated_at: datetime
    # Guest-facing context so the booking list is meaningful without
    # requiring a separate listing lookup for every row.
    unit_title: str | None = None
    unit_cover_image: str | None = None
    # Host-facing context — populated when the viewer manages the unit.
    permission_scope: str | None = None
    # Guest display identity; only the public display name is exposed.
    guest_name: str | None = None
    # Host-visible guest trust context — populated ONLY when the viewer is
    # an authorized host/co-host/admin for the booking's unit. Always null
    # when the guest views their own booking. No PII is exposed here: just
    # verification status, account age, and review activity.
    guest_kyc_status: str | None = None
    guest_member_since: datetime | None = None
    guest_reviews_count: int | None = None
    # Average rating from host reviews of this guest (Airbnb shows this
    # to hosts as a guest trust signal). None when the guest has no
    # host-written reviews or the viewer is not an authorized host.
    guest_average_rating: float | None = None
    # Phase 3 provenance — populated for new bookings; null for legacy rows.
    quote_id: str | None = None
    client_request_id: str | None = None
    terms_source: str | None = None


class StayHostInfo(BaseModel):
    name: str | None
    # Contact detail — only populated once pre-arrival info is eligible for
    # release (see services._arrival_info_eligible); null before that.
    phone: str | None = None
    # Host identity-verification status — a trust signal the guest can see
    # about the person hosting them, equivalent to Airbnb's "Identity
    # verified" indicator. Only the status string is exposed, never the
    # underlying KYC documents or internal metadata.
    kyc_status: str | None = None
    # Languages the host speaks — a trust signal Airbnb shows on the trip
    # detail so the guest knows what languages they can communicate in.
    languages: list[str] = []


class StayArrivalInfo(BaseModel):
    """Time-gated arrival/access information.

    `eligible` tells the client whether this booking has crossed the
    pre-arrival release threshold. When false, `check_in_instructions` is
    always null — the field is never populated early regardless of what the
    client requests.
    """

    eligible: bool
    check_in_instructions: str | None = None
    default_check_in_time: str
    default_check_out_time: str


class StayPropertyInfo(BaseModel):
    unit_id: str
    title: str | None
    cover_image: str | None
    address: str | None
    lat: float | None
    lng: float | None
    house_rules: str | None
    cancellation_policy: str | None


class StayInfoResponse(BaseModel):
    """Aggregated Trip/Stay detail for a single booking — the backing data
    for the Mobile Trip detail screen. Not a duplicate of BookingResponse:
    this adds property/host/arrival information and review eligibility that
    the plain booking record doesn't carry.
    """

    booking: BookingResponse
    property: StayPropertyInfo
    host: StayHostInfo
    arrival: StayArrivalInfo
    review_eligible: bool
    # True when the stay is finished but the 14-day review window has
    # expired (Airbnb allows reviews only within 14 days of checkout).
    # Lets the frontend show an explanatory message instead of just
    # hiding the review form.
    review_window_expired: bool = False


class BookingTimelineEvent(BaseModel):
    """One entry in the admin operational timeline for a booking."""

    id: str
    event_type: str
    occurred_at: datetime
    actor_id: str | None = None
    actor_name: str | None = None
    actor_role: str | None = None
    aggregate_type: str | None = None
    detail: dict[str, Any] = {}


class BookingTimelineResponse(BaseModel):
    booking_id: str
    events: list[BookingTimelineEvent]
