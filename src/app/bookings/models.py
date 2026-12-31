# ruff: noqa: I001
# Import ordering differs between local Ruff (0.1.8: ``app`` sorts with
# third-party) and CI Ruff (0.16.1: ``app`` is first-party). No single
# ordering satisfies both, so I001 is suppressed for this file only.
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from app.listings.models import Unit
from app.shared.models import Base, TimestampMixin, UUIDMixin
from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .constants import BookingStatus

if TYPE_CHECKING:
    from app.auth.models import User


class Booking(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("check_out > check_in", name="chk_booking_date_range"),
        CheckConstraint("adults >= 1", name="chk_booking_adults"),
        CheckConstraint("children >= 0", name="chk_booking_children"),
        CheckConstraint("infants >= 0", name="chk_booking_infants"),
        Index("idx_bookings_unit_id", "unit_id"),
        Index("idx_bookings_guest_id", "guest_id"),
        Index("idx_bookings_status", "status"),
        Index("idx_bookings_check_in", "check_in"),
        Index("idx_bookings_check_out", "check_out"),
        UniqueConstraint(
            "guest_id",
            "client_request_id",
            name="uq_bookings_guest_client_request",
        ),
        {"schema": "booking"},
    )

    unit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pms.units.id"), nullable=False
    )
    guest_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, default=BookingStatus.REQUESTED
    )
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    adults: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    children: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    infants: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=True
    )
    checked_in_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    checked_out_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Host custom offer (FD-07): when set, this all-inclusive total
    # overrides listing pricing for the booking's payment.
    custom_total_egp: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    offer_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Bindable quote / idempotency / terms-snapshot linkage (Phase 3).
    quote_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    client_request_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_terms_snapshot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    terms_source: Mapped[str | None] = mapped_column(String(40), nullable=True)

    unit: Mapped["Unit"] = relationship("Unit")
    guest: Mapped["User"] = relationship(
        "User",
        primaryjoin="Booking.guest_id == User.id",
        foreign_keys=[guest_id],
        lazy="raise",
    )


class BookingOffer(UUIDMixin, TimestampMixin, Base):
    """Host custom offer attached to an inquiry conversation (FD-07).

    The host proposes an all-inclusive total for a date range; the guest
    can accept — which creates a booking priced at the offer — or decline.
    One active (pending) offer per conversation keeps the flow simple.
    """

    __tablename__ = "booking_offers"
    __table_args__ = (
        CheckConstraint("check_out > check_in", name="chk_offer_date_range"),
        CheckConstraint("total_price_egp > 0", name="chk_offer_price_positive"),
        Index("idx_booking_offers_conversation", "conversation_id"),
        {"schema": "booking"},
    )

    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("messaging.conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    unit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pms.units.id"), nullable=False
    )
    host_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=False
    )
    guest_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=False
    )
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    # All-inclusive guest price for the whole stay (EGP). Economics are
    # derived by the canonical engine — never supplied by the client.
    total_price_egp: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending"
    )  # pending | accepted | declined | expired | superseded
    booking_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # Party terms proposed with the offer. Nullable for pre-Phase-3 rows;
    # acceptance preserves non-null values instead of hardcoding defaults.
    adults: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    children: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    infants: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class BookingQuote(UUIDMixin, TimestampMixin, Base):
    """Server-issued, guest-owned bindable quote.

    A quote is a pricing/terms authorization artifact, not an inventory
    hold. Consumption happens atomically with booking submission.
    """

    __tablename__ = "booking_quotes"
    __table_args__ = (
        CheckConstraint("check_out > check_in", name="chk_quote_date_range"),
        Index("idx_booking_quotes_guest", "guest_id"),
        Index("idx_booking_quotes_unit_dates", "unit_id", "check_in", "check_out"),
        Index("idx_booking_quotes_status_expires", "status", "expires_at"),
        {"schema": "booking"},
    )

    guest_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=False
    )
    unit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pms.units.id"), nullable=False
    )
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    adults: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    children: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    infants: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EGP")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="ISSUED"
    )  # ISSUED | CONSUMED | EXPIRED | INVALIDATED | SUPERSEDED | VOIDED
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consumed_by_booking_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("booking.bookings.id"), nullable=True
    )
    pricing_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    terms_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    pricing_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    terms_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    invalidation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class BookingTermsSnapshot(UUIDMixin, Base):
    """Append-only technical snapshot of terms applicable to a booking."""

    __tablename__ = "booking_terms_snapshots"
    __table_args__ = (
        Index("idx_booking_terms_snapshots_booking", "booking_id"),
        Index("idx_booking_terms_snapshots_quote", "quote_id"),
        {"schema": "booking"},
    )

    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("booking.bookings.id"), nullable=False
    )
    quote_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("booking.booking_quotes.id"), nullable=True
    )
    offer_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    capture_event: Mapped[str] = mapped_column(String(50), nullable=False)
    captured_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=True
    )
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    terms_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    canonicalization_version: Mapped[str] = mapped_column(
        String(20), nullable=False, default="terms-v1"
    )
    terms_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    financial_inputs: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    financial_outputs: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    acceptance_evidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    parent_snapshot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("booking.booking_terms_snapshots.id"), nullable=True
    )
    commercial_model_version: Mapped[str] = mapped_column(
        String(50), nullable=False, default="model-b-v1"
    )


class BookingTermsAmendment(UUIDMixin, Base):
    """Append-only record linking immutable terms snapshots."""

    __tablename__ = "booking_terms_amendments"
    __table_args__ = (
        Index("idx_booking_terms_amendments_booking", "booking_id"),
        {"schema": "booking"},
    )

    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("booking.bookings.id"), nullable=False
    )
    prior_snapshot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("booking.booking_terms_snapshots.id"), nullable=False
    )
    new_snapshot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("booking.booking_terms_snapshots.id"), nullable=False
    )
    changed_fields: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=True
    )
    actor_role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    acceptance_evidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
