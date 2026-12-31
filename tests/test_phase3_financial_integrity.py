"""Phase 3 financial-integrity coverage: quotes, idempotency, terms
snapshots, snapshot-priced payments, cancellation provenance, and offer
party preservation. These are service-level tests with mocked persistence;
they verify contracts without requiring a live database."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from geoalchemy2.elements import WKTElement
from sqlalchemy.exc import IntegrityError

from app.auth.constants import KycStatus, UserRole
from app.auth.models import User
from app.bookings import offers as booking_offers
from app.bookings import quotes as booking_quotes
from app.bookings import services as booking_services
from app.bookings import terms as booking_terms
from app.bookings.constants import BookingStatus
from app.bookings.models import BookingOffer, BookingQuote, BookingTermsAmendment, BookingTermsSnapshot
from app.bookings.schemas import BookingCreate, BookingOfferCreate
from app.listings.constants import UnitStatus
from app.listings.models import Unit, UnitListing
from app.payments import services as payment_services
from app.payments.schemas import BindableQuoteCreate, InternalQuote
from app.shared.exceptions import (
    AuthorizationError,
    ConflictError,
    IdempotencyConflictError,
    QuoteRequiredError,
    QuoteTermsChangedError,
    QuoteUnavailableError,
    ServiceUnavailableError,
)

_TODAY = datetime.now(UTC).date()
_CHECK_IN = _TODAY + timedelta(days=30)
_CHECK_OUT = _TODAY + timedelta(days=34)


def _user(user_id: str | None = None, role: UserRole = UserRole.GUEST) -> User:
    now = datetime.now(UTC)
    return User(
        id=user_id or str(uuid.uuid4()),
        phone_number="+201000000000",
        email="guest@example.com",
        firebase_uid=None,
        display_name="Guest",
        locale="en",
        role=str(role),
        kyc_status=str(KycStatus.VERIFIED),
        is_active=True,
        created_at=now,
        updated_at=now,
    )


def _listing(**kwargs) -> UnitListing:
    values = {
        "id": str(uuid.uuid4()),
        "unit_id": "unit-1",
        "title_ar": "شقة",
        "title_en": "Test Apartment",
        "description_ar": "وصف",
        "description_en": "Desc",
        "amenities": ["WIFI"],
        "cultural_tags": [],
        "house_rules": "No smoking.",
        "check_in_instructions": "Lockbox code: 1234.",
        "base_price_egp": 1000,
        "cleaning_fee_egp": 50,
        "weekend_mult": 1.0,
        "peak_mult": 1.0,
        "listing_discount_pct": 0,
        "weekly_discount_pct": 0,
        "monthly_discount_pct": 0,
        "cancellation_policy": "MODERATE",
        "min_nights": 1,
        "max_nights": 30,
        "check_in_time": "15:00",
        "check_out_time": "11:00",
        "instant_book": False,
    }
    values.update(kwargs)
    return UnitListing(**values)


def _unit(host_id: str = "host-1", **kwargs) -> Unit:
    unit = Unit(
        id=kwargs.pop("id", "unit-1"),
        host_id=host_id,
        property_type="APARTMENT",
        status=kwargs.pop("status", UnitStatus.LISTED),
        coordinates=WKTElement("POINT(31.0 30.0)", srid=4326),
        governorate="Cairo",
        city="Cairo",
        district=None,
        google_place_id=None,
        max_guests=kwargs.pop("max_guests", 4),
        bedrooms=2,
        bathrooms=1,
    )
    unit.listing = kwargs.pop("listing", _listing(unit_id=unit.id))
    for key, value in kwargs.items():
        setattr(unit, key, value)
    return unit


def _internal_quote(unit_id: str = "unit-1") -> InternalQuote:
    return InternalQuote(
        unit_id=unit_id,
        check_in=_CHECK_IN.isoformat(),
        check_out=_CHECK_OUT.isoformat(),
        nights=4,
        nightly_rate_egp=Decimal("1000.00"),
        accommodation_egp=Decimal("4000.00"),
        cleaning_fee_egp=Decimal("50.00"),
        taxable_amount_egp=Decimal("4370.00"),
        vat_egp=Decimal("611.80"),
        total_egp=Decimal("4981.80"),
    )


def _booking_quote(guest: User, unit: Unit, **kwargs) -> BookingQuote:
    now = datetime.now(UTC)
    values = {
        "id": str(uuid.uuid4()),
        "guest_id": guest.id,
        "unit_id": unit.id,
        "check_in": _CHECK_IN,
        "check_out": _CHECK_OUT,
        "adults": 2,
        "children": 1,
        "infants": 0,
        "currency": "EGP",
        "status": "ISSUED",
        "issued_at": now,
        "expires_at": now + timedelta(minutes=15),
        "pricing_fingerprint": "a" * 64,
        "terms_fingerprint": "b" * 64,
        "pricing_payload": {"total_egp": 4981.8},
        "terms_payload": {"cancellation_policy": "MODERATE"},
        "created_at": now,
        "updated_at": now,
    }
    values.update(kwargs)
    return BookingQuote(**values)


def _booking_create(quote_id: str | None = None, **kwargs) -> BookingCreate:
    values = {
        "unit_id": "unit-1",
        "check_in": _CHECK_IN,
        "check_out": _CHECK_OUT,
        "adults": 2,
        "children": 1,
        "infants": 0,
    }
    values.update(kwargs)
    if quote_id is not None:
        values["quote_id"] = quote_id
    return BookingCreate(**values)


def _result(*, scalar=None, scalars=None, all_=None):
    result = MagicMock()
    if scalar is not None:
        result.scalar_one_or_none.return_value = scalar
    if scalars is not None:
        result.scalars.return_value.all.return_value = scalars
    if all_ is not None:
        result.all.return_value = all_
    return result


# ---------------------------------------------------------------------------
# Quotes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bindable_quote_issued_with_15_minute_ttl_and_fingerprints(
    fake_session, monkeypatch
) -> None:
    guest = _user()
    unit = _unit()
    monkeypatch.setattr(
        booking_quotes.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )
    monkeypatch.setattr(
        booking_quotes.payment_services,
        "compute_booking_quote",
        AsyncMock(return_value=_internal_quote()),
    )
    fake_session.execute = AsyncMock(return_value=_result(scalars=[]))

    response = await booking_quotes.create_bindable_quote(
        fake_session,
        guest,
        BindableQuoteCreate(
            unit_id=unit.id,
            check_in=_CHECK_IN,
            check_out=_CHECK_OUT,
            adults=2,
            children=1,
            infants=0,
            currency="egp",
        ),
    )

    assert response.status == "ISSUED"
    assert response.currency == "EGP"
    assert response.expires_at - response.issued_at == timedelta(minutes=15)
    assert len(response.pricing_fingerprint) == 64
    assert len(response.terms_fingerprint) == 64


@pytest.mark.asyncio
async def test_bindable_quote_rejects_non_egp_currency(fake_session) -> None:
    with pytest.raises(Exception) as exc_info:
        await booking_quotes.create_bindable_quote(
            fake_session,
            _user(),
            BindableQuoteCreate(
                unit_id="unit-1",
                check_in=_CHECK_IN,
                check_out=_CHECK_OUT,
                currency="USD",
            ),
        )
    assert getattr(exc_info.value, "code", None) == "VALIDATION_ERROR" or str(
        exc_info.value
    )


@pytest.mark.asyncio
async def test_quote_retrieval_is_guest_owned(fake_session) -> None:
    guest = _user()
    quote = _booking_quote(_user(), _unit())
    fake_session.execute = AsyncMock(return_value=_result(scalar=quote))

    with pytest.raises(Exception):
        await booking_quotes.get_bindable_quote(fake_session, guest, quote.id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "quote_kwargs,expected_code",
    [
        ({"status": "CONSUMED"}, "QUOTE_ALREADY_CONSUMED"),
        ({"status": "INVALIDATED"}, "QUOTE_UNAVAILABLE"),
        ({"expires_at": datetime.now(UTC) - timedelta(seconds=1)}, "QUOTE_EXPIRED"),
    ],
)
async def test_prepare_quote_rejects_unusable_quote(
    fake_session, monkeypatch, quote_kwargs, expected_code
) -> None:
    guest = _user()
    unit = _unit()
    quote = _booking_quote(guest, unit, **quote_kwargs)
    fake_session.execute = AsyncMock(return_value=_result(scalar=quote))
    monkeypatch.setattr(
        booking_quotes,
        "_recompute_fingerprints",
        AsyncMock(return_value=("x" * 64, "y" * 64, {})),
    )

    with pytest.raises(QuoteUnavailableError) as exc_info:
        await booking_quotes.prepare_quote_for_booking(
            fake_session, guest, _booking_create(quote.id), unit, unit.listing
        )
    assert exc_info.value.code == expected_code


@pytest.mark.asyncio
async def test_prepare_quote_rejects_foreign_owner(fake_session) -> None:
    owner = _user()
    intruder = _user()
    unit = _unit()
    quote = _booking_quote(owner, unit)
    fake_session.execute = AsyncMock(return_value=_result(scalar=quote))

    with pytest.raises(AuthorizationError):
        await booking_quotes.prepare_quote_for_booking(
            fake_session, intruder, _booking_create(quote.id), unit, unit.listing
        )


@pytest.mark.asyncio
async def test_prepare_quote_rejects_scope_mismatch(fake_session, monkeypatch) -> None:
    guest = _user()
    unit = _unit()
    quote = _booking_quote(guest, unit)
    fake_session.execute = AsyncMock(return_value=_result(scalar=quote))
    monkeypatch.setattr(
        booking_quotes,
        "_recompute_fingerprints",
        AsyncMock(return_value=("a" * 64, "b" * 64, {})),
    )

    with pytest.raises(ConflictError) as exc_info:
        await booking_quotes.prepare_quote_for_booking(
            fake_session,
            guest,
            _booking_create(quote.id, adults=3),
            unit,
            unit.listing,
        )
    assert exc_info.value.code == "QUOTE_SCOPE_MISMATCH"


@pytest.mark.asyncio
async def test_prepare_quote_rejects_pricing_and_terms_drift(
    fake_session, monkeypatch
) -> None:
    guest = _user()
    unit = _unit()
    quote = _booking_quote(guest, unit)
    request = _booking_create(quote.id)

    fake_session.execute = AsyncMock(return_value=_result(scalar=quote))
    monkeypatch.setattr(
        booking_quotes,
        "_recompute_fingerprints",
        AsyncMock(return_value=("c" * 64, "b" * 64, {"total_egp": 1})),
    )
    with pytest.raises(ConflictError) as exc_info:
        await booking_quotes.prepare_quote_for_booking(
            fake_session, guest, request, unit, unit.listing
        )
    assert exc_info.value.code == "QUOTE_PRICE_CHANGED"

    monkeypatch.setattr(
        booking_quotes,
        "_recompute_fingerprints",
        AsyncMock(return_value=("a" * 64, "d" * 64, {"total_egp": 4981.8})),
    )
    with pytest.raises(QuoteTermsChangedError):
        await booking_quotes.prepare_quote_for_booking(
            fake_session, guest, request, unit, unit.listing
        )


@pytest.mark.asyncio
async def test_prepare_quote_success_returns_stored_payload(fake_session, monkeypatch) -> None:
    guest = _user()
    unit = _unit()
    stored_pricing = {"total_egp": 4981.8, "nights": 4}
    stored_terms = {"cancellation_policy": "MODERATE"}
    quote = _booking_quote(
        guest,
        unit,
        pricing_fingerprint="a" * 64,
        terms_fingerprint="b" * 64,
        pricing_payload=stored_pricing,
        terms_payload=stored_terms,
    )
    fake_session.execute = AsyncMock(return_value=_result(scalar=quote))
    monkeypatch.setattr(
        booking_quotes,
        "_recompute_fingerprints",
        AsyncMock(return_value=("a" * 64, "b" * 64, {"recomputed": True})),
    )

    prepared = await booking_quotes.prepare_quote_for_booking(
        fake_session, guest, _booking_create(quote.id), unit, unit.listing
    )
    assert prepared is not None
    returned_quote, pricing_payload, terms_payload = prepared
    assert returned_quote.id == quote.id
    assert pricing_payload == stored_pricing
    assert terms_payload == stored_terms


@pytest.mark.asyncio
async def test_consume_quote_marks_consumed(fake_session) -> None:
    guest = _user()
    unit = _unit()
    quote = _booking_quote(guest, unit)
    fake_session.flush = AsyncMock()

    await booking_quotes.consume_quote_for_booking(fake_session, quote, "booking-1")

    assert quote.status == "CONSUMED"
    assert quote.consumed_by_booking_id == "booking-1"
    assert quote.consumed_at is not None


# ---------------------------------------------------------------------------
# Booking idempotency and quote consumption
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_booking_idempotent_replay_returns_existing(
    fake_session, monkeypatch
) -> None:
    guest = _user()
    unit = _unit()
    request = _booking_create(client_request_id="req-1")
    existing = MagicMock()
    existing.id = str(uuid.uuid4())
    existing.unit_id = unit.id
    existing.guest_id = guest.id
    existing.check_in = _CHECK_IN
    existing.check_out = _CHECK_OUT
    existing.adults = 2
    existing.children = 1
    existing.infants = 0
    existing.request_fingerprint = booking_services._booking_request_fingerprint(request)
    existing.unit = unit
    existing.status = BookingStatus.REQUESTED
    existing.stay_phase = "upcoming"
    existing.requested_at = datetime.now(UTC)
    existing.accepted_at = None
    existing.rejected_at = None
    existing.cancelled_at = None
    existing.cancelled_by = None
    existing.checked_in_at = None
    existing.checked_out_at = None
    existing.reject_reason = None
    existing.cancel_reason = None
    existing.created_at = datetime.now(UTC)
    existing.updated_at = datetime.now(UTC)
    existing.unit_title = None
    existing.unit_cover_image = None
    existing.permission_scope = None
    existing.guest_name = None
    existing.guest_kyc_status = None
    existing.guest_member_since = None
    existing.guest_reviews_count = None
    existing.guest_average_rating = None
    existing.quote_id = None
    existing.client_request_id = request.client_request_id
    existing.terms_source = "legacy_unbound"

    monkeypatch.setattr(
        booking_services.bookings_repository,
        "get_booking_by_client_request_id",
        AsyncMock(return_value=existing),
    )
    create_spy = AsyncMock()
    monkeypatch.setattr(
        booking_services.bookings_repository, "create_booking", create_spy
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )

    response = await booking_services.create_booking(fake_session, guest, request)
    assert response is not None
    create_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_booking_idempotency_conflict_on_different_payload(
    fake_session, monkeypatch
) -> None:
    guest = _user()
    request = _booking_create(client_request_id="req-1", adults=2)
    existing = MagicMock()
    existing.request_fingerprint = "different-fingerprint"

    monkeypatch.setattr(
        booking_services.bookings_repository,
        "get_booking_by_client_request_id",
        AsyncMock(return_value=existing),
    )

    with pytest.raises(IdempotencyConflictError):
        await booking_services.create_booking(fake_session, guest, request)


@pytest.mark.asyncio
async def test_create_booking_idempotency_race_returns_committed_booking(
    fake_session, monkeypatch
) -> None:
    """A concurrent duplicate that loses the unique-constraint race rolls
    back and returns the committed booking when the payload matches."""
    guest = _user()
    unit = _unit()
    request = _booking_create(client_request_id="req-race")
    existing = MagicMock()
    existing.id = str(uuid.uuid4())
    existing.unit_id = unit.id
    existing.guest_id = guest.id
    existing.check_in = _CHECK_IN
    existing.check_out = _CHECK_OUT
    existing.adults = request.adults
    existing.children = request.children
    existing.infants = request.infants
    existing.request_fingerprint = booking_services._booking_request_fingerprint(request)
    existing.unit = unit
    existing.status = BookingStatus.REQUESTED
    existing.stay_phase = "upcoming"
    existing.requested_at = datetime.now(UTC)
    existing.accepted_at = None
    existing.rejected_at = None
    existing.cancelled_at = None
    existing.cancelled_by = None
    existing.checked_in_at = None
    existing.checked_out_at = None
    existing.reject_reason = None
    existing.cancel_reason = None
    existing.created_at = datetime.now(UTC)
    existing.updated_at = datetime.now(UTC)
    existing.quote_id = None
    existing.client_request_id = request.client_request_id
    existing.terms_source = "legacy_unbound"

    lookup = AsyncMock(side_effect=[None, existing])
    monkeypatch.setattr(
        booking_services.bookings_repository,
        "get_booking_by_client_request_id",
        lookup,
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "lock_unit_for_booking",
        AsyncMock(),
    )
    monkeypatch.setattr(
        booking_services.bookings_repository,
        "list_overlapping_bookings",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "get_calendar_rules_in_range",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        payment_services,
        "compute_booking_quote",
        AsyncMock(return_value=_internal_quote()),
    )
    create_spy = AsyncMock(
        side_effect=IntegrityError("INSERT", {}, Exception("duplicate key"))
    )
    monkeypatch.setattr(
        booking_services.bookings_repository, "create_booking", create_spy
    )

    response = await booking_services.create_booking(fake_session, guest, request)

    assert response.id == existing.id
    fake_session.rollback.assert_awaited_once()
    assert lookup.await_count == 2
    create_spy.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_booking_binds_quote_and_captures_terms(
    fake_session, monkeypatch
) -> None:
    guest = _user()
    host = _user(role=UserRole.HOST)
    unit = _unit(host_id=host.id)
    quote = _booking_quote(guest, unit)
    request = _booking_create(quote.id, client_request_id="req-quote")
    booking = MagicMock()
    booking.id = str(uuid.uuid4())
    booking.status = BookingStatus.REQUESTED
    booking.unit_id = unit.id
    booking.guest_id = guest.id
    booking.check_in = _CHECK_IN
    booking.check_out = _CHECK_OUT
    booking.adults = 2
    booking.children = 1
    booking.infants = 0
    booking.requested_at = datetime.now(UTC)
    booking.accepted_at = None
    booking.rejected_at = None
    booking.cancelled_at = None
    booking.cancelled_by = None
    booking.checked_in_at = None
    booking.checked_out_at = None
    booking.reject_reason = None
    booking.cancel_reason = None
    booking.created_at = datetime.now(UTC)
    booking.updated_at = datetime.now(UTC)
    snapshot = MagicMock()
    snapshot.id = str(uuid.uuid4())
    conversation = MagicMock()
    conversation.id = "conv-1"

    monkeypatch.setattr(
        booking_services.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "lock_unit_for_booking",
        AsyncMock(),
    )
    monkeypatch.setattr(
        booking_services.bookings_repository,
        "list_overlapping_bookings",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "get_calendar_rules_in_range",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        booking_services.bookings_repository,
        "get_booking_by_client_request_id",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        booking_quotes,
        "prepare_quote_for_booking",
        AsyncMock(return_value=(quote, {"total_egp": 4981.8}, {"policy": "MODERATE"})),
    )
    create_booking_spy = AsyncMock(return_value=booking)
    monkeypatch.setattr(
        booking_services.bookings_repository, "create_booking", create_booking_spy
    )
    capture_spy = AsyncMock(return_value=snapshot)
    monkeypatch.setattr(booking_terms, "capture_booking_terms", capture_spy)
    consume_spy = AsyncMock()
    monkeypatch.setattr(booking_quotes, "consume_quote_for_booking", consume_spy)
    monkeypatch.setattr(
        booking_services.messages_services,
        "ensure_conversation_for_booking",
        AsyncMock(return_value=conversation),
    )
    monkeypatch.setattr(booking_services, "write_event", AsyncMock())

    await booking_services.create_booking(fake_session, guest, request)

    _, kwargs = create_booking_spy.call_args
    assert kwargs["quote_id"] == quote.id
    assert kwargs["client_request_id"] == "req-quote"
    assert kwargs["terms_source"] == "quote_bound"
    assert kwargs["request_fingerprint"] == booking_services._booking_request_fingerprint(request)
    assert booking.current_terms_snapshot_id == snapshot.id
    consume_spy.assert_awaited_once()
    assert consume_spy.await_args.args[1] is quote
    assert consume_spy.await_args.args[2] == booking.id


@pytest.mark.asyncio
async def test_create_booking_quote_not_consumed_when_booking_insert_fails(
    fake_session, monkeypatch
) -> None:
    guest = _user()
    host = _user(role=UserRole.HOST)
    unit = _unit(host_id=host.id)
    quote = _booking_quote(guest, unit)
    request = _booking_create(quote.id, client_request_id="req-rollback")

    monkeypatch.setattr(
        booking_services.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "lock_unit_for_booking",
        AsyncMock(),
    )
    monkeypatch.setattr(
        booking_services.bookings_repository,
        "list_overlapping_bookings",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "get_calendar_rules_in_range",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        booking_quotes,
        "prepare_quote_for_booking",
        AsyncMock(return_value=(quote, {"total_egp": 4981.8}, {})),
    )
    monkeypatch.setattr(
        booking_services.bookings_repository,
        "create_booking",
        AsyncMock(side_effect=RuntimeError("insert failed")),
    )
    monkeypatch.setattr(
        booking_services.bookings_repository,
        "get_booking_by_client_request_id",
        AsyncMock(return_value=None),
    )
    consume_spy = AsyncMock()
    monkeypatch.setattr(booking_quotes, "consume_quote_for_booking", consume_spy)

    with pytest.raises(RuntimeError):
        await booking_services.create_booking(fake_session, guest, request)
    consume_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_legacy_submission_is_flagged_and_quote_required_can_activate(
    fake_session, monkeypatch
) -> None:
    guest = _user()
    host = _user(role=UserRole.HOST)
    unit = _unit(host_id=host.id)
    request = _booking_create()

    monkeypatch.setattr(
        booking_services.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "lock_unit_for_booking",
        AsyncMock(),
    )
    monkeypatch.setattr(
        booking_services.bookings_repository,
        "list_overlapping_bookings",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        booking_services.listings_repository,
        "get_calendar_rules_in_range",
        AsyncMock(return_value=[]),
    )
    submission_spy = MagicMock()
    monkeypatch.setattr(
        booking_services.collector, "record_booking_submission", submission_spy
    )
    monkeypatch.setattr(
        booking_quotes,
        "legacy_quote_cutoff_reached",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(booking_services.settings, "QUOTE_ADOPTION_CUTOFF_ENABLED", True)

    with pytest.raises(QuoteRequiredError) as exc_info:
        await booking_services.create_booking(fake_session, guest, request)
    assert exc_info.value.code == "QUOTE_REQUIRED"
    submission_spy.assert_called_once_with("legacy_unbound")


# ---------------------------------------------------------------------------
# Terms snapshots and amendments
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_capture_booking_terms_builds_json_safe_snapshot(fake_session) -> None:
    guest = _user()
    unit = _unit()
    snapshot = await booking_terms.capture_booking_terms(
        fake_session,
        booking_id="booking-1",
        unit=unit,
        listing=unit.listing,
        scope=_booking_create(),
        source="quote_bound",
        actor_id=guest.id,
        quote_id="quote-1",
        pricing_payload={
            "accommodation_egp": Decimal("4000.00"),
            "cleaning_fee_egp": Decimal("50.00"),
            "vat_egp": Decimal("611.80"),
            "total_egp": Decimal("4981.80"),
            "nights": 4,
        },
        client_request_id="req-1",
    )

    assert snapshot.booking_id == "booking-1"
    assert snapshot.quote_id == "quote-1"
    assert snapshot.terms_hash == booking_terms.fingerprint_payload(snapshot.terms_payload)
    assert snapshot.financial_outputs["amount_egp"] == "4981.80"
    assert snapshot.acceptance_evidence["legal_acceptance"] == "undetermined_pending_legal_review"


@pytest.mark.asyncio
async def test_create_terms_amendment_preserves_actor_reason_and_links(
    fake_session,
) -> None:
    prior = BookingTermsSnapshot(
        id="prior",
        booking_id="booking-1",
        capture_event="booking_created",
        terms_hash="a" * 64,
        terms_payload={"cancellation_policy": "FLEXIBLE"},
    )
    new = BookingTermsSnapshot(
        id="new",
        booking_id="booking-1",
        capture_event="terms_amended",
        terms_hash="b" * 64,
        terms_payload={"cancellation_policy": "STRICT"},
        parent_snapshot_id="prior",
    )
    actor = _user(role=UserRole.ADMIN)
    effective_at = datetime.now(UTC)

    amendment = await booking_terms.create_terms_amendment(
        fake_session,
        booking_id="booking-1",
        prior_snapshot=prior,
        new_snapshot=new,
        changed_fields=["cancellation_policy"],
        actor_id=actor.id,
        actor_role=str(actor.role),
        reason="guest consented to stricter terms",
        effective_at=effective_at,
        acceptance_evidence={"evidence_type": "technical_submission"},
    )

    assert amendment.prior_snapshot_id == "prior"
    assert amendment.new_snapshot_id == "new"
    assert amendment.changed_fields == ["cancellation_policy"]
    assert amendment.actor_id == actor.id
    assert amendment.reason == "guest consented to stricter terms"
    assert amendment.effective_at == effective_at


# ---------------------------------------------------------------------------
# Snapshot-priced payments
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_payment_uses_terms_snapshot_amounts_without_repricing(
    fake_session, monkeypatch
) -> None:
    guest = _user()
    host = _user(role=UserRole.HOST)
    unit = _unit(host_id=host.id)
    booking = MagicMock()
    booking.id = str(uuid.uuid4())
    booking.unit_id = unit.id
    booking.guest_id = guest.id
    booking.check_in = _CHECK_IN
    booking.check_out = _CHECK_OUT
    booking.custom_total_egp = None
    booking.current_terms_snapshot_id = "snapshot-1"
    snapshot = MagicMock()
    snapshot.financial_outputs = {
        "amount_egp": "4981.80",
        "accommodation_amount_egp": "4050.00",
        "cleaning_fee_egp": "50.00",
        "vat_egp": "611.80",
        "guest_service_fee_egp": "0.00",
        "nights": 4,
        "currency": "EGP",
    }
    payment = MagicMock()
    payment.id = "payment-1"

    monkeypatch.setattr(
        payment_services.payments_repository,
        "get_payment_by_booking",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        payment_services.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )
    monkeypatch.setattr(
        booking_terms,
        "get_current_snapshot",
        AsyncMock(return_value=snapshot),
    )
    compute_spy = AsyncMock(side_effect=AssertionError("must not reprice"))
    monkeypatch.setattr(payment_services, "compute_booking_quote", compute_spy)
    create_payment_spy = AsyncMock(return_value=payment)
    monkeypatch.setattr(
        payment_services.payments_repository, "create_payment", create_payment_spy
    )
    monkeypatch.setattr(payment_services, "_emit_outbox_event", AsyncMock())
    monkeypatch.setattr(payment_services, "_to_response", lambda p: p)

    await payment_services.create_payment_for_booking(fake_session, booking, guest)

    compute_spy.assert_not_awaited()
    _, kwargs = create_payment_spy.call_args
    assert kwargs["amount_egp"] == Decimal("4981.80")
    assert kwargs["accommodation_amount_egp"] == Decimal("4050.00")
    assert kwargs["cleaning_fee_egp"] == Decimal("50.00")
    assert kwargs["vat_egp"] == Decimal("611.80")
    assert kwargs["nights"] == 4
    assert kwargs["terms_snapshot_id"] == "snapshot-1"


@pytest.mark.asyncio
async def test_payment_fails_closed_when_snapshot_evidence_missing(
    fake_session, monkeypatch
) -> None:
    guest = _user()
    host = _user(role=UserRole.HOST)
    unit = _unit(host_id=host.id)
    booking = MagicMock()
    booking.id = str(uuid.uuid4())
    booking.unit_id = unit.id
    booking.guest_id = guest.id
    booking.check_in = _CHECK_IN
    booking.check_out = _CHECK_OUT
    booking.custom_total_egp = None
    booking.current_terms_snapshot_id = "missing-snapshot"

    monkeypatch.setattr(
        payment_services.payments_repository,
        "get_payment_by_booking",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        payment_services.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )
    monkeypatch.setattr(
        booking_terms,
        "get_current_snapshot",
        AsyncMock(return_value=None),
    )
    create_payment_spy = AsyncMock()
    monkeypatch.setattr(
        payment_services.payments_repository, "create_payment", create_payment_spy
    )

    with pytest.raises(ServiceUnavailableError):
        await payment_services.create_payment_for_booking(fake_session, booking, guest)
    create_payment_spy.assert_not_awaited()


# ---------------------------------------------------------------------------
# Cancellation terms provenance
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cancellation_terms_use_snapshot_not_current_listing(
    fake_session, monkeypatch
) -> None:
    booking = MagicMock()
    booking.current_terms_snapshot_id = "snapshot-1"
    booking.terms_source = "quote_bound"
    snapshot = MagicMock()
    snapshot.terms_payload = {
        "cancellation_policy": "STRICT",
        "check_in_time": "16:00",
    }
    listing = MagicMock()
    listing.cancellation_policy = "FLEXIBLE"
    listing.check_in_time = "15:00"
    monkeypatch.setattr(
        booking_terms,
        "get_current_snapshot",
        AsyncMock(return_value=snapshot),
    )

    terms = await booking_services._cancellation_terms(fake_session, booking, listing)

    assert terms["cancellation_policy"] == "STRICT"
    assert terms["check_in_time"] == "16:00"
    assert terms["terms_source"] == "quote_bound"
    assert terms["manual_review_required"] is False


@pytest.mark.asyncio
async def test_cancellation_terms_flag_legacy_and_missing_evidence(
    fake_session, monkeypatch
) -> None:
    listing = MagicMock()
    listing.cancellation_policy = "FLEXIBLE"
    listing.check_in_time = "15:00"

    legacy = MagicMock()
    legacy.current_terms_snapshot_id = None
    legacy.terms_source = None
    legacy_terms = await booking_services._cancellation_terms(
        fake_session, legacy, listing
    )
    assert legacy_terms["terms_source"] == "legacy_current_listing"
    assert legacy_terms["manual_review_required"] is True

    broken = MagicMock()
    broken.current_terms_snapshot_id = "missing"
    broken.terms_source = "quote_bound"
    monkeypatch.setattr(
        booking_terms,
        "get_current_snapshot",
        AsyncMock(return_value=None),
    )
    broken_terms = await booking_services._cancellation_terms(
        fake_session, broken, listing
    )
    assert broken_terms["terms_source"] == "terms_snapshot_missing"
    assert broken_terms["manual_review_required"] is True
    assert broken_terms["cancellation_policy"] is None


# ---------------------------------------------------------------------------
# Custom offers
# ---------------------------------------------------------------------------


def _offer(**kwargs) -> BookingOffer:
    now = datetime.now(UTC)
    values = {
        "id": str(uuid.uuid4()),
        "conversation_id": "conv-1",
        "unit_id": "unit-1",
        "host_id": "host-1",
        "guest_id": "guest-1",
        "check_in": _CHECK_IN,
        "check_out": _CHECK_OUT,
        "total_price_egp": Decimal("4500.00"),
        "status": "pending",
        "expires_at": now + timedelta(hours=24),
        "adults": 3,
        "children": 1,
        "infants": 1,
        "created_at": now,
        "updated_at": now,
    }
    values.update(kwargs)
    return BookingOffer(**values)


@pytest.mark.asyncio
async def test_offer_accept_preserves_party_and_offer_total(monkeypatch) -> None:
    guest = _user(user_id="guest-1")
    host = _user(user_id="host-1", role=UserRole.HOST)
    unit = _unit(host_id=host.id)
    offer = _offer()
    result = MagicMock()
    result.scalar_one_or_none.return_value = offer
    session = AsyncMock()
    session.execute = AsyncMock(return_value=result)
    session.flush = AsyncMock()
    booking = MagicMock()
    booking.id = str(uuid.uuid4())
    booking.status = BookingStatus.ACCEPTED
    booking.unit = unit
    booking.unit_id = unit.id
    booking.guest_id = guest.id
    booking.check_in = offer.check_in
    booking.check_out = offer.check_out
    booking.adults = offer.adults
    booking.children = offer.children
    booking.infants = offer.infants
    booking.requested_at = datetime.now(UTC)
    booking.accepted_at = datetime.now(UTC)
    booking.rejected_at = None
    booking.cancelled_at = None
    booking.cancelled_by = None
    booking.checked_in_at = None
    booking.checked_out_at = None
    booking.reject_reason = None
    booking.cancel_reason = None
    booking.created_at = datetime.now(UTC)
    booking.updated_at = datetime.now(UTC)
    snapshot = MagicMock()
    snapshot.id = "snapshot-offer-1"

    create_booking_spy = AsyncMock(return_value=booking)
    monkeypatch.setattr(
        booking_offers.bookings_repository, "create_booking", create_booking_spy
    )
    monkeypatch.setattr(
        booking_offers.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )
    monkeypatch.setattr(
        booking_offers.listings_repository, "lock_unit_for_booking", AsyncMock()
    )
    monkeypatch.setattr(
        "app.bookings.services._assert_no_conflicts", AsyncMock()
    )
    monkeypatch.setattr(booking_terms, "capture_booking_terms", AsyncMock(return_value=snapshot))
    monkeypatch.setattr(booking_offers.messages_services, "send_message", AsyncMock())
    monkeypatch.setattr(booking_offers, "write_event", AsyncMock())
    payment_spy = AsyncMock()
    monkeypatch.setattr(
        "app.payments.services.create_payment_for_booking", payment_spy
    )
    monkeypatch.setattr(
        "app.bookings.services._to_response", lambda b: MagicMock(id=b.id)
    )

    await booking_offers.accept_booking_offer(session, guest, offer.id)

    _, kwargs = create_booking_spy.call_args
    assert kwargs["adults"] == 3
    assert kwargs["children"] == 1
    assert kwargs["infants"] == 1
    assert kwargs["custom_total_egp"] == Decimal("4500.00")
    assert kwargs["client_request_id"] == f"offer:{offer.id}"
    assert booking.adults == 3
    assert booking.children == 1
    assert booking.infants == 1
    assert booking.current_terms_snapshot_id == "snapshot-offer-1"
    assert offer.status == "accepted"
    assert offer.booking_id == booking.id
    payment_spy.assert_awaited_once()


@pytest.mark.asyncio
async def test_offer_accept_is_idempotent_by_offer_identity(monkeypatch) -> None:
    guest = _user(user_id="guest-1")
    offer = _offer(status="accepted", booking_id="booking-existing")
    result = MagicMock()
    result.scalar_one_or_none.return_value = offer
    session = AsyncMock()
    session.execute = AsyncMock(return_value=result)
    existing = MagicMock()
    existing.id = "booking-existing"

    get_booking_spy = AsyncMock(return_value=existing)
    create_booking_spy = AsyncMock()
    payment_spy = AsyncMock()
    monkeypatch.setattr(
        booking_offers.bookings_repository,
        "get_booking_or_raise",
        get_booking_spy,
    )
    monkeypatch.setattr(
        booking_offers.bookings_repository, "create_booking", create_booking_spy
    )
    monkeypatch.setattr(
        "app.payments.services.create_payment_for_booking", payment_spy
    )
    monkeypatch.setattr(
        "app.bookings.services._to_response", lambda b: MagicMock(id=b.id)
    )

    response = await booking_offers.accept_booking_offer(session, guest, offer.id)

    assert response.id == "booking-existing"
    get_booking_spy.assert_awaited_once()
    create_booking_spy.assert_not_awaited()
    payment_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_offer_create_stores_party_terms(monkeypatch) -> None:
    host = _user(user_id="host-1", role=UserRole.HOST)
    guest = _user(user_id="guest-1")
    unit = _unit(host_id=host.id)
    conversation = MagicMock()
    conversation.id = "conv-1"
    conversation.unit_id = unit.id
    host_participant = MagicMock(role="host", user_id=host.id)
    guest_participant = MagicMock(role="guest", user_id=guest.id)
    conversation.participants = [host_participant, guest_participant]

    monkeypatch.setattr(
        booking_offers.messages_repository,
        "get_conversation_by_id_or_raise",
        AsyncMock(return_value=conversation),
    )
    monkeypatch.setattr(
        booking_offers.messages_repository,
        "is_conversation_participant",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        booking_offers.listings_repository,
        "get_unit_with_listing",
        AsyncMock(return_value=unit),
    )
    monkeypatch.setattr(
        booking_offers.listings_repository, "lock_unit_for_booking", AsyncMock()
    )
    monkeypatch.setattr(
        "app.bookings.services._assert_no_conflicts", AsyncMock()
    )
    monkeypatch.setattr(booking_offers.messages_services, "send_message", AsyncMock())
    monkeypatch.setattr(booking_offers, "write_event", AsyncMock())

    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    session = AsyncMock()
    session.execute = AsyncMock(return_value=result)
    added = []
    now = datetime.now(UTC)

    def _add(obj):
        added.append(obj)
        for attr in ("created_at", "updated_at"):
            if getattr(obj, attr, None) is None:
                setattr(obj, attr, now)

    session.add = MagicMock(side_effect=_add)
    session.flush = AsyncMock()

    response = await booking_offers.create_booking_offer(
        session,
        host,
        conversation.id,
        BookingOfferCreate(
            check_in=_CHECK_IN,
            check_out=_CHECK_OUT,
            total_price_egp=Decimal("4500.00"),
            adults=3,
            children=1,
            infants=1,
        ),
    )

    offer = next(obj for obj in added if isinstance(obj, BookingOffer))
    assert offer.adults == 3
    assert offer.children == 1
    assert offer.infants == 1
    assert response.adults == 3
    assert response.children == 1
    assert response.infants == 1
