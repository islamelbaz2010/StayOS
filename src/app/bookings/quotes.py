"""Server-authoritative bindable quotes (Phase 3 decision A).

A quote is a short-lived pricing/terms authorization artifact — never an
inventory hold. Booking submission consumes it atomically under the unit
lock; pricing or terms drift requires a fresh quote and explicit consent.
"""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

from app.auth.models import User
from app.config import settings
from app.listings import repository as listings_repository
from app.listings.constants import UnitStatus
from app.listings.models import Unit, UnitListing
from app.operations.metrics import collector
from app.payments import services as payment_services
from app.payments.schemas import BindableQuoteCreate, BindableQuoteResponse
from app.shared.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    QuoteTermsChangedError,
    QuoteUnavailableError,
    ValidationError,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Booking, BookingQuote
from .schemas import BookingCreate
from .terms import build_terms_payload, fingerprint_payload

QUOTE_TTL = timedelta(minutes=15)
QUOTE_STATUSES = {
    "ISSUED",
    "CONSUMED",
    "EXPIRED",
    "INVALIDATED",
    "SUPERSEDED",
    "VOIDED",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _money_str(value) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


def _canonical(value: Any) -> Any:
    if isinstance(value, Decimal):
        return _money_str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    return value


def _fingerprint(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(_canonical(payload), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _effective_status(quote: BookingQuote, now: datetime | None = None) -> str:
    now = now or _now()
    if quote.status == "ISSUED" and quote.expires_at <= now:
        return "EXPIRED"
    return quote.status


def _to_response(quote: BookingQuote) -> BindableQuoteResponse:
    pricing = quote.pricing_payload or {}
    status = _effective_status(quote)
    return BindableQuoteResponse(
        id=quote.id,
        unit_id=quote.unit_id,
        check_in=quote.check_in.isoformat(),
        check_out=quote.check_out.isoformat(),
        adults=quote.adults,
        children=quote.children,
        infants=quote.infants,
        currency=quote.currency,
        status=status,
        issued_at=quote.issued_at,
        expires_at=quote.expires_at,
        consumed_at=quote.consumed_at,
        consumed_by_booking_id=quote.consumed_by_booking_id,
        pricing_fingerprint=quote.pricing_fingerprint,
        terms_fingerprint=quote.terms_fingerprint,
        accommodation_egp=pricing.get("accommodation_egp", 0),
        cleaning_fee_egp=pricing.get("cleaning_fee_egp", 0),
        vat_egp=pricing.get("vat_egp", 0),
        total_egp=pricing.get("total_egp", 0),
    )


async def _fetch_quote_for_update(session: AsyncSession, quote_id: str) -> BookingQuote:
    result = await session.execute(
        select(BookingQuote).where(BookingQuote.id == quote_id).with_for_update()
    )
    quote = result.scalar_one_or_none()
    if quote is None:
        raise NotFoundError("Quote not found")
    return quote


async def get_bindable_quote(
    session: AsyncSession, user: User, quote_id: str
) -> BindableQuoteResponse:
    result = await session.execute(select(BookingQuote).where(BookingQuote.id == quote_id))
    quote = result.scalar_one_or_none()
    if quote is None or quote.guest_id != user.id:
        raise NotFoundError("Quote not found")
    return _to_response(quote)


async def create_bindable_quote(
    session: AsyncSession, user: User, request: BindableQuoteCreate
) -> BindableQuoteResponse:
    if request.check_out <= request.check_in:
        raise ValidationError("check_out must be after check_in")
    if request.check_in < datetime.now(UTC).date():
        raise ValidationError("check_in cannot be in the past")
    currency = request.currency.upper()
    if currency != "EGP":
        raise ValidationError("Only EGP bindable quotes are supported")
    unit = await listings_repository.get_unit_with_listing(session, request.unit_id)
    if unit is None or unit.listing is None:
        raise NotFoundError("Unit not found")
    if unit.status != UnitStatus.LISTED:
        raise ValidationError("Unit is not available for booking")
    if unit.host_id == user.id:
        raise ValidationError("You cannot book your own listing")

    listing = unit.listing
    nights = (request.check_out - request.check_in).days
    if nights < listing.min_nights or nights > listing.max_nights:
        raise ValidationError(
            f"Stay must be between {listing.min_nights} and {listing.max_nights} nights"
        )
    if request.adults + request.children > unit.max_guests:
        raise ValidationError(
            f"This unit accommodates a maximum of {unit.max_guests} guests"
        )

    internal = await payment_services.compute_booking_quote(
        session,
        request.unit_id,
        request.check_in.isoformat(),
        request.check_out.isoformat(),
        listing,
        nights,
    )
    pricing_payload = internal.model_dump(mode="json")
    terms_payload = build_terms_payload(unit, listing, request)
    pricing_fingerprint = _fingerprint(pricing_payload)
    terms_fingerprint = fingerprint_payload(terms_payload)
    now = _now()

    # Narrow supersession: only this guest's ISSUED quotes for the exact
    # same unit/dates/party/currency are replaced. Unrelated quotes survive.
    existing = await session.execute(
        select(BookingQuote).where(
            BookingQuote.guest_id == user.id,
            BookingQuote.unit_id == request.unit_id,
            BookingQuote.check_in == request.check_in,
            BookingQuote.check_out == request.check_out,
            BookingQuote.adults == request.adults,
            BookingQuote.children == request.children,
            BookingQuote.infants == request.infants,
            BookingQuote.currency == currency,
            BookingQuote.status == "ISSUED",
        )
    )
    for old in existing.scalars().all():
        old.status = "SUPERSEDED"
        old.invalidation_reason = "superseded_by_new_quote"
        session.add(old)

    quote = BookingQuote(
        id=str(uuid4()),
        guest_id=user.id,
        unit_id=request.unit_id,
        check_in=request.check_in,
        check_out=request.check_out,
        adults=request.adults,
        children=request.children,
        infants=request.infants,
        currency=currency,
        status="ISSUED",
        issued_at=now,
        expires_at=now + QUOTE_TTL,
        pricing_fingerprint=pricing_fingerprint,
        terms_fingerprint=terms_fingerprint,
        pricing_payload=pricing_payload,
        terms_payload=terms_payload,
    )
    session.add(quote)
    await session.flush()
    collector.record_quote_event("issued")
    return _to_response(quote)


async def _recompute_fingerprints(
    session: AsyncSession,
    unit: Unit,
    listing: UnitListing,
    request: BookingCreate,
) -> tuple[str, str, dict[str, Any]]:
    nights = (request.check_out - request.check_in).days
    internal = await payment_services.compute_booking_quote(
        session,
        request.unit_id,
        request.check_in.isoformat(),
        request.check_out.isoformat(),
        listing,
        nights,
    )
    pricing_payload = internal.model_dump(mode="json")
    terms_payload = build_terms_payload(unit, listing, request)
    return _fingerprint(pricing_payload), fingerprint_payload(terms_payload), pricing_payload


async def prepare_quote_for_booking(
    session: AsyncSession,
    user: User,
    request: BookingCreate,
    unit: Unit,
    listing: UnitListing,
) -> tuple[BookingQuote, dict[str, Any], dict[str, Any]] | None:
    """Validate and lock a bindable quote for consumption.

    Returns (quote, pricing_payload, terms_payload) when the request is
    quote-bound, or None for legacy unbound submissions. Raises typed
    conflicts for every invalid consumption path; never falls back to live
    repricing.
    """
    if request.quote_id is None:
        return None
    if not settings.BINDABLE_QUOTES_ENABLED:
        raise QuoteUnavailableError("Bindable quotes are not enabled")

    quote = await _fetch_quote_for_update(session, request.quote_id)
    if quote.guest_id != user.id:
        raise AuthorizationError("Quote does not belong to you")

    now = _now()
    status = _effective_status(quote, now)
    if status != "ISSUED":
        if status == "CONSUMED":
            code = "QUOTE_ALREADY_CONSUMED"
        elif status == "EXPIRED":
            code = "QUOTE_EXPIRED"
        else:
            code = "QUOTE_UNAVAILABLE"
        raise QuoteUnavailableError(f"Quote is {status.lower()}", code=code)

    scope = (
        quote.unit_id == request.unit_id
        and quote.check_in == request.check_in
        and quote.check_out == request.check_out
        and quote.adults == request.adults
        and quote.children == request.children
        and quote.infants == request.infants
        and quote.currency == "EGP"
    )
    if not scope:
        raise ConflictError("Quote scope does not match booking request", code="QUOTE_SCOPE_MISMATCH")

    pricing_fp, terms_fp, pricing_payload = await _recompute_fingerprints(
        session, unit, listing, request
    )
    if pricing_fp != quote.pricing_fingerprint:
        raise ConflictError(
            "Pricing changed; a new quote and explicit consent are required",
            code="QUOTE_PRICE_CHANGED",
        )
    if terms_fp != quote.terms_fingerprint:
        raise QuoteTermsChangedError("Booking terms changed; a new quote is required")

    return quote, quote.pricing_payload or pricing_payload, quote.terms_payload or {}


async def consume_quote_for_booking(
    session: AsyncSession,
    quote: BookingQuote,
    booking_id: str,
) -> None:
    quote.status = "CONSUMED"
    quote.consumed_at = _now()
    quote.consumed_by_booking_id = booking_id
    session.add(quote)
    await session.flush()
    collector.record_quote_event("consumed")


async def expire_quote(session: AsyncSession, quote: BookingQuote) -> None:
    quote.status = "EXPIRED"
    session.add(quote)
    await session.flush()


async def legacy_quote_cutoff_reached(session: AsyncSession) -> bool:
    """Measurable adoption cutoff for the temporary unbound-submission path.

    Activation is intentionally not date-based: the cutoff opens only when
    quote-bound submissions reach the configured share of booking attempts
    inside the rolling adoption window.
    """
    if not settings.QUOTE_ADOPTION_CUTOFF_ENABLED:
        return False
    since = datetime.now(UTC) - timedelta(days=settings.QUOTE_ADOPTION_WINDOW_DAYS)
    total_result = await session.execute(
        select(func.count(Booking.id)).where(Booking.created_at >= since)
    )
    total = int(total_result.scalar_one() or 0)
    if total == 0:
        return False
    bound_result = await session.execute(
        select(func.count(Booking.id)).where(
            Booking.created_at >= since,
            Booking.quote_id.is_not(None),
        )
    )
    bound = int(bound_result.scalar_one() or 0)
    return (bound / total * 100) >= settings.QUOTE_REQUIRED_MIN_ADOPTION_PCT
