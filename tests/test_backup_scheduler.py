"""Regression tests for scripts/backup_scheduler.py exit-code propagation.

One-shot mode (BACKUP_RUN_ONCE=1) must exit non-zero when the backup
subprocess fails — previously ``main()`` always returned 0, letting
orchestrators and smoke tests report a false success.
"""

from __future__ import annotations

import subprocess
from unittest.mock import MagicMock

import pytest

from scripts import backup_scheduler


@pytest.fixture
def scheduler_env(monkeypatch, tmp_path):
    monkeypatch.setattr(backup_scheduler, "BACKUP_DIR", tmp_path)
    monkeypatch.setattr(backup_scheduler, "RETENTION_DAYS", 30)
    monkeypatch.setattr(backup_scheduler, "RUN_ONCE", True)
    return tmp_path


def test_run_once_returns_zero_on_backup_success(scheduler_env, monkeypatch) -> None:
    monkeypatch.setattr(backup_scheduler, "run_backup", lambda: True)
    assert backup_scheduler.main() == 0


def test_run_once_returns_nonzero_on_backup_failure(scheduler_env, monkeypatch) -> None:
    monkeypatch.setattr(backup_scheduler, "run_backup", lambda: False)
    assert backup_scheduler.main() == 1


def test_run_backup_returns_false_on_subprocess_failure(monkeypatch) -> None:
    result = MagicMock()
    result.returncode = 1
    result.stderr = "pg_dump: connection refused\n"
    result.stdout = ""
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: result)
    assert backup_scheduler.run_backup() is False


def test_run_backup_returns_true_on_subprocess_success(monkeypatch) -> None:
    result = MagicMock()
    result.returncode = 0
    result.stderr = ""
    result.stdout = "backup written\n"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: result)
    assert backup_scheduler.run_backup() is True
