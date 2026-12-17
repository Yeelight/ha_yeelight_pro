"""Fail the test run when Home Assistant reports a deprecated call from this integration.

Home Assistant logs deprecated API use instead of raising, so a passing suite can
hide calls that stop working in a later release. Setting
``YEELIGHT_PRO_FAIL_ON_HA_DEPRECATIONS=1`` turns those log records into failures:
a record logged during a test fails that test, and a record logged outside any
test (for example while the integration is imported during collection) fails
the session.

This file lives at the repository root on purpose: importing anything under
``custom_components.yeelight_pro`` imports the integration first, and the
handler must be attached before that import so import-time reports are seen.
"""

from __future__ import annotations

from collections.abc import Iterator
import logging
import os

import pytest

GATE_ENV = "YEELIGHT_PRO_FAIL_ON_HA_DEPRECATIONS"
_INTEGRATION = "yeelight_pro"


def is_integration_deprecation_report(message: str) -> bool:
    """Return whether a log message is an HA deprecation report about this integration."""
    if f"custom integration '{_INTEGRATION}'" in message:
        return True
    # Tests do not load the integration as a custom integration, so HA often
    # cannot attribute a report and logs it anonymously, with or without the
    # word "deprecated"; in this suite that code is the integration's.
    if message.startswith("Detected code that"):
        return True
    return _INTEGRATION in message and "deprecat" in message.lower()


class DeprecationReportCollector(logging.Handler):
    """Collect HA deprecation reports about this integration."""

    def __init__(self) -> None:
        """Collect WARNING and higher records only."""
        super().__init__(logging.WARNING)
        self.reports: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Keep the record when it is a deprecation report about this integration."""
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a broken record must not break the run
            return
        if is_integration_deprecation_report(message):
            self.reports.append(f"{record.name}: {message}")

    def take_since(self, start: int) -> list[str]:
        """Remove and return the reports collected after position ``start``."""
        taken = self.reports[start:]
        del self.reports[start:]
        return taken


_COLLECTOR: DeprecationReportCollector | None = None
if os.environ.get(GATE_ENV) == "1":
    _COLLECTOR = DeprecationReportCollector()
    logging.getLogger().addHandler(_COLLECTOR)


@pytest.fixture(autouse=True)
def _fail_on_ha_deprecation_reports() -> Iterator[None]:
    """Fail the current test when it caused a new HA deprecation report."""
    if _COLLECTOR is None:
        yield
        return
    start = len(_COLLECTOR.reports)
    yield
    if new := _COLLECTOR.take_since(start):
        pytest.fail(
            "Home Assistant reported deprecated API use from yeelight_pro:\n"
            + "\n".join(new),
            pytrace=False,
        )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Fail the session for reports logged outside any test, such as at import time."""
    if _COLLECTOR is None or not (leftover := _COLLECTOR.take_since(0)):
        return
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        reporter.write_sep("=", "Home Assistant deprecation reports from yeelight_pro")
        for line in leftover:
            reporter.write_line(line)
    session.exitstatus = pytest.ExitCode.TESTS_FAILED
