# 05 — Infrastructure & Hostinger Readiness Review (Phase 6)

Date: 2026-12-17 · Scope: readiness review only. No VPS purchased, no DNS/Railway/Vercel changes made.

## 1. Stack reviewed — VERIFIED

`docker-compose.prod.yml` (new in PR #46, 206 lines) + `infra/docker/{api,web}/Dockerfile`, `infra/proxy/Caddyfile`, `infra/postgres/init-dbs.sh`, `infra/coming-soon/`, `deploy/coming-soon/`, `.env.example`, `.env.staging.example`, `docs/handoff/HOSTINGER_DEPLOYMENT.md`, `.github/workflows/infrastructure-qa.yml`.

## 2. Findings

### VERIFIED — sound design
- **Minimal public surface:** only `proxy` publishes 80/443; `web`, `api`, `postgres`, `redis`, `minio`, `worker`, `beat`, `migrate`, `backup`, `coming-soon` are internal-net only. Three networks (`edge`/`app`/`data`) segment proxy↔app↔data correctly.
- **TLS:** Caddy auto-HTTPS; `app.`/`api.` subdomains + root/www → coming-soon static site. DNS not yet pointed (Hostinger not purchased) — Caddyfile uses `{$DOMAIN_ROOT:makazoh.com}` placeholder, safe.
- **Migration ordering:** `migrate` one-shot (`alembic upgrade head`, `restart: "no"`) gates `api`, `worker`, `beat` via `service_completed_successfully` — correct expand-then-serve ordering for migration 054.
- **DB separation:** `init-dbs.sh` creates `app_prod`/`app_qa` roles + `makazoh_prod`/`makazoh_qa` DBs with PostGIS — prod/QA separation built in.
- **Health checks:** proxy (Caddy admin), web (HTTP fetch), api (`/api/v1/listings`), postgres (`pg_isready`), redis (`PING`), minio (health endpoint) — all present with sane intervals/retries.
- **Persistence:** named volumes for caddy, pg, redis, minio, backups.
- **Secrets:** env_file `.env.${ENV_SLOT:-prod}`; CI workflow generates throwaway keys; no secrets in compose.
- **Worker/Beat:** celery worker `--concurrency=2`; beat pinned `replicas: 1` (exactly-one scheduler) with `/tmp` schedule.
- **RustFS choice:** MinIO removed from public registries Oct-2025 → `rustfs/rustfs` drop-in, console private-only. Reasonable.
- **Infra QA:** `infrastructure-qa.yml` builds both images on ubuntu-latest and brings the stack up — real production-equivalent validation; **passed on PR #46 head** (VERIFIED via `gh pr checks`).

### VERIFIED — gaps / risks
1. **GHCR images are NOT published.** Compose defaults to `ghcr.io/islamelbaz2010/stayos-{api,web}:latest`, but **no workflow pushes images** (grep across `.github/workflows/`: zero `docker/build-push-action`/`docker push` to ghcr; `deploy-prod.yml` is archived AWS ECS). On a fresh Hostinger VPS, `docker compose up` with defaults fails at pull. Mitigation exists: `WEB_IMAGE`/`API_IMAGE` env overrides + infra-qa builds locally — so the intended path is likely "build on host or CI-built images", but this is undocumented as a blocker. **FOUNDER ACTION / doc gap.**
2. **`scripts/restore_verify.py` missing from API image.** Dockerfile copies `backup.py`, `backup_scheduler.py`, `seed_qa.py` only — restore drills can't run inside the backup/api container as-is.
3. **Backup service `depends_on` only postgres** — Redis/Mino not health-gated; Redis backup failure now surfaces via scheduler exit code (fixed), but a down Redis means every cycle "fails" noisily rather than being sequenced.
4. **No offsite backup replication** — `backup_data` volume is host-local (see report 04).
5. **`ENVIRONMENT=development` + `DEV_TOKEN_ENABLED=true` in the CI env file** (`infrastructure-qa.yml`) — fine for CI scratch stack, but the same `.env.ci` pattern must never reach a public Hostinger deploy; compose has no guard preventing `ENVIRONMENT=development` in `.env.prod`. Recommend a compose/env assertion or doc note. (HISTORICAL pattern; flagged, not changed.)
6. **Web image requires 10 `NEXT_PUBLIC_*` build ARGs** — reproducible only if all supplied at build time (CI does supply placeholders; real deploy needs real values baked in — standard Next.js constraint, documented in env reference).
7. **API runs `--workers 4`** under `USER nobody` — fine; memory limit 1500M should be watched on small VPS.
8. **`docker-compose.prod.yml` name `makazoh`** — single-stack per host; prod+QA DBs coexist in one Postgres (role-separated). Acceptable for MVP; document that QA traffic shares the prod DB *server* (separate DB, same instance/backups).

### BLOCKED / not verifiable here
- Actual GHCR repository existence (`ghcr.io/islamelbaz2010/stayos-api`) — no registry access exercised; treat as unpublished until proven.
- Railway/Vercel current config — untouched and unverified (out of scope by rule).
- Hostinger VPS — not purchased; nothing provisioned.

## 3. Readiness verdict

Compose stack is **well-formed and CI-validated** for a single-VPS deployment. Blocking items before any future Hostinger cutover: (a) decide image distribution (build-on-host vs publish to GHCR), (b) add `restore_verify.py` to the API image, (c) object-storage backup story, (d) env guard so `ENVIRONMENT=development` can't ship to the public stack. None of these block the recovery branch itself.
