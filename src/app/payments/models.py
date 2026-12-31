from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.shared.models import Base, TimestampMixin, UUIDMixin

from .constants import PaymentMethod, PaymentStatus

if TYPE_CHECKING:
    from app.bookings.models import Booking
    from app.listings.models import Unit


class Payment(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        Index("idx_payments_booking_id", "booking_id"),
        Index("idx_payments_status", "status"),
        Index("idx_payments_guest_id", "guest_id"),
        {"schema": "payment"},
    )

    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("booking.bookings.id"), nullable=False, unique=True
    )
    guest_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=False
    )
    host_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=False
    )
    unit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pms.units.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, default=PaymentStatus.PENDING
    )
    method: Mapped[str] = mapped_column(
        String(50), nullable=False, default=PaymentMethod.MANUAL
    )
    amount_egp: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # Amount breakdown captured at creation so refund computation never has
    # to reverse-engineer the fee from the total. Nullable for rows created
    # before this split existed — treated as "no fee recorded" by refund code.
    accommodation_amount_egp: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    guest_service_fee_egp: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    cleaning_fee_egp: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    # Separate VAT on the taxable booking amount (accommodation +
    # cleaning after discounts, configured VAT_RATE_PCT) — added on top
    # of the taxable amount in amount_egp. Captured at creation via the
    # canonical commercial engine; NULL on rows created before VAT
    # tracking. Never part of platform revenue or host earnings.
    vat_egp: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    nights: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reference_number: Mapped[str] = mapped_column(String(36), nullable=False)
    # V1 Cancellation & Refund Policy §1.2 — guest must submit proof within
    # PAYMENT_DEADLINE_HOURS of host acceptance.
    payment_deadline_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # V1 Cancellation & Refund Policy §2.2 — up to 3 rejections within 48h of
    # the first rejection before the booking is cancelled.
    proof_rejection_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    first_rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    proof_s3_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    proof_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    proof_uploaded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verified_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=True
    )
    rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejected_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("auth.users.id"), nullable=True
    )
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    refund_amount_egp: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    refunded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Card payments through Paymob hosted checkout (canonical card path):
    # provider_ref = Paymob order/intention id used for webhook correlation,
    # transaction_ref = confirmed Paymob transaction id used for refunds,
    # checkout_url = hosted checkout URL issued to the guest.
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    provider_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    transaction_ref: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    checkout_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    # Phase 3: the immutable booking-terms snapshot this payment was priced
    # from. Nullable for rows created before snapshot enforcement.
    terms_snapshot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("booking.booking_terms_snapshots.id"), nullable=True
    )
    provider_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    unit: Mapped["Unit"] = relationship("Unit", foreign_keys=[unit_id])
    booking: Mapped["Booking"] = relationship("Booking", foreign_keys=[booking_id])
