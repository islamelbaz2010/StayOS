"""Immutable booking-terms snapshots and amendments (Phase 3 decision E).

These records are technical evidence of the terms applicable at a booking
event. They are not legal-acceptance proof; acceptance_evidence only records
that the acting party submitted through a technical channel.
"""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from app.config import settings
from app.finance import commercial
from app.listings.models import Unit, UnitListing

from .models import BookingTermsAmendment, BookingTermsSnapshot

TERMS_CANONICALIZATION_VERSION = "terms-v1"
COMMERCIAL_MODEL_VERSION = "model-b-v1"


def _canonical(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value.quantize(Decimal("0.01")))
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    return value


def fingerprint_payload(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            _canonical(payload), sort_keys=True, separators=(",", ":"), default=str
        ).encode()
    ).hexdigest()


def _json_safe(value: Any) -> Any:
    """JSONB-safe copy that keeps money exact as decimal strings."""
    if isinstance(value, Decimal):
        return str(value.quantize(Decimal("0.01")))
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def _listing_terms(listing: UnitListing | None) -> dict[str, Any]:
    if listing is None:
        return {}
    return {
        "cancellation_policy": getattr(listing, "cancellation_policy", None),
        "check_in_time": getattr(listing, "check_in_time", None),
        "check_out_time": getattr(listing, "check_out_time", None),
        "house_rules": getattr(listing, "house_rules", None),
        "policies": getattr(listing, "policies", None),
        "check_in_instructions": getattr(listing, "check_in_instructions", None),
        "min_nights": getattr(listing, "min_nights", None),
        "max_nights": getattr(listing, "max_nights", None),
        "instant_book": bool(getattr(listing, "instant_book", False)),
    }


def build_terms_payload(
    unit: Unit,
    listing: UnitListing | None,
    scope: Any,
    *,
    source: str = "booking_request",
    quote_id: str | None = None,
    offer_id: str | None = None,
) -> dict[str, Any]:
    """Canonical terms payload for quote fingerprints and snapshots."""
    return {
        "schema": "booking_terms_v1",
        "source": source,
        "quote_id": quote_id,
        "offer_id": offer_id,
        "unit_id": unit.id,
        "check_in": scope.check_in.isoformat(),
        "check_out": scope.check_out.isoformat(),
        "adults": getattr(scope, "adults", 1),
        "children": getattr(scope, "children", 0),
        "infants": getattr(scope, "infants", 0),
        "currency": "EGP",
        **_listing_terms(listing),
        "commercial_model_version": COMMERCIAL_MODEL_VERSION,
        "pricing_model": {
            "platform_total_share_pct": settings.PLATFORM_TOTAL_SHARE_PCT,
            "host_side_share_pct": settings.HOST_SIDE_SHARE_PCT,
            "guest_side_share_pct": settings.GUEST_SIDE_SHARE_PCT,
            "vat_rate_pct": settings.VAT_RATE_PCT,
        },
    }


def financial_outputs_from_pricing(pricing_payload: dict[str, Any]) -> dict[str, Any]:
    accommodation = commercial.money(pricing_payload.get("accommodation_egp", 0))
    cleaning = commercial.money(pricing_payload.get("cleaning_fee_egp", 0))
    return {
        "amount_egp": commercial.money(pricing_payload.get("total_egp", 0)),
        "accommodation_amount_egp": accommodation + cleaning,
        "cleaning_fee_egp": cleaning,
        "vat_egp": commercial.money(pricing_payload.get("vat_egp", 0)),
        "guest_service_fee_egp": commercial.money(0),
        "nights": int(pricing_payload.get("nights", 1)),
        "currency": "EGP",
    }


def financial_outputs_from_offer(total_price_egp) -> dict[str, Any]:
    amount = commercial.money(total_price_egp)
    _, vat_egp, host_payable = commercial.decompose_all_in_total(amount)
    return {
        "amount_egp": amount,
        "accommodation_amount_egp": host_payable,
        "cleaning_fee_egp": commercial.money(0),
        "vat_egp": vat_egp,
        "guest_service_fee_egp": commercial.money(0),
        "nights": None,
        "currency": "EGP",
    }


async def capture_booking_terms(
    session,
    *,
    booking_id: str,
    unit: Unit,
    listing: UnitListing | None,
    scope: Any,
    source: str,
    actor_id: str | None,
    capture_event: str = "booking_created",
    quote_id: str | None = None,
    offer_id: str | None = None,
    pricing_payload: dict[str, Any] | None = None,
    offer_total_egp=None,
    client_request_id: str | None = None,
) -> BookingTermsSnapshot:
    terms_payload = build_terms_payload(
        unit, listing, scope, source=source, quote_id=quote_id, offer_id=offer_id
    )
    if offer_total_egp is not None:
        financial_outputs = financial_outputs_from_offer(offer_total_egp)
        financial_inputs = {"offer_total_egp": commercial.money(offer_total_egp)}
    else:
        financial_outputs = financial_outputs_from_pricing(pricing_payload or {})
        financial_inputs = pricing_payload or {}

    snapshot = BookingTermsSnapshot(
        id=str(uuid4()),
        booking_id=booking_id,
        quote_id=quote_id,
        offer_id=offer_id,
        version=1,
        capture_event=capture_event,
        captured_by=actor_id,
        terms_hash=fingerprint_payload(terms_payload),
        canonicalization_version=TERMS_CANONICALIZATION_VERSION,
        terms_payload=_json_safe(terms_payload),
        financial_inputs=_json_safe(financial_inputs),
        financial_outputs=_json_safe(financial_outputs),
        acceptance_evidence=_json_safe(
            {
                "evidence_type": "technical_submission",
                "legal_acceptance": "undetermined_pending_legal_review",
                "actor_id": actor_id,
                "client_request_id": client_request_id,
                "quote_id": quote_id,
                "offer_id": offer_id,
                "captured_at": datetime.now(UTC).isoformat(),
            }
        ),
        commercial_model_version=COMMERCIAL_MODEL_VERSION,
    )
    session.add(snapshot)
    await session.flush()
    return snapshot


async def create_terms_amendment(
    session,
    *,
    booking_id: str,
    prior_snapshot: BookingTermsSnapshot,
    new_snapshot: BookingTermsSnapshot,
    changed_fields: list[str],
    actor_id: str | None,
    actor_role: str | None,
    reason: str,
    effective_at: datetime,
    acceptance_evidence: dict[str, Any] | None = None,
) -> BookingTermsAmendment:
    amendment = BookingTermsAmendment(
        id=str(uuid4()),
        booking_id=booking_id,
        prior_snapshot_id=prior_snapshot.id,
        new_snapshot_id=new_snapshot.id,
        changed_fields=changed_fields,
        actor_id=actor_id,
        actor_role=actor_role,
        reason=reason,
        effective_at=effective_at,
        acceptance_evidence=acceptance_evidence,
    )
    session.add(amendment)
    await session.flush()
    return amendment


async def get_current_snapshot(session, snapshot_id: str | None):
    if not snapshot_id:
        return None
    from sqlalchemy import select

    result = await session.execute(
        select(BookingTermsSnapshot).where(BookingTermsSnapshot.id == snapshot_id)
    )
    return result.scalar_one_or_none()
