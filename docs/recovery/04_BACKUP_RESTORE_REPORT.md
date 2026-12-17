# 04 — Backup & Restore Verification Report (Phase 5)

Date: 2026-12-17 · No backup was run against Railway production. All findings from code inspection + unit tests.

## 1. Components reviewed — VERIFIED

| Component | File | State |
|---|---|---|
| PostgreSQL backup | `scripts/backup.py:32-50` | `pg_dump` plain SQL → `stayos_postgres_<ts>.sql`; credentials via `PG*` env, never in argv/dump |
| Redis backup | `scripts/backup.py:53-70` | `redis-cli --rdb` streams point-in-time RDB; **improved in PR #46** (was server-side `BGSAVE`, which failed across containers) |
| Scheduler | `scripts/backup_scheduler.py` | daily loop (`BACKUP_INTERVAL_SECONDS=86400`), retention prune (`BACKUP_RETENTION_DAYS=30`) |
| Restore verify | `scripts/restore_verify.py` | creates `<db>_verify_<pid>` scratch DB, restores dump, asserts expected schema tables exist, drops scratch DB in `finally` |
| Compose wiring | `docker-compose.prod.yml:178-193` | `backup` service on `data` network, `backup_data:/backups` volume, `depends_on: postgres healthy` |

## 2. Confirmed defect — FIXED

**`backup_scheduler.py` reported success on failed backups in one-shot mode.** `main()` ignored `run_backup()`'s boolean and always `return 0` under `BACKUP_RUN_ONCE=1` → smoke tests/orchestrators saw false success.

Fix applied on this branch: `main()` now returns `0 if ok else 1` in run-once mode; loop mode unchanged (failures already logged per cycle). Regression tests added: `tests/test_backup_scheduler.py` (4 tests — success→0, failure→1, subprocess nonzero→False, subprocess zero→True). **VERIFIED: 4/4 pass** (`pytest tests/test_backup_scheduler.py`).

Secondary fix: `restore_verify.py` schema checklist covered only 7 of 16 schemas — updated to all 16 (`analytics, auth, booking, cms, discovery, finance, marketing, messaging, notify, operations, outbox, payment, pms, reservation, security, support`) so post-054 restores are actually verified.

## 3. Verification against the 8 required checks

1. **Postgres dump usable?** Plain-SQL `pg_dump` of a single DB — restorable via `psql` (which `restore_verify.py` does). PostGIS geometry columns dump/restore as WKT/EWKT within plain SQL — compatible with the `postgis/postgis:16-3.4-alpine` image used in compose. VERIFIED by code path; an actual end-to-end restore was NOT run (no local Postgres exercised in this session — see §5).
2. **Redis RDB valid?** `redis-cli --rdb` produces a standard RDB snapshot; non-empty-file + exit-code check added in PR #46. VERIFIED by code; live snapshot not produced.
3. **Object storage coverage — GAP (VERIFIED absence):** `backup.py` covers Postgres + Redis only. MinIO/RustFS buckets (`S3_LISTINGS_BUCKET`, `S3_KYC_BUCKET`, `S3_PAYMENT_PROOF_BUCKET` — listing photos, KYC docs, payment proofs) have **no backup path**. This is the largest data-preservation gap: DB rows referencing objects would survive, binaries would not.
4. **Failures visible?** Scheduler prints `[backup_scheduler] backup FAILED: <last stderr line>`; env/secrets are not logged (stderr tail only). With the exit-code fix, run-once failures are now detectable. Loop-mode failures are log-only — no alerting/metric exists (ASSUMED gap; no monitoring hook found).
5. **Restore verification isolation?** VERIFIED: `restore_verify.py` only ever creates/drops `<db>_verify_<pid>`; it never writes to the source DB. Caveat: it runs against whatever `DATABASE_URL` points to — pointing it at production creates a scratch DB *on the production server* (still non-destructive to data, but shares prod resources). Recommend running against a staging/QA DB.
6. **Cannot modify production data?** VERIFIED for the script itself — `createdb`/`dropdb`/`psql` target only the scratch DB. The `finally` guarantees drop attempt even on failure.
7. **Retention safety?** `prune()` deletes only `stayos_*` files with mtime older than `BACKUP_RETENTION_DAYS` (30d default) — cannot delete recent backups. VERIFIED.
8. **Credentials in artifacts?** Dumps contain DB *data* (expected); connection secrets are passed via env vars, not embedded in filenames or logs. `pg_dump` plain SQL does not include passwords. VERIFIED by inspection.

## 4. Remaining gaps

| Gap | Severity | Note |
|---|---|---|
| No object-storage (S3/MinIO) backup | HIGH | photos/KYC/payment proofs unprotected |
| Backups stay on same-host volume (`backup_data`) | MEDIUM | no offsite copy; host loss = backup loss |
| No restore drill executed | MEDIUM | tooling verified statically + unit tests only |
| No backup-failure alerting | LOW-MEDIUM | log line only; loop mode always exits 0 on schedule |
| `depends_on` lacks redis/minio health gates | LOW | Redis backup failure surfaces as scheduler error, not prevented |

## 5. What was NOT done (and why)

- No `pg_dump`/`redis-cli`/`psql` run — no local Postgres/Redis stack was stood up, and Railway access was not exercised. Running against production was explicitly out of scope.
- Recommended founder/CI action: run `BACKUP_RUN_ONCE=1 python scripts/backup_scheduler.py` inside the compose stack (or CI) against a scratch DB to prove end-to-end; then `python scripts/restore_verify.py <dump>` against a QA database.
