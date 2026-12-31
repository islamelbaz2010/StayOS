# ruff: noqa: I001
# Import ordering differs between local Ruff (0.1.8: ``app`` sorts with
# third-party) and CI Ruff (0.16.1: ``app`` is first-party). No single
# ordering satisfies both, so I001 is suppressed for this file only.
from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

from app.auth.models import User
from app.listings.models import Unit, UnitListing
from app.shared.exceptions import NotFoundError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from .constants import BookingStatus
from .models import Booking


async def create_booking(
    session: AsyncSession,
    unit_id: str,
    guest_id: str,
    check_in: date,
    check_out: date,
    adults: int,
    children: int,
    infants: int,
    status: str = BookingStatus.REQUESTED,
    accepted_at: datetime | None = None,
    quote_id: str | None = None,
    client_request_id: str | None = None,
    request_fingerprint: str | None = None,
    custom_total_egp: Decimal | None = None,
    offer_id: str | None = None,
    terms_source: str | None = None,
    current_terms_snapshot_id: str | None = None,
) -> Booking:
    booking = Booking(
        id=str(uuid4()),
        unit_id=unit_id,
        guest_id=guest_id,
        status=status,
        check_in=check_in,
        check_out=check_out,
        adults=adults,
        children=children,
        infants=infants,
        accepted_at=accepted_at,
        quote_id=quote_id,
        client_request_id=client_request_id,
        request_fingerprint=request_fingerprint,
        custom_total_egp=custom_total_egp,
        offer_id=offer_id,
        terms_source=terms_source,
        current_terms_snapshot_id=current_terms_snapshot_id,
    )
    session.add(booking)
    await session.flush()
    await session.refresh(booking)
    return booking


async def get_booking(session: AsyncSession, booking_id: str) -> Booking | None:
    result = await session.execute(
        select(Booking)
        .options(
            selectinload(Booking.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Booking.unit).selectinload(Unit.photos)
        )
        .where(Booking.id == booking_id)
    )
    return result.scalar_one_or_none()


async def get_booking_by_client_request_id(
    session: AsyncSession, guest_id: str, client_request_id: str
) -> Booking | None:
    result = await session.execute(
        select(Booking)
        .options(
            selectinload(Booking.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Booking.unit).selectinload(Unit.photos),
        )
        .where(
            Booking.guest_id == guest_id,
            Booking.client_request_id == client_request_id,
        )
    )
    return result.scalar_one_or_none()


async def get_booking_or_raise(session: AsyncSession, booking_id: str) -> Booking:
    booking = await get_booking(session, booking_id)
    if booking is None:
        raise NotFoundError("Booking not found")
    return booking


async def list_overlapping_bookings(
    session: AsyncSession,
    unit_id: str,
    check_in: date,
    check_out: date,
    exclude_booking_id: str | None = None,
) -> list[Booking]:
    stmt = (
        select(Booking)
        .where(
            Booking.unit_id == unit_id,
            Booking.status.notin_([BookingStatus.CANCELLED, BookingStatus.REJECTED]),
            Booking.check_in < check_out,
            Booking.check_out > check_in,
        )
        .order_by(Booking.check_in)
    )
    if exclude_booking_id is not None:
        stmt = stmt.where(Booking.id != exclude_booking_id)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_expired_requested_bookings(
    session: AsyncSession,
    cutoff: datetime,
    limit: int = 100,
) -> list[Booking]:
    """Bookings still in REQUESTED status past the host-response deadline.

    Mirrors Airbnb's 24-hour request expiration: if the host has not
    accepted or declined within the configured window, the request is
    expired and the inventory is released.
    """
    stmt = (
        select(Booking)
        .options(
            selectinload(Booking.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Booking.unit).selectinload(Unit.photos)
        )
        .where(
            Booking.status == BookingStatus.REQUESTED,
            Booking.requested_at < cutoff,
        )
        .order_by(Booking.requested_at)
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_past_due_confirmed_bookings(
    session: AsyncSession,
    today: date,
    limit: int = 100,
) -> list[Booking]:
    """Confirmed bookings whose stay has ended and need system completion.

    Covers two cases: stays the guest/host already checked out (drains any
    rows that predate auto-completion-on-checkout) and stays whose checkout
    day has fully passed without either party checking out.
    """
    stmt = (
        select(Booking)
        .options(selectinload(Booking.unit))
        .where(
            Booking.status == BookingStatus.CONFIRMED,
            or_(Booking.checked_out_at.is_not(None), Booking.check_out < today),
        )
        .order_by(Booking.check_out)
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def update_booking(session: AsyncSession, booking: Booking, **kwargs: object) -> Booking:
    for key, value in kwargs.items():
        setattr(booking, key, value)
    session.add(booking)
    await session.flush()
    await session.refresh(booking)
    return booking


async def list_guest_bookings(
    session: AsyncSession,
    guest_id: str,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Booking]:
    stmt = (
        select(Booking)
        .options(
            selectinload(Booking.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Booking.unit).selectinload(Unit.photos)
        )
        .where(Booking.guest_id == guest_id)
        .order_by(Booking.created_at.desc(), Booking.id.desc())
        .offset(offset)
        .limit(limit)
    )
    if status is not None:
        stmt = stmt.where(Booking.status == status)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_host_bookings(
    session: AsyncSession,
    host_id: str,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    unit_ids: list[str] | None = None,
) -> list[Booking]:
    """List bookings for a host's units.

    When ``unit_ids`` is provided (e.g. owned + co-hosted units from
    ``host.permissions.get_managed_unit_ids``) the query scopes to those
    units; otherwise it falls back to units owned by ``host_id``.
    """
    stmt = (
        select(Booking)
        .options(
            selectinload(Booking.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Booking.unit).selectinload(Unit.photos),
            selectinload(Booking.guest),
        )
        .join(Unit, Booking.unit_id == Unit.id)
        .order_by(Booking.created_at.desc(), Booking.id.desc())
        .offset(offset)
        .limit(limit)
    )
    if unit_ids is not None:
        stmt = stmt.where(Booking.unit_id.in_(unit_ids))
    else:
        stmt = stmt.where(Unit.host_id == host_id)
    if status is not None:
        stmt = stmt.where(Booking.status == status)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_paginated_host_bookings(
    session: AsyncSession,
    unit_ids: list[str],
    status: str | None = None,
    unit_id: str | None = None,
    search: str | None = None,
    area: str | None = None,
    governorate: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Booking], int]:
    """List bookings for the given managed unit IDs with optional filters.

    ``area`` matches the unit's ``city`` — the host-side location grouping
    level (Maadi, New Cairo, Hurghada, …) sourced from real listing data.
    ``governorate`` matches the unit's governorate one level above city.

    Returns the page of bookings and the total matching count.
    """
    base_stmt = (
        select(Booking)
        .options(
            selectinload(Booking.unit)
            .selectinload(Unit.listing)
            .selectinload(UnitListing.cover_photo),
            selectinload(Booking.unit).selectinload(Unit.photos),
            selectinload(Booking.guest),
        )
        .where(Booking.unit_id.in_(unit_ids))
    )
    if status is not None:
        base_stmt = base_stmt.where(Booking.status == status)
    if unit_id is not None:
        base_stmt = base_stmt.where(Booking.unit_id == unit_id)
    if area is not None and area.strip():
        base_stmt = base_stmt.where(Booking.unit.has(Unit.city == area.strip()))
    if governorate is not None and governorate.strip():
        base_stmt = base_stmt.where(
            Booking.unit.has(Unit.governorate == governorate.strip())
        )
    if search is not None and search.strip():
        search = search.strip()
        base_stmt = base_stmt.where(
            or_(
                Booking.id == search,
                User.display_name.ilike(f"%{search}%"),
            )
        ).join(User, Booking.guest_id == User.id)

    count_stmt = select(func.count(Booking.id)).where(Booking.unit_id.in_(unit_ids))
    if status is not None:
        count_stmt = count_stmt.where(Booking.status == status)
    if unit_id is not None:
        count_stmt = count_stmt.where(Booking.unit_id == unit_id)
    if area is not None and area.strip():
        count_stmt = count_stmt.where(Booking.unit.has(Unit.city == area.strip()))
    if governorate is not None and governorate.strip():
        count_stmt = count_stmt.where(
            Booking.unit.has(Unit.governorate == governorate.strip())
        )
    if search is not None and search.strip():
        count_stmt = count_stmt.where(
            or_(
                Booking.id == search,
                User.display_name.ilike(f"%{search}%"),
            )
        ).join(User, Booking.guest_id == User.id)

    items_stmt = (
        base_stmt.order_by(Booking.created_at.desc(), Booking.id.desc())
        .offset(offset)
        .limit(limit)
    )
    items_result = await session.execute(items_stmt)
    count_result = await session.execute(count_stmt)
    return list(items_result.scalars().all()), count_result.scalar_one() or 0



