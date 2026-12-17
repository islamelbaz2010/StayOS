# 00 — Project State Snapshot (Phase 0)

Date of inspection: 2026-12-17
Repository: <https://github.com/islamelbaz2010/StayOS> (local: `/Users/ahmed/Documents/Projects/StayOS`)
Inspector: Devin (recovery agent)

---

## 1. Repository state — VERIFIED

- Local working directory was on branch `redesign/web-a2z`, HEAD `50a4b17a73607356fd3271817a9d874e1d22a5da`, up to date with `origin/redesign/web-a2z`.
- **Uncommitted local changes exist and were NOT touched:**
  - 7 deleted tracked files (PDF/XLSX handoff documents at repo root: `SOURCE_HANDOFF_MANIFEST_2026-10-05.md`, `StayOS_Legal_Accounting_Regulatory_Readiness_Egypt_*.pdf` ×3, `StayOS_Marketing_Launch_Brief_V3_PRODUCT_UI.pdf`, `StayOS_Technical_Developer_Handoff_Workbook_2026-10-04_v4.xlsx`, `StayOS_Technical_Release_Review_Master_2026-09-20.xlsx`).
  - Untracked: `.qa-screenshots/`, `Handoff/`, `MAKAZOH_Feasibility_Study/`, `MAKAZOH.docx`, `MAKAZOH Travel Platform Mockup.png`, `Makazoh Egypt Travel App Showcase.png`, `Final_Registration_Priority_List_MAKAZOH.xlsx`, `dump.rdb`, `stayos_bulk_import_test_data.csv`, one Arabic-named `.docx`.
  - `git stash list` is empty. `git status --porcelain` = 17 entries.
- These local changes were carried into the integration branch working tree untouched; none were staged or committed by this recovery.

## 2. Remote branches and SHAs — VERIFIED (`git fetch` + `git rev-parse`)

| Ref | SHA | Relation to main |
|---|---|---|
| `origin/main` | `57f6da0f6c180e675e225277a6c1f52171824fc0` | — (matches brief) |
| `origin/redesign/web-a2z` (PR #46 head) | `50a4b17a73607356fd3271817a9d874e1d22a5da` | merge-base = main tip; **38 commits ahead**, 0 behind |
| `origin/redesign/airbnb-design-language` (PR #45 head) | `c91b623a112e80b4a7b9db601474ddeea517f49b` | **3 commits ahead** of main |
| `origin/fix/host-bookings-earnings-ui` (PR #44 head) | `98b5e8db4e1e2707268effac938293bafd60523c` | **2 commits ahead** of main |
| `origin/product-completion-review` | `07c1ec96d594311b8c07d67eeb65b982f278012e` | **0 commits ahead of main** — fully contained in main/history; ancestor of web-a2z |

Commit dates: main `2026-10-10`, airbnb `c91b623` `2026-10-19`, web-a2z `50a4b17` `2026-11-05` (newest work).

## 3. Pull request status — VERIFIED (`gh pr list/view`, all OPEN, none merged/closed)

| PR | Title | Head → Base | Commits | GitHub mergeable state | CI |
|---|---|---|---|---|---|
| #44 | fix(mobile): Host Bookings filter readability + Earnings funds/host-net detail | `fix/host-bookings-earnings-ui` → main | 2 | MERGEABLE / CLEAN | all pass |
| #45 | MAKAZOH UI redesign — Airbnb-reference design language | `redesign/airbnb-design-language` → main | 3 | MERGEABLE / CLEAN | all pass |
| #46 | MAKAZOH web redesign (A-Z) | `redesign/web-a2z` → main | 38 | MERGEABLE / CLEAN | all pass (incl. `infra-qa`, `build-docs`, CodeQL, Vercel preview) |

PR #45 head SHA in brief (`c91b623` lineage) matches remote. PR #46 head `50a4b17` matches brief.

### Commit ancestry — VERIFIED

- `fix/host-bookings-earnings-ui` tip `98b5e8d` **is an ancestor of** `redesign/airbnb-design-language` → PR #45 contains all of PR #44's commits.
- PR #45 commits not in `web-a2z`: exactly 3 (`e2ecc69`, `98b5e8d`, `c91b623`).
- PR #44 commits not in `web-a2z`: exactly 2 (the same two mobile commits).
- `product-completion-review` has **no commits beyond main** — it is stale/absorbed; nothing to recover from it.

## 4. File-level divergence between PR #45 and PR #46 — VERIFIED

- `web-a2z` changes **0 files** under `apps/mobile/` → its mobile tree is **byte-identical to main**.
- Files changed by airbnb branch but NOT by web-a2z = **exactly 10 mobile files** (`apps/mobile/src/components/{ListingCard,UI}.tsx`, `lib/{i18n,theme,types}.ts`, `screens/{BookingScreen,HomeScreen,ListingDetailScreen,PaymentScreen}.tsx`, `screens/host/HostEarningsScreen.tsx`).
- All 50 web files touched by `c91b623` overlap with files touched by `web-a2z` → PR #46's web redesign supersedes PR #45's web design-language pass (PR #46 body confirms it implements the same Airbnb-reference spec on the locked CI palette, lime `#84CC16`).
- Commits touching `apps/mobile` on the airbnb branch: `e2ecc69`, `98b5e8d`, `c91b623` — i.e., the entire mobile delta is contained in PRs #44 + #45.

**Conclusion:** the complete, lossless integration is: base = `redesign/web-a2z` + mobile tree from `redesign/airbnb-design-language`.

## 5. CI / deployment evidence — VERIFIED (GitHub), PARTIAL (Vercel/Railway)

- All checks pass on all three PR heads (Backend lint/type/security/test, Frontend lint/type/build, CodeQL, Dependency Review, Secrets scan, Python security, `infra-qa`, `build-docs`, Vercel preview deploy).
- Vercel preview deployments exist per PR (check-run URLs recorded in `gh pr checks` output). The previously cited preview `stayos-v2qlcnm6w-...vercel.app` corresponds to the web-a2z preview lineage — ASSUMED, not re-verified against Vercel API.
- Railway deployment revision: **BLOCKED** — no Railway access exercised in this session; cannot confirm which SHA Railway is serving. FOUNDER ACTION REQUIRED if verification needed.
- Vercel production alias / production deployment SHA: **BLOCKED** — not queried; no production changes were made regardless.

## 6. Verified facts vs assumptions vs unavailable

- VERIFIED: all SHAs above, PR states, CI status, file-level divergence, mobile-tree identity, migration file presence (`alembic/versions/054_marketing_leads.py` exists).
- HISTORICAL: PR descriptions' QA claims (mobile QA, 68 routes, 238 vitest tests) — to be re-verified in Phase 7.
- ASSUMED: that Railway serves `main` or some PR head — unknown.
- BLOCKED: Railway service revision/logs, production DB contents, Vercel production deployment metadata, physical-device mobile QA.

## 7. Conflicts / missing changes

- No git-level merge conflicts expected for the planned integration (mobile tree is disjoint from web-a2z changes).
- The only "divergence" is intentional supersession: PR #45's 50 web files are superseded by PR #46's redesign; PR #45's mobile work is preserved via tree checkout.
- Nothing in `product-completion-review` is missing (0 commits ahead of main).
