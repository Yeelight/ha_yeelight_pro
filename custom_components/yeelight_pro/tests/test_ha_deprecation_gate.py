"""Tests for the repository-root pytest gate on Home Assistant deprecation reports."""

from __future__ import annotations

from collections.abc import Callable
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GATE_ENV = "YEELIGHT_PRO_FAIL_ON_HA_DEPRECATIONS"

_IMPORT_TIME_MODULE = '''
import logging

logging.getLogger("homeassistant.helpers.typing").warning(
    "The deprecated alias UNDEFINED was used from yeelight_pro. It will be removed"
)
'''

_TESTS = '''
import logging

import import_time_report  # noqa: F401


def test_reports_this_integration():
    logging.getLogger("homeassistant.helpers.frame").warning(
        "Detected that custom integration 'yeelight_pro' calls X, which is deprecated"
    )


def test_reports_other_integration():
    logging.getLogger("homeassistant.helpers.frame").warning(
        "Detected that custom integration 'other' calls X, which is deprecated"
    )


def test_quiet():
    pass
'''


_IMPORT_ONLY_TESTS = '''
import import_time_report  # noqa: F401


def test_quiet():
    pass
'''


def _run_sample_suite(
    tmp_path: Path, *, gate_on: bool, tests: str = _TESTS
) -> subprocess.CompletedProcess[str]:
    """Run a small suite in a fresh process with a copy of the repository gate."""
    (tmp_path / "conftest.py").write_text(
        (_REPO_ROOT / "conftest.py").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (tmp_path / "import_time_report.py").write_text(_IMPORT_TIME_MODULE, encoding="utf-8")
    (tmp_path / "test_sample.py").write_text(tests, encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if key != _GATE_ENV}
    if gate_on:
        env[_GATE_ENV] = "1"
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-rA",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:homeassistant",
            "--rootdir",
            str(tmp_path),
            str(tmp_path),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _load_matcher(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], bool]:
    """Load the gate module from the repository root without attaching its handler."""
    monkeypatch.delenv(_GATE_ENV, raising=False)
    spec = importlib.util.spec_from_file_location(
        "yeelight_pro_gate_under_test", _REPO_ROOT / "conftest.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.is_integration_deprecation_report


@pytest.mark.parametrize(
    "message",
    [
        "Detected that custom integration 'yeelight_pro' accesses `DeviceEntry.config_entries`",
        "Detected code that calls `DeviceInfo.get`, which is deprecated",
        "Detected code that has an update listener and should use it for scheduling a reload. "
        "This will stop working in Home Assistant 2026.12.0, please report this issue",
        "Detected code that passes a non-string value of type int as sw_version to the "
        "device registry. This will stop working in Home Assistant 2026.12.0",
        "The deprecated alias UNDEFINED was used from yeelight_pro",
        "custom_components.yeelight_pro.climate::YeelightProClimate provides the deprecated current_temperature",
    ],
)
def test_matcher_accepts_ha_report_shapes(
    message: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every report shape Home Assistant uses for this integration is recognised."""
    assert _load_matcher(monkeypatch)(message)


@pytest.mark.parametrize(
    "message",
    [
        "Detected that custom integration 'other' calls X, which is deprecated",
        "Detected that custom integration 'other' calls X. "
        "This will stop working in Home Assistant 2026.12.0",
        "Failed to fetch rooms: timeout",
    ],
)
def test_matcher_ignores_other_messages(
    message: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reports about other integrations and ordinary warnings are not deprecation reports."""
    assert not _load_matcher(monkeypatch)(message)


def test_gate_fails_only_the_reporting_test(tmp_path: Path) -> None:
    """With the gate on, a report logged during a test fails that test only."""
    result = _run_sample_suite(tmp_path, gate_on=True)
    output = result.stdout + result.stderr

    assert result.returncode == pytest.ExitCode.TESTS_FAILED, output
    assert "ERROR test_sample.py::test_reports_this_integration" in output
    assert "PASSED test_sample.py::test_reports_other_integration" in output
    assert "PASSED test_sample.py::test_quiet" in output


def test_gate_fails_the_session_for_import_time_reports(tmp_path: Path) -> None:
    """With the gate on, a report logged while modules import fails the run."""
    result = _run_sample_suite(tmp_path, gate_on=True, tests=_IMPORT_ONLY_TESTS)
    output = result.stdout + result.stderr

    assert result.returncode == pytest.ExitCode.TESTS_FAILED, output
    assert "PASSED test_sample.py::test_quiet" in output
    assert "Home Assistant deprecation reports from yeelight_pro" in output
    assert "The deprecated alias UNDEFINED was used from yeelight_pro" in output


def test_gate_off_leaves_reports_alone(tmp_path: Path) -> None:
    """Without the environment variable the same suite passes."""
    result = _run_sample_suite(tmp_path, gate_on=False)

    assert result.returncode == pytest.ExitCode.OK, result.stdout + result.stderr
