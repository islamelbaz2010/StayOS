"""Phase 3 financial integrity: bindable quotes and immutable booking terms.

Revision ID: 055_phase3_financial_integrity
Revises: 054_marketing_leads
Create Date: 2026-12-31

Adds the server-authoritative quote artifact, append-only booking terms
snapshots/amendments, booking idempotency/provenance columns, offer party
terms, and the payment -> terms-snapshot link. Existing rows remain
nullable/legacy-compatible; no financial values are rewritten.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "055_phase3_financial_integrity"
down_revision: str | None = "054_marketing_leads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "booking_quotes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "guest_id",
            sa.String(36),
            sa.ForeignKey("auth.users.id"),
            nullable=False,
        ),
        sa.Column(
            "unit_id",
            sa.String(36),
            sa.ForeignKey("pms.units.id"),
            nullable=False,
        ),
        sa.Column("check_in", sa.Date(), nullable=False),
        sa.Column("check_out", sa.Date(), nullable=False),
        sa.Column("adults", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("children", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("infants", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="EGP"),
        sa.Column("status", sa.String(20), nullable=False, server_default="ISSUED"),
        sa.Column(
            "issued_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "consumed_by_booking_id",
            sa.String(36),
            sa.ForeignKey("booking.bookings.id"),
            nullable=True,
        ),
        sa.Column("pricing_fingerprint", sa.String(64), nullable=False),
        sa.Column("terms_fingerprint", sa.String(64), nullable=False),
        sa.Column("pricing_payload", JSONB(), nullable=False),
        sa.Column("terms_payload", JSONB(), nullable=False),
        sa.Column("invalidation_reason", sa.Text(), nullable=True),
        sa.CheckConstraint("check_out > check_in", name="chk_quote_date_range"),
        schema="booking",
    )
    op.create_index(
        "idx_booking_quotes_guest", "booking_quotes", ["guest_id"], schema="booking"
    )
    op.create_index(
        "idx_booking_quotes_unit_dates",
        "booking_quotes",
        ["unit_id", "check_in", "check_out"],
        schema="booking",
    )
    op.create_index(
        "idx_booking_quotes_status_expires",
        "booking_quotes",
        ["status", "expires_at"],
        schema="booking",
    )

    op.create_table(
        "booking_terms_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "booking_id",
            sa.String(36),
            sa.ForeignKey("booking.bookings.id"),
            nullable=False,
        ),
        sa.Column(
            "quote_id",
            sa.String(36),
            sa.ForeignKey("booking.booking_quotes.id"),
            nullable=True,
        ),
        sa.Column("offer_id", sa.String(36), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("capture_event", sa.String(50), nullable=False),
        sa.Column(
            "captured_by",
            sa.String(36),
            sa.ForeignKey("auth.users.id"),
            nullable=True,
        ),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("terms_hash", sa.String(64), nullable=False),
        sa.Column(
            "canonicalization_version",
            sa.String(20),
            nullable=False,
            server_default="terms-v1",
        ),
        sa.Column("terms_payload", JSONB(), nullable=False),
        sa.Column("financial_inputs", JSONB(), nullable=True),
        sa.Column("financial_outputs", JSONB(), nullable=True),
        sa.Column("acceptance_evidence", JSONB(), nullable=True),
        sa.Column(
            "parent_snapshot_id",
            sa.String(36),
            sa.ForeignKey("booking.booking_terms_snapshots.id"),
            nullable=True,
        ),
        sa.Column(
            "commercial_model_version",
            sa.String(50),
            nullable=False,
            server_default="model-b-v1",
        ),
        schema="booking",
    )
    op.create_index(
        "idx_booking_terms_snapshots_booking",
        "booking_terms_snapshots",
        ["booking_id"],
        schema="booking",
    )
    op.create_index(
        "idx_booking_terms_snapshots_quote",
        "booking_terms_snapshots",
        ["quote_id"],
        schema="booking",
    )

    op.create_table(
        "booking_terms_amendments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "booking_id",
            sa.String(36),
            sa.ForeignKey("booking.bookings.id"),
            nullable=False,
        ),
        sa.Column(
            "prior_snapshot_id",
            sa.String(36),
            sa.ForeignKey("booking.booking_terms_snapshots.id"),
            nullable=False,
        ),
        sa.Column(
            "new_snapshot_id",
            sa.String(36),
            sa.ForeignKey("booking.booking_terms_snapshots.id"),
            nullable=False,
        ),
        sa.Column("changed_fields", JSONB(), nullable=False),
        sa.Column(
            "actor_id",
            sa.String(36),
            sa.ForeignKey("auth.users.id"),
            nullable=True,
        ),
        sa.Column("actor_role", sa.String(30), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acceptance_evidence", JSONB(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        schema="booking",
    )
    op.create_index(
        "idx_booking_terms_amendments_booking",
        "booking_terms_amendments",
        ["booking_id"],
        schema="booking",
    )

    op.add_column(
        "bookings",
        sa.Column("quote_id", sa.String(36), nullable=True),
        schema="booking",
    )
    op.add_column(
        "bookings",
        sa.Column("client_request_id", sa.String(80), nullable=True),
        schema="booking",
    )
    op.add_column(
        "bookings",
        sa.Column("request_fingerprint", sa.String(64), nullable=True),
        schema="booking",
    )
    op.add_column(
        "bookings",
        sa.Column("current_terms_snapshot_id", sa.String(36), nullable=True),
        schema="booking",
    )
    op.add_column(
        "bookings",
        sa.Column("terms_source", sa.String(40), nullable=True),
        schema="booking",
    )
    op.create_unique_constraint(
        "uq_bookings_guest_client_request",
        "bookings",
        ["guest_id", "client_request_id"],
        schema="booking",
    )

    op.add_column(
        "booking_offers",
        sa.Column("adults", sa.SmallInteger(), nullable=True),
        schema="booking",
    )
    op.add_column(
        "booking_offers",
        sa.Column("children", sa.SmallInteger(), nullable=True),
        schema="booking",
    )
    op.add_column(
        "booking_offers",
        sa.Column("infants", sa.SmallInteger(), nullable=True),
        schema="booking",
    )

    op.add_column(
        "payments",
        sa.Column(
            "terms_snapshot_id",
            sa.String(36),
            sa.ForeignKey("booking.booking_terms_snapshots.id"),
            nullable=True,
        ),
        schema="payment",
    )

    # Defense-in-depth append-only enforcement. Runtime grants remain the
    # primary control (deployment-owned); these triggers make accidental
    # UPDATE/DELETE/TRUNCATE fail even if a role is over-granted.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION booking.reject_booking_terms_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'booking terms records are append-only';
        END;
        $$
        """
    )
    for table in ("booking_terms_snapshots", "booking_terms_amendments"):
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_immutable
            BEFORE UPDATE OR DELETE ON booking.{table}
            FOR EACH ROW EXECUTE FUNCTION booking.reject_booking_terms_mutation()
            """
        )
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_no_truncate
            BEFORE TRUNCATE ON booking.{table}
            FOR EACH STATEMENT EXECUTE FUNCTION booking.reject_booking_terms_mutation()
            """
        )


def downgrade() -> None:
    for table in ("booking_terms_snapshots", "booking_terms_amendments"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_truncate ON booking.{table}")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_immutable ON booking.{table}")
    op.execute("DROP FUNCTION IF EXISTS booking.reject_booking_terms_mutation()")

    op.drop_column("payments", "terms_snapshot_id", schema="payment")

    op.drop_column("booking_offers", "infants", schema="booking")
    op.drop_column("booking_offers", "children", schema="booking")
    op.drop_column("booking_offers", "adults", schema="booking")

    op.drop_constraint(
        "uq_bookings_guest_client_request", "bookings", schema="booking"
    )
    op.drop_column("bookings", "terms_source", schema="booking")
    op.drop_column("bookings", "current_terms_snapshot_id", schema="booking")
    op.drop_column("bookings", "request_fingerprint", schema="booking")
    op.drop_column("bookings", "client_request_id", schema="booking")
    op.drop_column("bookings", "quote_id", schema="booking")

    op.drop_index(
        "idx_booking_terms_amendments_booking",
        table_name="booking_terms_amendments",
        schema="booking",
    )
    op.drop_table("booking_terms_amendments", schema="booking")

    op.drop_index(
        "idx_booking_terms_snapshots_quote",
        table_name="booking_terms_snapshots",
        schema="booking",
    )
    op.drop_index(
        "idx_booking_terms_snapshots_booking",
        table_name="booking_terms_snapshots",
        schema="booking",
    )
    op.drop_table("booking_terms_snapshots", schema="booking")

    op.drop_index(
        "idx_booking_quotes_status_expires",
        table_name="booking_quotes",
        schema="booking",
    )
    op.drop_index(
        "idx_booking_quotes_unit_dates",
        table_name="booking_quotes",
        schema="booking",
    )
    op.drop_index("idx_booking_quotes_guest", table_name="booking_quotes", schema="booking")
    op.drop_table("booking_quotes", schema="booking")
