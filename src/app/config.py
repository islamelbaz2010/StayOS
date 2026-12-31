from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = Field(..., description="PostgreSQL database URL")
    REDIS_URL: str = Field(..., description="Redis URL")

    ENVIRONMENT: Literal["development", "staging", "production", "test"] = "development"
    LOG_LEVEL: str = "INFO"
    DEV_TOKEN_ENABLED: bool = Field(
        default=False,
        description="Explicit opt-in for POST /auth/dev-token. Effective only "
        "when ENVIRONMENT is development or staging; the endpoint is always "
        "404 in production regardless of this flag.",
    )
    DEV_TOKEN_ALLOWED_USER_IDS: str = Field(
        default=(
            "seed-admin-0000-0000-000000000001,"
            "seed-staff-0000-0000-000000000001,"
            "seed-host-0000-0000-000000000002,"
            "seed-accept-gues-0000-000000000001,"
            "seed-guest-000-0000-000000000003,"
            "qa-guest-0000-0000-000000000001,"
            "qa-host-0000-0000-0000000000002,"
            "qa-admin-0000-0000-000000000003,"
            "qa-staff-0000-0000-000000000004,"
            "qa-field-0000-0000-000000000005"
        ),
        description="TEMPORARY demo-only allowlist for POST /auth/dev-token in "
        "staging. Comma-separated exact user IDs from scripts/seed_*.py. "
        "Development ignores this list; production always 404s. Remove the "
        "endpoint and this setting before commercial launch.",
    )

    CORS_ORIGINS: str = Field(default="http://localhost:3000", description="Comma-separated CORS origins")
    CORS_ORIGIN_REGEX: str = Field(default="", description="Regex pattern for allowed CORS origins (e.g. Vercel preview URLs)")
    WEB_BASE_URL: str = Field(
        default="",
        description="Public web app origin (e.g. https://app.stayos.com) used to "
        "build provider redirect-back URLs such as the Paymob post-checkout "
        "redirection_url. Empty disables per-intention redirection overrides.",
    )
    PAYMENT_RETURN_TOKEN_TTL_HOURS: int = Field(
        default=48,
        description="Lifetime of the unguessable payment-return token embedded "
        "in the Paymob redirection_url. The token only unlocks a read-only "
        "payment-status view for a guest returning without a session.",
    )
    VAT_RATE_PCT: float = Field(
        default=0.14,
        description="StayOS configured VAT rate applied to the taxable "
        "booking amount (accommodation + cleaning after discounts). VAT "
        "is added to the guest total on top of the taxable amount and "
        "recorded to the VAT_PAYABLE ledger account — it is never part "
        "of the 12% platform share, platform revenue, or host earnings "
        "(see finance/commercial.py).",
    )

    FIREBASE_PROJECT_ID: str = Field(default="", description="Firebase project ID")
    FIREBASE_CLIENT_EMAIL: str = Field(default="", description="Firebase service account email")
    FIREBASE_PRIVATE_KEY: str = Field(default="", description="Firebase service account private key")

    # Twilio: still used for general SMS notifications (app/notifications/providers.py).
    # No longer used for OTP auth — see AKEDLY_* below.
    TWILIO_ACCOUNT_SID: str = Field(default="", description="Twilio account SID")
    TWILIO_AUTH_TOKEN: str = Field(default="", description="Twilio auth token")
    TWILIO_VERIFY_SERVICE_SID: str = Field(
        default="", description="Unused (legacy Twilio Verify service SID; OTP auth now uses Akedly)"
    )
    TWILIO_SMS_FROM: str = Field(
        default="", description="Twilio sender number/messaging service for transactional SMS"
    )

    # Akedly: OTP send/verify provider for phone auth (app/auth/services.py).
    # V1.2 (Shield tier) — this pipeline has PoW and Turnstile enabled; V1.0 does
    # not apply here. Pipeline ID is not secret; API key must come from a secure
    # secret store, never committed.
    AKEDLY_API_KEY: str = Field(default="", description="Akedly API key")
    AKEDLY_PIPELINE_ID: str = Field(default="", description="Akedly pipeline ID")
    AKEDLY_BASE_URL: str = Field(
        default="https://api.akedly.io/api/v1.2",
        description="Akedly REST API base URL (V1.2 — Shield: PoW + Turnstile + pipeline rate limiting)",
    )

    PAYMOB_API_KEY: str = Field(
        default="",
        description="Paymob legacy API key (auth-token flow + disburse calls)",
    )
    PAYMOB_SECRET_KEY: str = Field(
        default="",
        description="Paymob secret key (sk_test_*/sk_live_*) for the Payment "
        "Intention API — backend only, never exposed to clients",
    )
    PAYMOB_PUBLIC_KEY: str = Field(
        default="",
        description="Paymob public key (pk_test_*/pk_live_*) embedded in the "
        "unified checkout URL — safe to expose",
    )
    PAYMOB_HMAC_SECRET: str = Field(default="", description="Paymob HMAC secret")
    PAYMOB_INTEGRATION_ID: int | None = Field(
        default=None, description="Paymob payment integration id"
    )
    PAYMOB_IFRAME_ID: int | None = Field(
        default=None, description="Paymob iframe id for hosted checkout"
    )
    PAYMOB_NOTIFICATION_URL: str = Field(
        default="",
        description="Paymob transaction-processed callback URL sent per "
        "intention (overrides dashboard callback config)",
    )
    PAYMOB_PAYOUT_CLIENT_ID: str = Field(
        default="",
        description="Paymob Payouts OAuth2 client id (separately provisioned "
        "product — Accept collection credentials do not authorize payouts)",
    )
    PAYMOB_PAYOUT_CLIENT_SECRET: str = Field(
        default="", description="Paymob Payouts OAuth2 client secret"
    )
    PAYMOB_PAYOUT_USERNAME: str = Field(
        default="", description="Paymob Payouts OAuth2 username"
    )
    PAYMOB_PAYOUT_PASSWORD: str = Field(
        default="", description="Paymob Payouts OAuth2 password"
    )
    PAYMOB_PAYOUT_BASE_URL: str = Field(
        default="https://stagingpayouts.paymobsolutions.com",
        description="Paymob Payouts API base URL (staging or production host)",
    )

    STRIPE_SECRET_KEY: str = Field(default="", description="Stripe secret key")
    STRIPE_WEBHOOK_SECRET: str = Field(
        default="", description="Stripe webhook endpoint secret"
    )

    META_WHATSAPP_TOKEN: str = Field(default="", description="Meta WhatsApp API token")
    META_PHONE_NUMBER_ID: str = Field(default="", description="Meta WhatsApp phone number ID")

    S3_LISTINGS_BUCKET: str = Field(default="", description="S3 bucket for listing photos")
    S3_PAYMENT_PROOF_BUCKET: str = Field(
        default="",
        description="Private S3 bucket for payment proof uploads. Payment proofs can contain bank details and must not share the public listing-photo bucket (P0-3).",
    )
    S3_KYC_BUCKET: str = Field(default="", description="S3 bucket for KYC documents")
    # Per-bucket credentials — S3-compatible providers (Railway/Tigris)
    # scope credentials to a single bucket, so a dedicated private bucket
    # needs its own key pair. Falls back to AWS_* when unset.
    S3_KYC_ACCESS_KEY_ID: str = Field(default="", description="KYC bucket access key (falls back to AWS_ACCESS_KEY_ID)")
    S3_KYC_SECRET_ACCESS_KEY: str = Field(default="", description="KYC bucket secret (falls back to AWS_SECRET_ACCESS_KEY)")
    S3_PAYMENT_PROOF_ACCESS_KEY_ID: str = Field(default="", description="Payment-proof bucket access key (falls back to AWS_ACCESS_KEY_ID)")
    S3_PAYMENT_PROOF_SECRET_ACCESS_KEY: str = Field(default="", description="Payment-proof bucket secret (falls back to AWS_SECRET_ACCESS_KEY)")
    AWS_REGION: str = Field(default="", description="AWS region")
    AWS_ACCESS_KEY_ID: str = Field(default="", description="AWS access key ID")
    AWS_SECRET_ACCESS_KEY: str = Field(default="", description="AWS secret access key")
    # SigV4 scope region for S3-compatible endpoints. Railway/Tigris
    # bucket credentials require "auto" — AWS_REGION (ams) belongs to the
    # real-AWS services only. Empty → "auto" when S3_ENDPOINT_URL is set.
    S3_REGION: str = Field(default="", description="S3-compatible signing region (empty = auto)")
    S3_ADDRESSING_STYLE: str = Field(
        default="virtual",
        description="S3 URL addressing style: 'virtual' (AWS/Tigris default) or 'path' (required for MinIO and single-host endpoints without wildcard DNS)",
    )
    S3_ENDPOINT_URL: str = Field(
        default="",
        description="Optional S3-compatible API endpoint; empty uses AWS S3",
    )
    S3_PRESIGNED_GET_TTL_SECONDS: int = Field(default=86400, ge=300, le=7776000)

    # Identity verification (supersedes FD-02 manual-only alpha).
    #   manual              — upload + admin review only (default; no provider creds needed)
    #   automated           — provider-driven capture/decision; fails if unconfigured
    #   automated_fallback  — provider-driven when available, manual upload otherwise
    KYC_VERIFICATION_MODE: str = Field(
        default="manual",
        description="Identity verification mode: manual | automated | automated_fallback",
    )
    SUMSUB_BASE_URL: str = Field(default="https://api.sumsub.com")
    SUMSUB_APP_TOKEN: str = Field(default="", description="Sumsub app token")
    SUMSUB_SECRET_KEY: str = Field(default="", description="Sumsub API secret for request signing")
    SUMSUB_LEVEL_NAME: str = Field(
        default="basic-kyc-level",
        description="Sumsub verification level configured in the provider dashboard",
    )
    SUMSUB_WEBHOOK_SECRET: str = Field(
        default="",
        description="Secret key configured on the Sumsub webhook receiver for digest verification",
    )
    # Sandbox app tokens (``sbx:``) activate only when this is explicitly set
    # AND ENVIRONMENT is development/test — a sandbox token must never drive
    # verification for real users in a deployed environment.
    SUMSUB_ALLOW_SANDBOX: bool = Field(
        default=False,
        description="Explicit opt-in to activate a Sumsub sandbox (sbx:) token — development/test only",
    )

    SENTRY_DSN: str = Field(default="", description="Sentry DSN")

    SES_FROM_EMAIL: str = Field(
        default="noreply@stayos.co",
        description="SES-verified sender address for transactional email",
    )
    EXPO_ACCESS_TOKEN: str = Field(
        default="",
        description="Optional Expo push API access token (unauthenticated sends still work)",
    )

    GOOGLE_MAPS_API_KEY: str = Field(default="", description="Google Maps Platform API key (mobile app maps; never used by Supply Discovery)")
    GOOGLE_PLACES_API_KEY: str = Field(default="", description="Google Places API key for Supply Discovery (server-side; separate credential from GOOGLE_MAPS_API_KEY)")

    OTP_TTL_SECONDS: int = 300
    OTP_MAX_ATTEMPTS: int = 3
    OTP_RATE_LIMIT_WINDOW: int = 900

    IMAGE_HOST_ALLOWLIST: str = Field(
        default=".amazonaws.com",
        description="Comma-separated allowed image URL host suffixes (e.g. .amazonaws.com,cdn.example.com)",
    )

    # Pre-launch leads: HMAC key for visitor-IP pseudonymization and
    # explicit opt-in for honoring X-Forwarded-For (Caddy sets it).
    LEADS_IP_HMAC_KEY: str = Field(default="", description="HMAC key for lead IP hashing")
    TRUST_PROXY_HEADERS: bool = Field(default=False, description="Trust X-Forwarded-For from the edge proxy")

    JWT_PRIVATE_KEY: str = Field(..., description="RSA private key PEM for JWT signing")
    JWT_PUBLIC_KEY: str = Field(..., description="RSA public key PEM for JWT verification")
    JWT_ALGORITHM: str = "RS256"

    @field_validator("JWT_PRIVATE_KEY", "JWT_PUBLIC_KEY", "FIREBASE_PRIVATE_KEY", mode="before")
    @classmethod
    def _unescape_pem_newlines(cls, v: object) -> object:
        # env_file and .env transports deliver PEMs with literal \n
        # escapes — normalize to real newlines so PyJWT can parse them.
        return v.replace("\\n", "\n") if isinstance(v, str) else v
    JWT_ACCESS_TOKEN_TTL_MINUTES: int = 15
    JWT_REFRESH_TOKEN_TTL_DAYS: int = 7

    CALENDAR_LOCK_TIMEOUT_MS: int = 5000

    # Booking / pricing settings
    # FOUNDER DECISION (payment & commercial model): StayOS economics total
    # 12% of the accommodation amount, internally allocated 6% host-side +
    # 6% guest-side. The Guest-facing price is strictly all-inclusive — the
    # 12% is never added on top, never shown as a fee line, and never
    # exposed to the guest. PLATFORM_TOTAL_SHARE_PCT is the only rate the
    # canonical pricing engine (app.finance.commercial) may use.
    PLATFORM_TOTAL_SHARE_PCT: float = Field(default=0.12, ge=0.0, le=1.0)
    HOST_SIDE_SHARE_PCT: float = Field(default=0.06, ge=0.0, le=1.0)
    GUEST_SIDE_SHARE_PCT: float = Field(default=0.06, ge=0.0, le=1.0)

    # Phase 3 server-authoritative booking quotes. Bindable quotes are the
    # target contract; legacy unbound submissions remain accepted only while
    # the measured adoption cutoff has not been activated.
    BINDABLE_QUOTES_ENABLED: bool = Field(
        default=True,
        description="Expose and consume authenticated bindable booking quotes",
    )
    REQUIRE_BINDABLE_QUOTE: bool = Field(
        default=False,
        description="Reject unbound booking submissions with QUOTE_REQUIRED once activated",
    )
    LEGACY_BOOKING_COMPAT_ENABLED: bool = Field(
        default=True,
        description="Temporary compatibility path for clients that do not send quote_id",
    )
    QUOTE_ADOPTION_CUTOFF_ENABLED: bool = Field(
        default=False,
        description="Enable the measurable quote-adoption cutoff check for legacy submissions",
    )
    QUOTE_ADOPTION_WINDOW_DAYS: int = Field(
        default=7,
        ge=1,
        description="Rolling window used to measure quote-bound booking adoption",
    )
    QUOTE_REQUIRED_MIN_ADOPTION_PCT: float = Field(
        default=95.0,
        ge=0.0,
        le=100.0,
        description="Minimum quote-bound submission share required before QUOTE_REQUIRED activates",
    )

    # Manual payment collection destination (V1 Payment Policy Model A: guest pays
    # a real StayOS-controlled account). Defaults below match the values previously
    # hardcoded in app/payments/services.py verbatim (no behavior change) — they are
    # PLACEHOLDERS and must be overridden with StayOS's real account/number before
    # any real transaction; this session did not invent or source real values.
    PAYMENT_BANK_NAME_AR: str = Field(
        default="بنك مصر",
        description="Guest-facing Arabic bank name for manual transfer instructions.",
    )
    PAYMENT_BANK_NAME_EN: str = Field(
        default="Bank of Egypt",
        description="Guest-facing English bank name for manual transfer instructions.",
    )
    PAYMENT_ACCOUNT_NAME: str = Field(
        default="StayOS",
        description="Guest-facing account holder name for manual transfer instructions.",
    )
    PAYMENT_BANK_ACCOUNT_NUMBER: str = Field(
        default="1234567890123456",
        description="PLACEHOLDER — guest-facing bank account number for manual payment collection. Must be replaced with StayOS's real account before any real transaction.",
    )
    PAYMENT_VODAFONE_CASH_NUMBER: str = Field(
        default="01012345678",
        description="PLACEHOLDER — guest-facing Vodafone Cash number for manual payment collection. Must be replaced with StayOS's real number before any real transaction.",
    )
    CANCELLATION_FULL_REFUND_DAYS: int = Field(default=7, ge=0)
    CANCELLATION_PARTIAL_REFUND_DAYS: int = Field(default=3, ge=0)
    CANCELLATION_PARTIAL_REFUND_PCT: float = Field(default=0.5, ge=0.0, le=1.0)
    # V1 Cancellation & Refund Policy §1.2 — once the host accepts, the guest
    # has 24 hours to submit payment proof before the booking may be cancelled.
    PAYMENT_DEADLINE_HOURS: int = Field(
        default=24,
        ge=1,
        description="Hours the guest has to submit payment proof after host acceptance (V1 policy §1.2)",
    )
    # Airbnb benchmark: hosts have 24 hours to accept or decline a booking
    # request before it expires. The guest is notified and the inventory is
    # released back to the market.
    REQUEST_EXPIRATION_HOURS: int = Field(
        default=24,
        ge=1,
        description="Hours the host has to respond to a booking request before it expires (Airbnb benchmark)",
    )
    # V1 Cancellation & Refund Policy §2.2 — up to 3 proof rejections within
    # 48 hours of the first rejection, then the booking is cancelled.
    PAYMENT_PROOF_MAX_REJECTIONS: int = Field(default=3, ge=1)
    PAYMENT_PROOF_RESUBMISSION_WINDOW_HOURS: int = Field(default=48, ge=1)
    REFUND_PROCESSING_DAYS: int = Field(
        default=5,
        ge=0,
        description="Business days to process an approved refund; populates the {{refund_days}} notification placeholder (decided value, V1 Payment & Commission Policy)",
    )

    # Stay lifecycle timing — global defaults used until per-listing check-in
    # windows/access-release timing exist. Configuration point, not a
    # hardcoded assumption baked into business logic.
    DEFAULT_CHECK_IN_TIME: str = Field(
        default="15:00", description="Display-only default check-in time (HH:MM, listing-local)"
    )
    DEFAULT_CHECK_OUT_TIME: str = Field(
        default="11:00", description="Display-only default check-out time (HH:MM, listing-local)"
    )
    PRE_ARRIVAL_INFO_RELEASE_HOURS: int = Field(
        default=48,
        ge=0,
        description="Hours before check-in date that arrival/access instructions become visible to the guest",
    )

    @property
    def payment_proof_bucket(self) -> str:
        if not self.S3_PAYMENT_PROOF_BUCKET:
            raise ValueError(
                "S3_PAYMENT_PROOF_BUCKET is not configured. "
                "Payment proofs must be stored in a dedicated private S3 bucket (P0-3)."
            )
        return self.S3_PAYMENT_PROOF_BUCKET

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",")]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


settings = Settings()
