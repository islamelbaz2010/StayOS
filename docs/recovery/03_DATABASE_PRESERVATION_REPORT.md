# 03 — Database & Data Preservation Report (Phase 4)

Date: 2026-12-17 · No database was contacted. All schema claims are from the repository.

## 1. Migration chain — VERIFIED

- `alembic/versions/` contains 54 revision files, **single linear chain, single head**.
- Head = `054_marketing_leads` (computed programmatically: the only revision never referenced as a `down_revision`).
- Chain tail: `… 051_account_profile_r1 → 052_kyc_provider_fields → 053_support_conversations → 054_marketing_leads`.
- `054_marketing_leads`: revision `054_marketing_leads`, down_revision `053_support_conversations` — **consistent, no branching, no conflict**.
- `054` is **additive only**: creates schema `marketing` + new tables (`host_leads`, guest waitlist, events, notes per docstring). No existing table altered → low data-loss risk.
- `054` exists **only on the web-a2z lineage (PR #46)** — `git cat-file -e origin/main:alembic/versions/054_marketing_leads.py` fails; main's head is `053`.

## 2. Applied state on Railway — BLOCKED / UNKNOWN

- Whether Railway's DB has `alembic_version = 054_marketing_leads` cannot be verified without DB access.
- The marketing module (`src/app/marketing/*`) is wired into `main.py:243-244` on the integration branch; if deployed code runs without migration 054 applied, marketing endpoints will fail at runtime (table missing). Migration ordering is handled by deployment process, not verified here.

**Founder read-only checks** (Railway DB query UI):

```sql
-- current migration head
SELECT version_num FROM alembic_version;

-- marketing schema objects (empty result = 054 not applied)
SELECT table_schema, table_name FROM information_schema.tables
WHERE table_schema = 'marketing' ORDER BY table_name;

-- core data-preservation inventory (counts only, no PII)
SELECT 'auth.users' AS t, count(*) FROM auth.users
UNION ALL SELECT 'pms.units', count(*) FROM pms.units
UNION ALL SELECT 'reservation.reservations', count(*) FROM reservation.reservations
UNION ALL SELECT 'finance.payments', count(*) FROM finance.payments;
```

(Confirm exact schema/table names against `src/app/*/models.py` before running — names above follow the `pg_tables` schema list in `scripts/restore_verify.py:56`.)

## 3. Data domains reviewed — VERIFIED (schema level)

| Domain | Schema/table evidence | Risk notes |
|---|---|---|
| Users/accounts/roles | `auth.users` (seed scripts, auth models) | `is_active`, `role`, `kyc_status` gates — preserved |
| Staff permissions | `seed_acceptance_staff.py` inserts permission rows | role-group permissions in `src/app/auth/constants.py` |
| Listings/units | `pms.units` (PostGIS `coordinates`, `ST_MakePoint`) | PostGIS required — plain `pg_dump` SQL restores fine into a postgis image |
| Reservations/bookings | `reservation` schema | lifecycle untouched by integration |
| Payments/refunds/commission | `finance` schema | no financial code changed by any candidate branch |
| Host earnings/funds held/payouts | finance + host earnings APIs | mobile UI only *displays* API fields — no recalculation |
| Uploads/object storage | S3/MinIO buckets: listings, KYC, payment-proof (`infra` env, `src/app/shared/storage.py`) | **NOT covered by backup.py** — see report 04 |
| Marketing leads | `marketing.*` (new, 054) | additive; empty until used |

## 4. Data-loss risks — assessed

- **None introduced by the integration branch itself**: zero destructive migrations; 054 is additive; mobile delta is UI-only.
- **Deployment-ordering risk (ASSUMED→flag):** if the new API image deploys before `alembic upgrade head` runs, marketing endpoints 500. Standard expand-then-migrate ordering applies; not executable by this recovery.
- **Seed-script risk:** `seed_acceptance*.py`/`seed_staging.py` write `seed-*` users/listings and say "local/dev only"; `seed_qa.py` is guarded to `*_qa` DBs. None were executed.
- **dump.rdb at repo root** (untracked, local artifact) — not part of the repo; ignored.

## 5. Unknowns requiring founder action

1. Actual `alembic_version` on Railway prod/staging DBs.
2. Whether `seed-*`/`qa-*` users exist and are `is_active` (see SQL in report 02).
3. Whether Railway DB user has privileges for `CREATE SCHEMA marketing` (migration 054 needs it).
4. PostGIS extension presence on the Railway DB (units use geometry) — presumably yes since app runs, but unverified.

**No database changes were made. Expected and confirmed: none.**
