# MAKAZOH — Recovery Documentation Index

**Current verified project position (2026-12-17):**

- Integration branch: `recovery/makazoh-unified-integration`
- Base: `redesign/web-a2z` @ `50a4b17` (PR #46 — newest work, 2026-11-05)
- Plus: complete `apps/mobile` delta from `redesign/airbnb-design-language` @ `c91b623` (contains all of PR #44 + PR #45's mobile work)
- Result: **every commit of PRs #44, #45, #46 is preserved**; PR #45's web files intentionally superseded by PR #46's spec-measured redesign.
- Test state (re-verified after founder-review closure): backend **1705/1705** pytest + mypy clean (195 files, verified under sentry-sdk 2.66.1 **and** 3.1.0) · web vitest **250/250 full suite** + `tsc` clean + `next build` all routes · mobile tsc clean + jest **15/15** (unchanged since verified).
- CI review-closure fixes: sentry-sdk 3.x mypy break, markdown-lint bare URL, 2 CodeQL unused-var findings — all resolved; Alembic "unused global" findings confirmed false positives (required migration metadata) — all 4 review threads replied to and resolved on PR #47.
- Production: **untouched** — no deploys, no DB writes, no DNS/Railway/Vercel changes.

## Reports

| File | Phase | Contents |
|---|---|---|
| `00_PROJECT_STATE_SNAPSHOT.md` | 0 | Verified repo/branch/PR/CI state vs. the brief's assumptions |
| `01_CHANGESET_INVENTORY.md` | 1 | File-level reconciliation of #44/#45/#46 + integration rationale |
| `02_DEV_LOGIN_AND_ACCOUNTS_REPORT.md` | 3 | Dev Login implementation, historical seed accounts, safe restore path |
| `03_DATABASE_PRESERVATION_REPORT.md` | 4 | Alembic chain audit (head `054_marketing_leads`), read-only SQL for founder |
| `04_BACKUP_RESTORE_REPORT.md` | 5 | Backup tooling audit; scheduler exit-code bug **fixed**; object-storage gap |
| `05_INFRASTRUCTURE_READINESS.md` | 6 | Compose/Hostinger readiness; GHCR image gap; env guard warning |
| `06_REGRESSION_TEST_REPORT.md` | 7 | Exact commands, counts, the date-bomb fix, honest limits |
| `07_FINAL_RELEASE_CANDIDATE_REPORT.md` | 9 | Final RC declaration + founder action list |

## Founder actions required (summary)

1. Review & decide on the draft PR — **do not merge without approval**.
2. Run the read-only SQL in report 02 to verify historical `seed-*` accounts exist/are active on Railway.
3. Decide Dev Login strategy for account testing (isolated dev env recommended — see report 02 §7).
4. Run read-only SQL in report 03 to confirm `alembic_version` on Railway DBs before any deploy of this branch.
5. Before any future Hostinger migration: resolve GHCR image publishing, object-storage backups, `restore_verify.py` in image, dev-env guard (report 05).

## Verified vs. assumed

- **VERIFIED:** all SHAs, PR states, CI status, file divergences, migration chain, test results, code-level security gates.
- **HISTORICAL:** PR-body QA claims (browser QA, mobile QA) — not re-executed live.
- **BLOCKED:** Railway deployment revision, production DB contents, Vercel prod alias, physical-device QA.
