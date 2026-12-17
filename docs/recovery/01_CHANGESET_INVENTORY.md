# 01 — Changeset Inventory & Integration Plan (Phase 1)

Date: 2026-12-17 · Baseline: `origin/main` = `57f6da0`

## 1. Source branches analyzed

| Branch | PR | Commits ahead of main | Role |
|---|---|---|---|
| `redesign/web-a2z` | #46 | 38 | Web redesign A–Z + backend/infra additions (marketing leads, backup, Hostinger prep) |
| `redesign/airbnb-design-language` | #45 | 3 | Airbnb design language: 50 web files (superseded) + 10 mobile files (unique) |
| `fix/host-bookings-earnings-ui` | #44 | 2 | Mobile-only Host Bookings/Earnings fixes — fully contained in #45 branch |
| `product-completion-review` | — | 0 | Stale; nothing to recover |

## 2. Unique-vs-duplicate-vs-conflicting analysis — VERIFIED

### Present only in PR #44 / #45 (must preserve): mobile work
Exactly 10 files, all under `apps/mobile/` (web-a2z mobile tree ≡ main):

| File | Change origin |
|---|---|
| `apps/mobile/src/components/ListingCard.tsx` | c91b623 (design language) |
| `apps/mobile/src/components/UI.tsx` | c91b623 |
| `apps/mobile/src/lib/i18n.ts` | c91b623 (+EN/AR strings) |
| `apps/mobile/src/lib/theme.ts` | c91b623 (CI palette) |
| `apps/mobile/src/lib/types.ts` | c91b623 |
| `apps/mobile/src/screens/BookingScreen.tsx` | c91b623 |
| `apps/mobile/src/screens/HomeScreen.tsx` | c91b623 |
| `apps/mobile/src/screens/ListingDetailScreen.tsx` | c91b623 |
| `apps/mobile/src/screens/PaymentScreen.tsx` | c91b623 (+ e2ecc69/98b5e8d lineage) |
| `apps/mobile/src/screens/host/HostEarningsScreen.tsx` | e2ecc69 + 98b5e8d + c91b623 — Host earnings funds-held/payout detail (+195 lines) |

Mobile delta vs main: **10 files, +391 / −110**. This is the ONLY work in PRs #44/#45 not already represented in PR #46.

### Present only in PR #46 (must preserve)
Everything else in the `main..web-a2z` diff: 110 `apps/web` files, 12 `src/` backend files, 11 `infra/`, 8 `deploy/`, 4 `tests/`, 4 `scripts/`, 1 alembic migration, CI/env/docs files. Total ≈ 160 files.

### Duplicated / superseded
- All 50 web files touched by `c91b623` are also touched by `web-a2z`. PR #46 is the later, spec-measured redesign of the same Airbnb-reference direction on the same locked CI palette → **PR #45's web changes are superseded, not lost** (design intent preserved and extended by #46).
- PR #44's 2 commits are ancestors of PR #45 → no separate integration needed.

### Conflicts
- **Zero file-level conflicts** for the planned integration: the mobile delta is disjoint from every file web-a2z touched.
- No business-logic, financial, auth, or schema conflicts identified between the mobile delta and web-a2z (mobile screens consume the same API contracts; web-a2z explicitly did not change API contracts — to be re-verified in Phase 7).

## 3. File classification of the integrated changeset

### From `web-a2z` (PR #46), grouped:

| Category | Files / areas |
|---|---|
| 1. Web UI/UX | 110 files under `apps/web/` — `app/[locale]/**` routes (53), `components/**` (51), `lib`, `messages` (EN/AR), `tailwind.config.ts`, redesign QA scripts |
| 3. Backend API | `src/app/marketing/{router,services,models,schemas,constants}.py` (new host-leads/marketing module), `src/app/main.py`, `src/app/auth/router.py`, `src/app/config.py`, `src/app/security/{client_ip,rate_limit}.py`, `src/app/shared/storage.py` |
| 5. DB schema/migrations | `alembic/versions/054_marketing_leads.py` (new) |
| 8. Storage/uploads | `src/app/shared/storage.py`, `tests/test_storage_signing_region.py`, `scripts/sync_bucket_cors.py` |
| 9. Infrastructure/deploy | `infra/docker/{api,web}/Dockerfile`, `infra/postgres/init-dbs.sh`, `infra/proxy/Caddyfile`, `infra/coming-soon/**`, `deploy/coming-soon/**`, `deploy/RUNBOOK.md`, `docker-compose.prod.yml`, `.github/workflows/infrastructure-qa.yml`, `.env.example`, `.env.staging.example` |
| 10. Tests/QA | `tests/test_{auth,marketing_leads,marketing_router,storage_signing_region}.py`, `WEB_REDESIGN_{COVERAGE,DESIGN_SYSTEM,QA_REPORT}.md` |
| 11. Documentation | `docs/handoff/{ENVIRONMENT_VARIABLES_REFERENCE,HOSTINGER_DEPLOYMENT}.md`, `docs/marketing/LAUNCH_KIT.md` |
| Other | `scripts/{backup.py,backup_scheduler.py,seed_qa.py}` |

### From airbnb branch (PRs #44+#45), grouped:

| Category | Files |
|---|---|
| 2. Mobile UI/UX | the 10 `apps/mobile/` files above — listing cards, theme/i18n/types, booking/home/detail/payment screens, host earnings detail |
| (embedded) Host earnings/financials display | `HostEarningsScreen.tsx` — funds-held per-booking line, refunded badge, payout breakdown (display-only; consumes existing API fields) |

## 4. Explicitly checked — NOT changed by any candidate branch

- `apps/mobile` on web-a2z: identical to main (0 files).
- Booking lifecycle / payment state machine / commission / refund math: PR #46 body declares invariants untouched; backend diff contains no booking/payment/refund service files (verified by file list — no `bookings`, `payments`, `refunds`, `earnings` service modules in the `src/` delta). Final confirmation in Phase 7 tests.
- `product-completion-review`: 0 commits ahead of main → nothing to integrate.

## 5. Recommended integration sequence — DECIDED

1. Create `recovery/makazoh-unified-integration` from `origin/redesign/web-a2z` (`50a4b17`).
2. `git checkout origin/redesign/airbnb-design-language -- apps/mobile` → stages the complete, lossless mobile delta (PR #44 + mobile half of PR #45).
3. Single integration commit documenting provenance.
4. Rationale: web-a2z is the newest head (2026-11-05), contains PR #46's full scope plus backend/infra work; the mobile delta is file-disjoint so no merge machinery or conflict resolution is required; every commit of #44 and #45 is thereby preserved (mobile tree = exact result of those commits applied on identical base).

No cherry-picking of `c91b623` (it would drag its 50 superseded web files). No merge of airbnb branch (would create a meaningless web merge). Tree-checkout of `apps/mobile` only.
