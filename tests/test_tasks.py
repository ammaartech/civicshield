"""Tests for the cross-platform task runner. CI runs these on Windows and Linux."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import tasks

ROOT = Path(__file__).resolve().parents[1]


def _run_tasks(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "tasks.py"), *args], capture_output=True, text=True
    )


def test_venv_python_path_per_os() -> None:
    assert tasks.venv_python(windows=True).as_posix().endswith(".venv/Scripts/python.exe")
    assert tasks.venv_python(windows=False).as_posix().endswith(".venv/bin/python")


def test_env_pins_profile_and_region() -> None:
    base = {"PATH": "orig", "AWS_PROFILE": "someone-else", "AWS_REGION": "us-east-1"}
    env = tasks.build_env(base)
    assert env["AWS_PROFILE"] == "civicshield"
    assert env["AWS_REGION"] == env["AWS_DEFAULT_REGION"] == "ap-south-1"
    assert env["PATH"].split(os.pathsep)[:2] == [str(tasks.VENV_PY.parent), "orig"]


def test_env_drops_exported_credentials() -> None:
    env = tasks.build_env({"AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "y"})
    assert "AWS_ACCESS_KEY_ID" not in env and "AWS_SECRET_ACCESS_KEY" not in env


def test_profile_override_is_explicit() -> None:
    env = tasks.build_env({"CIVICSHIELD_AWS_PROFILE": "cs-teammate"})
    assert env["AWS_PROFILE"] == "cs-teammate"


def test_expected_tasks_registered() -> None:
    expected = {"setup", "test", "lint", "fmt", "cost", "preflight", "bootstrap", "scan-secrets"}
    assert expected <= set(tasks.TASKS)


# Fake secrets are built at runtime so this file never trips the scanner itself.
FAKE_KEY_ID = "AKIA" + "Z" * 16
FAKE_PEM = "-----BEGIN RSA " + "PRIVATE KEY-----"


def test_scanner_flags_secret_content() -> None:
    assert tasks.find_secrets("app.py", f"key = '{FAKE_KEY_ID}'")
    assert tasks.find_secrets("cert.txt", FAKE_PEM)
    assert tasks.find_secrets("cfg.ini", "aws_secret_access_key = " + "x" * 40)


def test_scanner_blocks_secret_file_types() -> None:
    for path in [".env", "web/.env.local", "simulator/certs/device.pem.key", "a/b.pfx",
                 "civicshield-dev_credentials.csv", ".claude/settings.local.json"]:  # fmt: skip
        assert tasks.find_secrets(path, ""), path


def test_scanner_allows_normal_files() -> None:
    assert tasks.find_secrets("src/handler.py", "region = 'ap-south-1'\nkey = 'ward_id'") == []
    assert tasks.find_secrets("docs/keys.md", "") == []


def test_repo_itself_is_clean() -> None:
    res = _run_tasks("scan-secrets")
    assert res.returncode == 0, res.stdout


def test_missing_optional_tool_returns_none() -> None:
    assert tasks.tool("civicshield-no-such-tool", required=False) is None


def test_help_lists_every_task() -> None:
    res = _run_tasks()
    assert res.returncode == 0
    for name in tasks.TASKS:
        assert name in res.stdout


def test_unknown_task_fails() -> None:
    res = _run_tasks("no-such-task")
    assert res.returncode == 1
    assert "Unknown task" in res.stderr
