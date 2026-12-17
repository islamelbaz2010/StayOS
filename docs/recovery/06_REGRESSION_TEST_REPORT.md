# 06 — Regression & Product Validation Report (Phase 7)

Date: 2026-12-17 · Branch: `recovery/makazoh-unified-integration`

## Commands run and results — VERIFIED

| Suite | Command | Result |
|---|---|---|
| Backend tests | `.venv/bin/python -m pytest tests -x -q` | **1705 passed**, 0 failed; coverage **80.45%** (gate: 80%) — rerun after review-closure fixes |
| Backend typecheck | `.venv/bin/python -m mypy src/` | **clean — 195 files, 0 errors**; also verified clean against sentry-sdk **3.1.0** (the version CI resolves via unpinned `>=1.39.0`) |
| Backend lint | `ruff check` on changed files | clean |
| Web typecheck | `cd apps/web && npx tsc --noEmit` | **clean** (exit 0) |
| Web unit tests | `cd apps/web && npm test` (vitest run) | **27 files / 250 tests — ALL PASS** (full suite rerun after date-bomb fix; earlier 249+1fail → fix → full rerun green) |
| Web build | `cd apps/web && npm run build` (next build) | **success** — all ~68 `[locale]` routes compiled; ESLint warnings only (pre-existing `<img>` usage, fonts, one exhaustive-deps) |
| Mobile typecheck | `cd apps/mobile && npx tsc --noEmit` | **clean** (exit 0) |
| Mobile unit tests | `cd apps/mobile && npm test` (jest) | **15/15 pass**, 5 suites (~62s) |
| New regression tests | `pytest tests/test_backup_scheduler.py` | **4/4 pass** (included in the 1705) |
| Migration consistency | programmatic scan of `alembic/versions/*.py` | single head `054_marketing_leads`, linear chain, no branches |

## The one test failure — root cause & fix — VERIFIED

`app/[locale]/host/listings/[unitId]/availability/availability.test.tsx` → "submits canonical uppercase rule payload" hardcoded `2026-11-01`/`2026-11-05` while the form enforces `min=<today>` (2026-12-17) → native constraint validation blocked submit → `mutateAsync` never called. **Pre-existing date-bomb on web-a2z** (file from commit `8c89517`, untouched by mobile merge; would fail on the base branch too).

Fix: test now derives dates via the existing `iso(offset)` helper (`iso(10)`/`iso(14)` — always future). Re-run: **5/5 pass**. No production code touched; assertion payload unchanged in structure.

## Coverage vs. required validation areas

- **Web surfaces** (landing, search/filters, listing detail, booking, auth, guest, host dashboard/bookings/earnings, admin, staff, payments/proof, reports, settings, AR RTL/EN LTR, responsive): typecheck + build + unit tests pass; the 68-route build output enumerated above confirms all routes compile. **Visual/RTL/responsive browser QA was performed by PR #46 author (claimed in PR body + `WEB_REDESIGN_QA_REPORT.md`) — HISTORICAL claim, not re-verified in a browser in this session.** No live-API browser pass was executed (no staging credentials exercised).
- **Mobile** (build/TS/Jest, guest+host flows, earnings/payout display, AR/EN, API compatibility): tsc clean, 15/15 jest. Host earnings screen is display-only over existing API fields — **financial values remain backend-canonical** (no client-side recomputation introduced; diff reviewed).
- **Backend** (auth, RBAC, booking lifecycle, payments, refunds, commission, earnings, funds held, payouts, listings, search, uploads, constraints, migrations, worker/beat): 1705 tests pass including finance/bookings/auth suites; **zero backend business-logic files changed** by the integration (delta = marketing module already on base + scripts/docs).
- **Financial invariants:** VERIFIED by file-level diff — no `payments/`, `reservations/`, `finance`-related service files touched; mobile earnings screen renders API-provided amounts only.
- **Design invariants:** CI lime `#84CC16` palette preserved (mobile `theme.ts` from c91b623 uses CI palette per PR #45; web tokens per PR #46 spec). No Airbnb branding/assets introduced.

## Not verified (honest limits)

- No browser/device E2E against a live API (would need running backend + DB).
- No physical-device mobile QA — jest/tsc only.
- `infra-qa` workflow not re-run locally (requires Docker/Linux); it passed on the base head `50a4b17` and the integration adds no infra-file changes beyond `scripts/` + tests.
- ~~Full web vitest suite was not re-run~~ — **CLOSED**: full suite rerun post-fix, 250/250 (see table).

## Review-closure addendum (2026-12-17, second pass)

CI on the first RC push exposed two failures, both fixed on this branch:

1. **`build-docs` (markdown-lint MD034):** bare URL in `docs/recovery/00_PROJECT_STATE_SNAPSHOT.md` → wrapped in `<>`.
2. **Backend mypy:** `src/app/security/sentry.py` used `profiles_sample_rate`, removed in sentry-sdk 3.x (CI resolves `sentry-sdk>=1.39.0` → 3.1.0). Replaced with `profile_lifecycle="trace"` + `profile_session_sample_rate=0.2` — valid options in both sentry-sdk 2.x and 3.x; mypy verified clean under **both** 2.66.1 and 3.1.0.
3. **CodeQL PR comments:** unused `locale` (host-leads page) and unused `waitFor` import (DestinationSuggestions test) — both removed. Alembic `revision`/`down_revision`/`branch_labels`/`depends_on` "unused global variable" findings are **FALSE POSITIVES** — required Alembic module metadata, identical pattern in all 54 migrations (~300 pre-existing open alerts of the same rule repo-wide); migration metadata left untouched per Alembic's dynamic discovery.
