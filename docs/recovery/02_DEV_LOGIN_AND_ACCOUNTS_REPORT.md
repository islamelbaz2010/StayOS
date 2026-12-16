# 02 — Dev Login & Historical Accounts Report (Phase 3)

Date: 2026-12-17 · All file/line references verified on `recovery/makazoh-unified-integration`.

## 1. Historical Dev Login implementation — VERIFIED (still present)

Dev Login was **never removed**. It exists in three layers, all intact on the integration branch:

### Backend endpoint
`POST /api/v1/auth/dev-token` — `src/app/auth/router.py:467-495`.
- Issues a JWT token pair for an arbitrary `user_id` (`DevTokenRequest`, `src/app/auth/schemas.py:361`).
- **Current gate (VERIFIED):** `settings.ENVIRONMENT != "development" or not settings.DEV_TOKEN_ENABLED` → 404. So it works **only** when `ENVIRONMENT=development` AND `DEV_TOKEN_ENABLED=true`.
- User must exist and `is_active`; inactive/unknown → auth error.

### Web UI
`apps/web/app/[locale]/auth/login/page.tsx:14-19, 363-382`.
- `DEV_USERS` hardcodes 4 fixture IDs: `seed-admin-…0001`, `seed-staff-…0001`, `seed-host-…0002`, `seed-accept-gues-…0001`.
- Section renders **only when `!isFirebaseConfigured`** (Firebase env absent) — i.e., it self-hides on any env with Firebase configured.
- Calls `/auth/dev-token`; failure surfaces as an error message (endpoint 404 → "Dev login failed").

### Mobile UI
`apps/mobile/src/screens/LoginScreen.tsx:30-35, 60-68, 140-157, 261+`.
- `QA_ACCOUNTS` = same 4 seed IDs. Plus `EXPO_PUBLIC_DEV_GUEST_ID` + `EXPO_PUBLIC_ENABLE_DEV_LOGIN=1` path.
- Visibility gated by `src/lib/qa.ts:isQaLoginEnabled()` → `__DEV__` (Metro) or `EXPO_PUBLIC_QA_MODE=1` (dedicated QA EAS profile only; `preview`/`production` profiles never set it).
- Comment correctly notes dev-token 404s on production backends.

## 2. Which branch/commit introduced or changed it — VERIFIED

- Endpoint introduced in `8aa8985` ("backend(phase-1): deploy favorites, locations, similar listings and otp guard") — HISTORICAL, predates all current PRs.
- `cc2bfa4` "fix(auth): require DEV_TOKEN_ENABLED opt-in" — added the explicit flag (on main).
- **`90854e9` "infra: production fixes, QA seed, Hostinger compose spec" (2026-11-01, PR #46 only, NOT in main)** tightened the environment gate from `ENVIRONMENT in (development, staging)` to `ENVIRONMENT == "development"` only, and added `scripts/seed_qa.py` + `docker-compose.prod.yml`.
- **Consequence (VERIFIED):** on any Railway env running `ENVIRONMENT=staging`, `/auth/dev-token` now 404s even with `DEV_TOKEN_ENABLED=true`. The handoff doc claim "reachable on deployed env" (`docs/RELEASE_TECHNICAL_HANDOFF.md:303`) is **stale relative to PR #46**.

## 3. Old test accounts — VERIFIED (documented in code/scripts/docs)

Two generations of deterministic fixture accounts:

| Account | ID | Phone | Role | Source |
|---|---|---|---|---|
| Acceptance Guest | `seed-accept-gues-0000-000000000001` | `+201000000001` · `acceptance-guest@stayos.test` | guest | `scripts/seed_acceptance_guest.py` |
| Host (Omar Hassan, KYC verified) | `seed-host-0000-0000-000000000002` | `+20100000002` (seed_staging) | host | `scripts/seed_acceptance.py`, `seed_staging.py` |
| Admin | `seed-admin-0000-0000-000000000001` | `+20100000001` | admin | `seed_staging.py` |
| Staff | `seed-staff-0000-0000-000000000001` | `+201000000004` | staff (+permissions) | `scripts/seed_acceptance_staff.py` |
| Legacy guest | `seed-guest-000-0000-000000000003` | `+20100000003` | guest | `seed_staging.py`/`seed_acceptance.py` |

Newer QA-generation accounts (`scripts/seed_qa.py`, **refuses non-`*_qa` DBs** — VERIFIED guard):
`qa-guest-…0001`, `qa-host-…0002`, `qa-admin-…0003`, `qa-staff-…0004`, `qa-field-…0005`, phones `+201500000001`–`005`.

Documented in `docs/RELEASE_TECHNICAL_HANDOFF.md` §7 (lines ~187–197, 303, 396–398) — marked staging-only.

## 4. Authentication paths for old accounts — VERIFIED

- `/auth/otp/send` + `/auth/otp/verify` → Akedly V1.2 (PoW challenge solved server-side; Turnstile NOT integrated — `services.py:65-67`). Real SMS OTP; no static/test OTP bypass found in code (grep for bypass/fixed code: none).
- `/auth/firebase` → Firebase ID-token auth (env-gated by `FIREBASE_*` settings).
- `/auth/login` + `/auth/register` → email+password (works on deployed env per handoff §12).
- `/auth/dev-token` → the dev path above.

## 5. Environment conditions — VERIFIED

| Env | `ENVIRONMENT` | `DEV_TOKEN_ENABLED` | dev-token |
|---|---|---|---|
| Local dev | `development` | `true` (`.env.example:12`) | works |
| Railway staging (ASSUMED `staging`) | `staging` | n/a | **404 after PR #46** |
| Railway "dev" if `ENVIRONMENT=development` | `development` | must be `true` | works |
| Production | `production` | anything | **always 404** |

`.env.staging.example:8-10` still says "Required for POST /auth/dev-token (mobile QA login)" with `DEV_TOKEN_ENABLED=true` — **now inaccurate** post-#46 unless that env's `ENVIRONMENT` is literally `development`.

## 6. Can the actual Railway users be verified? — BLOCKED

No Railway/DB access exercised. Cannot confirm which seed users exist in the Railway DB or their `is_active` flags.

**Read-only SQL for the founder** (run via Railway DB query UI — returns metadata only, no secrets):

```sql
SELECT id, phone_number, display_name, role, is_active,
       kyc_status, created_at, updated_at
FROM auth.users
WHERE id LIKE 'seed-%' OR id LIKE 'qa-%'
   OR phone_number LIKE '+2010%' OR phone_number LIKE '+2015%'
ORDER BY created_at;
```

(Adjust schema/table names if `auth.users` differs — verify against `src/app/auth/models.py` first.)

## 7. Safe restoration path for old accounts — RECOMMENDATION

Dev Login itself needs **no code change** — it is intact and correctly restricted. To let the founder test historical accounts:

1. **Preferred:** run the stack locally (`docker-compose.yml` dev) or an isolated Railway *development* environment cloned from staging, set `ENVIRONMENT=development` + `DEV_TOKEN_ENABLED=true`, restore/seed the `seed-*` accounts there. The web Dev Login buttons and mobile QA buttons work unchanged.
2. **Do NOT** set `ENVIRONMENT=development` or `DEV_TOKEN_ENABLED=true` on the public staging/production Railway services — that would expose token minting publicly (explicitly prohibited).
3. If the founder wants dev login on the existing deployed staging, that requires a founder decision + a non-public protection (e.g., IP allowlist / separate QA service) — flagged as FOUNDER ACTION REQUIRED.
4. Historical accounts themselves: verify existence with the SQL above before seeding anything. `seed_qa.py` is safe-by-design (QA-DB-only guard) but targets `qa-*` IDs, not the historical `seed-*` accounts; `seed_acceptance*.py`/`seed_staging.py` say "local/dev only" — do not run against Railway production.

## 8. Security assessment — VERIFIED

- No weakening of production auth introduced by this recovery.
- Dev-token is triple-gated (env literal + explicit flag + active user) and 404s everywhere except `ENVIRONMENT=development`.
- Web UI self-hides when Firebase is configured; mobile UI is dev/QA-profile only.
- Seed scripts contain no passwords/OTP secrets — accounts authenticate via OTP/Firebase/dev-token, not passwords.
