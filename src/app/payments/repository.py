from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.bookings.constants import BookingStatus
from app.bookings.models import Booking
from app.listings.models import Unit, UnitListing

from .constants import PaymentStatus
from .models import Payment


async def create_payment(
    session: AsyncSession,
    booking_id: str,
    guest_id: str,
    host_id: str,
    unit_id: str,
    amount_egp: int,
    nights: int,
    reference_number: str,
    instructions: str,
    accommodation_amount_egp: int | None = None,
    guest_service_fee_egp: int | None = None,
    cleaning_fee_egp: int | None = None,
    vat_egp: int | None = None,
    payment_deadline_at: datetime | None = None,
    terms_snapshot_id: str | None = None,
) -> Payment:
    payment = Payment(
        id=str(uuid4()),
        booking_id=booking_id,
        guest_id=guest_id,
        host_id=host_id,
        unit_id=unit_id,
        status=PaymentStatus.PENDING,
        amount_egp=amount_egp,
        accommodation_amount_egp=accommodation_amount_egp,
        guest_service_fee_egp=guest_service_fee_egp,
        cleaning_fee_egp=cleaning_fee_egp,
        vat_egp=vat_egp,
        nights=nights,
        reference_number=reference_number,
        instructions=instructions,
        payment_deadline_at=payment_deadline_at,
        terms_snapshot_id=terms_snapshot_id,
    )
    session.add(payment)
    await session.flush()
    await session.refresh(payment)
    return payment


async def get_payment(session: AsyncSession, payment_id: str) -> Payment | None:
    result = await session.execute(
        select(Payment)
        .options(
            selectinload(Payment.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Payment.unit).selectinload(Unit.photos),
        )
        .where(Payment.id == payment_id)
    )
    return result.scalar_one_or_none()


async def get_payment_or_raise(session: AsyncSession, payment_id: str) -> Payment:
    payment = await get_payment(session, payment_id)
    if payment is None:
        from app.shared.exceptions import NotFoundError

        raise NotFoundError("Payment not found")
    return payment


async def get_payment_by_booking(
    session: AsyncSession, booking_id: str
) -> Payment | None:
    result = await session.execute(
        select(Payment)
        .options(
            selectinload(Payment.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Payment.unit).selectinload(Unit.photos),
        )
        .where(Payment.booking_id == booking_id)
    )
    return result.scalar_one_or_none()


async def update_payment(
    session: AsyncSession, payment: Payment, **kwargs: object
) -> Payment:
    for key, value in kwargs.items():
        setattr(payment, key, value)
    session.add(payment)
    await session.flush()
    await session.refresh(payment)
    return payment


async def list_pending_payments(
    session: AsyncSession,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Payment]:
    stmt = (
        select(Payment)
        .options(
            selectinload(Payment.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Payment.unit).selectinload(Unit.photos)
        )
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .offset(offset)
        .limit(limit)
    )
    if status is not None:
        stmt = stmt.where(Payment.status == status)
    else:
        stmt = stmt.where(
            Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.PROOF_UPLOADED])
        )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_expired_unpaid_payments(
    session: AsyncSession,
    now: datetime,
    limit: int = 100,
) -> list[Payment]:
    """Payments past their proof-submission deadline with nothing to review.

    Only PENDING or REJECTED payments qualify — a PROOF_UPLOADED payment has
    a receipt awaiting admin review, so its deadline is satisfied. The linked
    booking must still be ACCEPTED (not yet confirmed/cancelled).
    """
    stmt = (
        select(Payment)
        .join(Booking, Payment.booking_id == Booking.id)
        .where(
            Payment.payment_deadline_at.isnot(None),
            Payment.payment_deadline_at < now,
            Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.REJECTED]),
            Booking.status == BookingStatus.ACCEPTED,
        )
        .order_by(Payment.payment_deadline_at)
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_guest_payments(
    session: AsyncSession,
    guest_id: str,
    limit: int = 50,
    offset: int = 0,
) -> list[Payment]:
    stmt = (
        select(Payment)
        .options(
            selectinload(Payment.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Payment.unit).selectinload(Unit.photos),
            selectinload(Payment.booking),
        )
        .where(Payment.guest_id == guest_id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .offset(offset)
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_host_payments(
    session: AsyncSession,
    host_id: str,
    statuses: list[str] | None = None,
    lifecycle: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Payment]:
    """Host payment activity.

    ``statuses`` filters by canonical PaymentStatus. ``lifecycle`` filters
    by the booking's escrow state so the earnings cards can drill down
    into the exact record set behind their totals:

    - ``funds_held``   → escrow CREATED/HELD/DISPUTED (host share held)
    - ``payout_ready`` → escrow HELD whose hold_until has elapsed
    - ``paid_out``     → escrow RELEASED (funds moved to host payable)
    """
    from app.finance.constants import EscrowStatus
    from app.finance.models import EscrowAccount

    stmt = (
        select(Payment)
        .options(
            selectinload(Payment.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Payment.unit).selectinload(Unit.photos)
        )
        .where(Payment.host_id == host_id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .offset(offset)
        .limit(limit)
    )
    if statuses:
        stmt = stmt.where(Payment.status.in_(statuses))
    if lifecycle == "funds_held":
        stmt = stmt.join(
            EscrowAccount,
            EscrowAccount.reservation_id == Payment.booking_id,
        ).where(
            EscrowAccount.status.in_(
                [
                    EscrowStatus.CREATED,
                    EscrowStatus.HELD,
                    EscrowStatus.DISPUTED,
                ]
            )
        )
    elif lifecycle == "payout_ready":
        stmt = stmt.join(
            EscrowAccount,
            EscrowAccount.reservation_id == Payment.booking_id,
        ).where(
            EscrowAccount.status == EscrowStatus.HELD,
            EscrowAccount.hold_until.isnot(None),
            EscrowAccount.hold_until <= datetime.now(UTC),
        )
    elif lifecycle == "paid_out":
        stmt = stmt.join(
            EscrowAccount,
            EscrowAccount.reservation_id == Payment.booking_id,
        ).where(EscrowAccount.status == EscrowStatus.RELEASED)
    result = await session.execute(stmt)
    return list(result.scalars().all())
