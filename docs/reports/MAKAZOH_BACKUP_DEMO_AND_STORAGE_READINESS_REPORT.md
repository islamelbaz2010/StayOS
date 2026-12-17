# MAKAZOH — Backup, Demo Access & Storage Readiness Report

Date: 2026-12-17 · Branch: `recovery/makazoh-unified-integration` · HEAD at execution: `0f2a29e` (+ uncommitted→committed demo-auth change)
Scope: approved production backup + isolated restore, temporary demo-auth compatibility, storage inventory, RustFS migration readiness. No merge, deploy, env change, migration, or DNS action performed.

---

## A. Executive summary

- ✅ **Backup gate CLOSED.** Real production `pg_dump -Fc` executed via `railway ssh` (exit 0, 2,839,810 bytes, valid PGDMP v1.16), SHA-256 recorded, and **fully restored into an isolated local PostgreSQL 18.4** with zero errors — `alembic_version=053_support_conversations`, 18 schemas / 94 tables, row counts identical to production.
- ✅ **Temporary demo auth implemented** (smallest safe change): `/auth/dev-token` now works in `staging` **only for an explicit server-side allowlist of the 10 documented seed/QA IDs**, keeps working unrestricted in `development`, and always 404s in `production`. Rate-limited (30/5min/IP). No client changes needed — web/mobile QA panels keep working unchanged after deploy.
- ⚠️ **Remaining blockers:** KYC/payment-proof Tigris credentials are invalid (`SignatureDoesNotMatch`) — KYC upload/view broken on demo; presigned PUT unverified; PR #47 still unmerged pending founder approval.
- Project is **safer**: first verified backup+restore exists; impersonation surface shrinks from "any active user" to "10 demo IDs, staging only, rate-limited".

## B. Backup and restore evidence — VERIFIED

| Item | Value |
|---|---|
| Command | `railway ssh --service Postgres -- 'pg_dump -Fc "$DATABASE_URL"' > makazoh_20261217_070036.dump` (single-quoted remote command; run from linked repo dir) |
| Window | 2026-12-17 05:00:36Z → 05:00:43Z (7s) |
| Exit code | 0 |
| File | `~/makazoh-backups/makazoh_20261217_070036.dump` — 2,839,810 bytes |
| Format | PostgreSQL custom dump v1.16-0, gzip (verified via `file` + magic `PGDMP`) |
| SHA-256 | `11df9c84240721ee1d147cc4d8eee0dbc966eba001a1c7cfa7ca01b80f75ba67` |
| `pg_restore --list` | 427 TOC entries, dumped from PG 18.6 (Postgres.app PG18.4 tools) |
| Restore | `pg_restore --no-owner --no-privileges` → local PG **18.4** cluster, exit 0, **0 errors** |
| Restored DB | `makazoh_restore_verify` on `127.0.0.1:55432` (isolated cluster `~/makazoh-backups/pg18_restore_cluster`, trust auth, port 55432 only) |
| alembic_version | `053_support_conversations` — matches live |
| Extensions | plpgsql, btree_gist, fuzzystrmatch, pg_trgm, **postgis + postgis_topology + tiger_geocoder**, uuid-ossp — all restored |
| Schemas / tables | 18 / 94 |
| Row counts (restored = production) | auth.users 40, pms.unit_photos 70, booking.bookings 54, auth.kyc_documents 17 |
| Limitations | Local server is PG 18.4 vs prod 18.6 (minor-version diff, dump/restore compatible); restore used `--no-owner` (roles not recreated — fine for verification); Postgres.app PG18 used instead of `brew postgresql@18` (source build was too slow; brew install aborted, nothing installed) |
| Retention | Keep `~/makazoh-backups/` private; recommend off-machine copy (encrypted) + repeat before any migration/cutover. Do NOT commit to git. |

**Backup gate: CLOSED.** A successful dump is not a restore — both are now proven.

## C. Temporary demo authentication — IMPLEMENTED on recovery branch

**Design (minimal, temporary, staging-only):**

- `src/app/config.py`: new `DEV_TOKEN_ALLOWED_USER_IDS` — comma-separated exact IDs, **defaults to the 10 documented demo accounts** (no env change needed at deploy):
  `seed-admin-…001`, `seed-staff-…001`, `seed-host-…002`, `seed-accept-gues-…001`, `seed-guest-000-…003`, `qa-guest-…001`, `qa-host-…002`, `qa-admin-…003`, `qa-staff-…004`, `qa-field-…005` (full IDs in config.py; sourced from `scripts/seed_*.py` — VERIFIED, not invented).
- `src/app/auth/router.py` `dev_token()`: `DEV_TOKEN_ENABLED=false` → 404; `ENVIRONMENT=staging` → user_id must be in allowlist else 404; `ENVIRONMENT=development` → unrestricted (local dev); **all other environments (production/test) → 404 unconditionally**.
- `src/app/security/rate_limit.py`: new `dev_token_rate_limit` — 30 req / 300 s per client-IP+path, applied as route dependency.
- **No web/mobile changes required** — both call the same endpoint with the same IDs.
- **No secrets in clients** — allowlist is server-side config.
- **No privilege escalation** — role comes from DB user record; client cannot supply role.

**Security posture vs. before:** impersonation surface reduced from *any active user ID* (public) → *10 demo accounts, staging env only, flag-gated, rate-limited, audit-logged by existing middleware*. Real users cannot be impersonated (their UUIDs are not in the list). Demo accounts remain fully usable — founder requirement preserved.

**Tests (all passing, `tests/test_auth.py`):**
- staging + allowlisted ID → 200 ✅ (new)
- staging + non-allowlisted UUID → 404 ✅ (new)
- staging + empty allowlist → 404 ✅ (updated existing)
- production + allowlisted ID → 404 ✅ (new)
- production + flag → 404 ✅ (existing)
- development + flag → 200 ✅ (existing)
- flag off → 404 ✅ (existing)
- inactive/unknown user → 401 ✅ (existing)
- `tests/conftest.py`: added `client.eval → 0` to redis mock (rate-limit deps now exercised under non-test ENVIRONMENT monkeypatching)
- Suite run: `test_auth.py + test_marketing_leads.py + test_security.py + test_hardening_coverage.py` → **106 passed**

**Removal plan before commercial launch (documented):**
1. Replace demo login with real auth (Google/Apple/OTP — separate workstream).
2. Delete `dev_token()` route + `dev_token_rate_limit` + `DEV_TOKEN_ALLOWED_USER_IDS`/`DEV_TOKEN_ENABLED` config fields.
3. Remove dev-login UI: web `apps/web/app/[locale]/auth/login/page.tsx` dev panel (`DEV_USERS` block), mobile `LoginScreen.tsx` QA panel + `apps/mobile/src/lib/qa.ts`.
4. Verify: `curl -X POST $API/api/v1/auth/dev-token -d '{"user_id":"seed-…"}'` → 404 in production.
5. Retire seed/QA accounts via approved cleanup (separate process).

## D. Storage inventory

| Asset | DB refs | Tigris objects | Access | Display status |
|---|---|---|---|---|
| Listing photos — modern (s3://) | 6 | 6 present in `stayos-listing-media-9-mg23` | AWS_* creds work (list+HEAD verified) | ✅ presigned GET verified (206, both signing regions) |
| Listing photos — legacy seeds | 64 | 0 (never uploaded) | n/a — `url` column holds Unsplash https | ✅ renders via external URL (HTTP 200 verified; allowlist includes images.unsplash.com) |
| Avatars | 4 | 8 objects under `avatars/` | same bucket/creds | ✅ |
| KYC documents | 17 records, ~34–51 expected objects (front+back+selfie keys) | **UNKNOWN — BLOCKED** | dedicated `S3_KYC_*` creds → `SignatureDoesNotMatch` on List/Head/Get (all regions/styles); AWS creds → AccessDenied | ❌ **broken on demo** — presigned PUT/GET will fail |
| Payment proofs | 0 refs | **UNKNOWN — BLOCKED** (same credential failure) | dedicated `S3_PAYMENT_PROOF_*` creds → SignatureDoesNotMatch | ⚠️ would fail if used; feature unused so far |
| cms.media | 0 | n/a | — | — |

**Bucket names (VERIFIED via Railway vars):** listings `stayos-listing-media-9-mg23`, kyc `indexed-piggybank-xq6yf5j`, proofs `optimized-shoebox-wufbvp6` — each bucket-scoped credential set.

**New VERIFIED defect:** KYC and payment-proof Tigris tokens are invalid/expired/mis-scoped → `src/app/kyc/services.py` uploads and document-image presigned URLs fail on the live demo. Founder action: regenerate bucket tokens in Tigris, update Railway vars (env change requires approval + api restart).

## E. Hostinger/RustFS migration readiness

`docs/handoff/HOSTINGER_DEPLOYMENT.md` remains accurate; amendments required:

1. **Pre-migration:** ✅ backup+restore now proven — repeat dump immediately before cutover.
2. **Credentials first:** fix KYC/proof Tigris tokens → inventory objects → THEN plan sync. Until then KYC/proof migration is BLOCKED.
3. **Listings bucket:** 16 objects (5.86 MB) → `rclone sync`/`aws s3 sync` Tigris→rustfs bucket; verify per-key HEAD.
4. **64 external-URL photos:** optional re-host — download Unsplash sources → upload to rustfs → update `pms.unit_photos` (founder-approved content change; NOT required for demo).
5. **KYC/proofs:** private buckets on rustfs, presigned-only access, same key layout (`kyc/<user>/<doc>/front.jpg` etc.).
6. **Env changes at cutover:** `S3_ENDPOINT_URL`→rustfs internal/external URL, `S3_REGION` (auto or rustfs region), `S3_ADDRESSING_STYLE=path` if MinIO-style single-host (verify — rustfs supports virtual-host style too), per-bucket creds.
7. **Preserve:** `pms.unit_photos` ordering (`display_order`, `is_cover`, captions), moderation states, DB `s3://`/`url` values unchanged (keys identical → zero DB writes needed if key layout preserved).
8. **Rollback:** Tigris buckets untouched until post-cutover acceptance; revert `S3_*` vars.
9. **KVM sizing:** measured ~1.27 GB RAM → KVM 2 adequate for demo.
10. **Mobile:** new APK build with `EXPO_PUBLIC_API_URL=https://api.makazoh.com` required at DNS cutover (current APK points to Railway URL — still valid until Railway decommissioned).

## F. S3 signing status

- **VERIFIED:** presigned GET (`get_object`, Range) on existing listing object → HTTP 206 with `region_name=ams` AND `auto`. GET signing is region-insensitive here.
- **VERIFIED (code):** PR #47 `_s3_signing_region()` returns `S3_REGION` → else `auto` for custom endpoints → else `AWS_REGION`/`auto`; `S3_ADDRESSING_STYLE` configurable (default `virtual`).
- **NOT VERIFIED:** presigned PUT (upload path) — requires a production-bucket write; not authorized. The earlier "uploads broken on main" claim is UNPROVEN for PUT (GET works under old signing too).
- **Required future test (needs approval):** presign PUT to scratch key → upload 1-byte file → HEAD → delete. Alternatively test against a non-prod rustfs instance during Hostinger rehearsal — preferred (zero prod writes).

## G. PR #47 status

- HEAD `0f2a29e`→ now includes demo-auth commit (will be new SHA after commit/push); base `main@57f6da0`; OPEN/DRAFT/MERGEABLE; all checks were green at last fetch.
- **Included now:** staging allowlist dev-token + rate limit + tests + conftest fix.
- **Remaining release blockers:** (1) founder approval to merge; (2) post-merge `alembic upgrade head` (054); (3) worker/beat repoint to `main`; (4) KYC/proof credential fix (independent); (5) optional PUT signing verification.
- Rollback: additive migration + revert deploy; dev-token allowlist is env-overridable (`DEV_TOKEN_ALLOWED_USER_IDS=""` disables staging access instantly without redeploy? — settings read at boot → requires restart; document).

## H. Founder approvals still required

1. Commit/push this branch update (done locally — push triggers CI only, no deploy).
2. Merge PR #47 timing.
3. Run `alembic upgrade head` post-merge.
4. Regenerate Tigris KYC/proof bucket tokens + update Railway vars.
5. Optional: controlled PUT signing test (prefer rustfs rehearsal instead).
6. Hostinger purchase + cutover (later phase).

---

*Evidence labels: VERIFIED = executed this session; PREVIOUSLY VERIFIED = earlier session, unchanged inputs; BLOCKED = attempted, prevented by permissions/credentials.*
