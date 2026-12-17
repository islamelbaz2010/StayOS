# MAKAZOH — PR #47 Final Merge Readiness & Release Safety Review

Date: 2026-12-17 · Reviewer: Devin (read-only gate review) · No merge/deploy/migration/env change performed.

---

## 1. Executive decision

# ✅ GO — CONDITIONAL on the documented execution sequence below.

PR #47 is **safe to approve for merge** under this exact order:

1. **Pre-merge:** run `alembic upgrade head` (054) against Railway Postgres — additive-only, old API unaffected, eliminates the post-deploy failure window entirely.
2. **Merge PR #47** → Vercel auto-deploys web, Railway `stayos-demo` auto-deploys API.
3. **Post-deploy smoke** (~10 min): `/health`, dev-token login all 4 roles (web+mobile), `/admin/leads`, presigned upload test.
4. **Later (non-blocking):** repoint worker/beat `product-completion-review`→`main`; set `TRUST_PROXY_HEADERS=true`, `LEADS_IP_HMAC_KEY`; fix Tigris KYC/proof creds.

Demo/Training continues working through the merge with **zero environment-variable changes** (allowlist defaults are compiled into the code; `DEV_TOKEN_ENABLED=true` and `ENVIRONMENT=staging` are already set on Railway).

## 2. Live GitHub/PR state — VERIFIED (fetched this session)

| Field | Value |
|---|---|
| Repo | `islamelbaz2010/StayOS` |
| PR #47 | OPEN · DRAFT · MERGEABLE · mergeStateStatus CLEAN |
| Head | `c986fb65a8e1018d9920b68638441fdbf7aeb082` (= pushed demo-auth commit; latest) |
| Base | `main@57f6da0f6c180e675e225277a6c1f52171824fc0` |
| Commits | 52 ahead / 0 behind · 100 files · +2,812/−1,140 |
| CI on head | **11/11 SUCCESS** (Backend lint/type/security/test, Frontend lint/type/build, Python+JS CodeQL, Secrets scan, Dependency Review, build-docs, Vercel, Vercel Preview Comments) |
| Review threads | **0 unresolved** (GraphQL verified) |
| Reviews | COMMENTED only (CodeQL + founder) — no approvals, no change requests, `reviewDecision` empty |
| PR #46 | contained entirely in #47 (verified previously) |

## 3. Local worktree state — VERIFIED

- Branch `recovery/makazoh-unified-integration` @ `c986fb6` = remote head (in sync, nothing unpushed).
- Pre-existing uncommitted items preserved untouched: deleted handoff files (`D`), untracked docs/assets (`.qa-screenshots/`, xlsx/docx/png, `Handoff/`, `dump.rdb`, CSV). None affect the PR.
- This report file created locally; committed locally, **not pushed** (per stop conditions).

## 4. Demo authentication security review — VERIFIED (code at `c986fb6`)

| Check | Result |
|---|---|
| Staging allowlist exact-match | ✅ `request.user_id in allowed` set built from `DEV_TOKEN_ALLOWED_USER_IDS.split(",")` with strip — exact IDs only |
| Production always 404 | ✅ `elif ENVIRONMENT != "development"` → 404 covers production/test; flag checked first |
| Test env | ✅ 404 |
| Development behavior | ✅ unchanged (any active user, flag-gated) |
| Unknown/inactive user | ✅ 401 via `get_user_by_id` + `is_active` |
| Role from client | ✅ impossible — role derived from DB `User` record |
| Rate limit | ✅ `dev_token_rate_limit` 30/300s per `client_ip`+path, route dependency |
| Client-IP strategy | ⚠️ `TRUST_PROXY_HEADERS` unset on Railway → `request.client.host` = Railway edge IP → **all callers share one 30/5min bucket**. Fail-CLOSED (availability nuisance under heavy demo use, not a bypass). Recommend `TRUST_PROXY_HEADERS=true` post-merge (XFF rightmost-IP logic already correct in `client_ip.py`). Severity: LOW, non-blocking |
| XFF spoofing | ✅ safe — flag off means XFF ignored entirely; enabling later uses rightmost (proxy-appended) IP only |
| Audit | ✅ existing audit middleware logs method/path/user; tokens never logged (PII mask + sensitive-key scrub) |
| Allowlist failure mode | ✅ empty/malformed → empty set → all staging requests 404 (fail-closed) |
| Secrets in clients | ✅ none — server-side config only; web/mobile unchanged |
| Demo account compatibility | ✅ 10 IDs = exact set from `scripts/seed_*.py` + client QA panels |

**Verdict:** acceptable for a temporary staging mechanism; removal plan documented (report §C of backup report + code docstring). Not a merge blocker.

## 5. CI & regression evidence

- All 11 checks SUCCESS on `c986fb6` — VERIFIED live.
- Local targeted run this session: `test_auth.py + test_marketing_leads.py + test_security.py + test_hardening_coverage.py` → **106 passed** (includes 4 new dev-token allowlist tests).
- Normal auth/refresh/logout untouched by diff (only `dev_token` handler + new rate-limit function + config field + test fixture).
- Coverage gate (80%) applies to full suite in CI — green.

## 6. Vercel deployment impact

- Project `stayos` auto-deploys `main` → production (PREVIOUSLY VERIFIED). Merge ⇒ new web UI (PR #46 redesign) goes live immediately.
- Env vars: no new required vars for web (`NEXT_PUBLIC_API_URL` unchanged).
- Rollback: Vercel "promote previous deployment" — instant.

## 7. Railway deployment impact — VERIFIED live this session

| Service | Tracked branch | Deploy source @ now | Merge effect |
|---|---|---|---|
| `stayos-demo` (API) | **main** | `57f6da0` | **AUTO-DEPLOY new API on merge** |
| `worker` | `product-completion-review` | `07c1ec9` | none — stays on old code |
| `beat` | `product-completion-review` | `07c1ec9` | none |
| Postgres / Redis / Buckets | managed | — | untouched by merge |

- New config fields all have safe defaults (`S3_REGION`, `S3_ADDRESSING_STYLE`, `LEADS_IP_HMAC_KEY`→safe-degrade, `TRUST_PROXY_HEADERS`→false, `DEV_TOKEN_ALLOWED_USER_IDS`→demo IDs). **Zero env changes required for a working deploy.**
- API health check + Railway rollback to previous deployment available.
- GitHub Actions deploy workflows: archived/manual-only (PREVIOUSLY VERIFIED) — no surprise automation.

## 8. Migration 054 review — VERIFIED (file + prior isolated test)

- `alembic/versions/054_marketing_leads.py`: `down_revision=053_support_conversations` (matches live `alembic_version`).
- **Additive only:** `CREATE SCHEMA IF NOT EXISTS marketing` + 5 new tables (host_leads, guest_leads, lead_events, lead_notes + indexes). No existing table/column touched. No backfill.
- Downgrade drops the 5 tables + schema — clean (tested on disposable PG earlier; re-verified chain 001→054 applies cleanly).
- Old API (main) ignores unknown schema → **migrate-before-merge is safe and recommended**; it removes the window where new API's `/admin/leads*` + `/leads/*` would 500.
- If merge happens first instead: only marketing endpoints fail until migration runs (~minutes) — non-fatal but avoidable.

## 9. Worker/Beat compatibility — VERIFIED

- Task modules byte-identical `07c1ec9`↔PR head (previous check); this PR adds **no** celery tasks, no `celery_app.py` changes, no queue/schedule/payload changes (diff contains only `scripts/backup_scheduler.py` — a script, not a task module).
- Worker/beat on `product-completion-review` remain fully compatible post-merge. Repoint to `main` is hygiene — do it after smoke, not blocking.
- Celery queues empty; Redis fully transient (re-verified: llen=0, unacked=0).

## 10. Risk register

| # | Risk | Prob | Impact | Evidence | Mitigation | Blocks merge? |
|---|---|---|---|---|---|---|
| 1 | Demo login regression | Low | High | allowlist covers all 10 demo IDs; flag+env already set | smoke-test all 4 roles post-deploy | No — verify in smoke |
| 2 | Auth/security regression | Low | High | diff touches only dev-token path; 106 tests green | CI green + smoke | No |
| 3 | API deploy failure | Low | Med | Railway auto-deploy from main; health checks | rollback to prev deployment | No |
| 4 | Web deploy failure | Low | Med | Vercel auto-deploy; build green in CI | promote previous deployment | No |
| 5 | Migration incompatibility | Very Low | Med | additive-only, tested 001→054 + downgrade | migrate BEFORE merge; backup exists | No |
| 6 | Worker/Beat incompatibility | Very Low | Low | no task changes; modules identical | repoint later | No |
| 7 | KYC/proof Tigris creds broken | **Certain (pre-existing)** | Med | SignatureDoesNotMatch verified | regenerate tokens (post-merge task) | No — pre-existing, not merge-caused |
| 8 | S3 PUT signing unverified | Low-Med | Med | GET verified; PUT untested | PR fix is docs-correct; test on rustfs rehearsal | No |
| 9 | Demo-data loss | Very Low | High | merge is code-only; migration additive; backup verified | backup exists (SHA-256 recorded) | No |
| 10 | Env/config drift | Low | Low | all new fields have defaults | none needed | No |
| 11 | Rate-limit shared bucket | Med | Low | TRUST_PROXY_HEADERS unset → one bucket/IP | set flag post-merge | No |
| 12 | External deps (Unsplash images, Tigris, Paymob, Maps) | Low | Low | unchanged by merge | n/a | No |

**Merge blockers: NONE.** All residual items are post-merge or pre-existing.

## 11. Rollback plan

- **Code:** Railway → redeploy previous deployment (`57f6da0`); Vercel → promote previous production deployment. Minutes, no data impact.
- **DB:** 054 is additive — even if applied, old code runs fine; `alembic downgrade 053` available (tested) if ever needed.
- **Demo auth:** `DEV_TOKEN_ALLOWED_USER_IDS=""` + restart disables staging dev-token without code revert (emergency only — breaks demo login).
- **Data:** verified backup `~/makazoh-backups/makazoh_20261217_070036.dump` + isolated restore proven — full DB recovery path exists.

## 12. Final GO/NO-GO

## ✅ GO

PR #47 head `c986fb6`, base `57f6da0`, CI 11/11 green, 0 unresolved threads, security review passed, deployment impact mapped, migration additive+tested, worker/beat compatible, backup verified.

## 13. Founder approvals required (execution checklist — NOT executed)

1. ☐ Approve merge of PR #47 (mark ready-for-review → merge, or merge as draft if GitHub allows).
2. ☐ Approve pre-merge migration: `railway ssh -s stayos-demo -- python -m alembic upgrade head` (or via migrate service).
3. ☐ Post-deploy smoke sign-off.
4. ☐ Later: repoint worker/beat → `main`; set `TRUST_PROXY_HEADERS=true`, `LEADS_IP_HMAC_KEY`; Tigris KYC/proof token regeneration.

## 14. Exact next execution sequence

```
1. railway ssh -s stayos-demo -- 'cd /app && python -m alembic upgrade head'   # applies 054 (additive)
2. Verify: alembic_version = 054_marketing_leads (read-only psql)
3. gh pr ready 47 && gh pr merge 47 --merge                                    # or founder clicks merge
4. Wait: Vercel deploy + Railway api deploy SUCCESS (~5-10 min)
5. Smoke: GET /health → 200
           POST /api/v1/auth/dev-token {seed-admin-…001} → 200 (web+mobile QA panel)
           POST /api/v1/auth/dev-token {real-uuid} → 404
           Admin → Host Leads page loads; submit test lead → 201
           Mobile APK: guest/host/admin QA login (installed build still valid)
6. Repoint worker+beat source branch → main (Railway dashboard or CLI) — optional same-day
7. Set TRUST_PROXY_HEADERS=true + LEADS_IP_HMAC_KEY on api (env change → redeploy)
8. Regenerate Tigris KYC/proof tokens → update Railway vars → verify KYC presigned GET
9. Close PR #46 as superseded
```

---

*Labels: VERIFIED = checked live this session; PREVIOUSLY VERIFIED = earlier session, inputs unchanged; BLOCKED = attempted, prevented; RECOMMENDATION = proposed action.*
