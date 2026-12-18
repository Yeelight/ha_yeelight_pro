"""Local HA verification of devices the gateway no longer reports."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

import pytest

from scripts.local_ha_verification import runtime
from scripts.local_ha_verification.cli import build_parser
from scripts.local_ha_verification.constants import DEFAULT_ENTITY_COUNTS
from scripts.local_ha_verification.report import VerificationReport
from scripts.local_ha_verification.runtime import read_runtime_states
from scripts.local_ha_verification.storage import verify_storage
from scripts.local_ha_verification.storage_device_language import orphaned_device_ids

from .storage_verifier_helpers import (
    config_entry,
    write_storage,
    yeelight_devices,
    yeelight_entities,
)

CHINESE_MODEL = "in Chinese on an English system"
STALE_MODEL = "no longer reports keep a Chinese model"


def _entity(entity_id: str, device_id: str) -> dict[str, str]:
    return {"platform": "yeelight_pro", "entity_id": entity_id, "device_id": device_id}


def _verify_english_storage(
    config_dir: Path,
    restored_by_entity_id: dict[str, bool] | None,
) -> VerificationReport:
    """Run the storage verifier on an English HA whose two devices show Chinese models."""
    write_storage(config_dir, "core.config", {"language": "en"})
    write_storage(config_dir, "core.config_entries", {"entries": [config_entry()]})
    write_storage(config_dir, "core.device_registry", {"devices": yeelight_devices()})
    write_storage(config_dir, "core.entity_registry", {"entities": yeelight_entities()})
    report = VerificationReport()
    verify_storage(
        config_dir,
        report,
        expected_config_entries=1,
        expected_devices=2,
        expected_entities=sum(DEFAULT_ENTITY_COUNTS.values()),
        expected_entity_counts=DEFAULT_ENTITY_COUNTS,
        restored_by_entity_id=restored_by_entity_id,
    )
    return report


def _messages(messages: list[str], text: str) -> list[str]:
    return [message for message in messages if text in message]


def test_a_device_the_gateway_no_longer_reports_is_warned_not_failed(tmp_path: Path) -> None:
    """Only the light's entities are restored placeholders, so only the switch can fail."""
    states = {
        entity["entity_id"]: entity.get("device_id") == "device-registry-1"
        for entity in yeelight_entities()
    }

    report = _verify_english_storage(tmp_path, states)

    assert _messages(report.failures, CHINESE_MODEL) == [
        f"device registry models are {CHINESE_MODEL}: 1"
    ]
    assert _messages(report.warnings, STALE_MODEL) == [
        f"devices the gateway {STALE_MODEL}: 1; delete them from each device page"
    ]


def test_without_states_every_chinese_model_fails_and_says_how_to_tell_them_apart(
    tmp_path: Path,
) -> None:
    report = _verify_english_storage(tmp_path, None)

    assert _messages(report.failures, CHINESE_MODEL) == [
        f"device registry models are {CHINESE_MODEL}: 2 "
        "(pass --ha-token-file to leave out devices the gateway no longer reports)"
    ]
    assert not _messages(report.warnings, STALE_MODEL)


def test_only_devices_with_nothing_but_restored_entities_are_orphaned() -> None:
    entities = [
        _entity("light.gone", "gone"),
        _entity("sensor.gone_online", "gone"),
        _entity("light.mixed", "mixed"),
        _entity("sensor.mixed_online", "mixed"),
        _entity("light.disabled", "disabled"),
        {"platform": "other", "entity_id": "light.other", "device_id": "other"},
    ]
    states = {
        "light.gone": True,
        "sensor.gone_online": True,
        "light.mixed": True,
        "sensor.mixed_online": False,
        "light.other": True,
    }

    assert orphaned_device_ids(entities, states) == frozenset({"gone"})


class _Response(io.BytesIO):
    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def test_runtime_states_are_read_with_the_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token_file = tmp_path / "token"
    token_file.write_text("secret-token\n", encoding="utf-8")
    seen: dict[str, Any] = {}

    def fake_urlopen(request: Any, timeout: float) -> _Response:
        seen["url"] = request.full_url
        seen["authorization"] = request.get_header("Authorization")
        return _Response(json.dumps([
            {"entity_id": "light.live", "attributes": {"friendly_name": "Live"}},
            {"entity_id": "light.gone", "attributes": {"restored": True}},
        ]).encode())

    monkeypatch.setattr(runtime, "urlopen", fake_urlopen)
    report = VerificationReport()

    states = read_runtime_states("http://ha.test:8123/", token_file, report)

    assert states == {"light.live": False, "light.gone": True}
    assert seen == {
        "url": "http://ha.test:8123/api/states",
        "authorization": "Bearer secret-token",
    }
    assert report.failures == []


def test_a_rejected_token_fails_without_echoing_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token_file = tmp_path / "token"
    token_file.write_text("secret-token", encoding="utf-8")

    def fake_urlopen(request: Any, timeout: float) -> _Response:
        raise HTTPError(request.full_url, 401, "Unauthorized", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(runtime, "urlopen", fake_urlopen)
    report = VerificationReport()

    assert read_runtime_states("http://ha.test:8123", token_file, report) is None
    assert report.failures == ["HA states could not be read: HTTP 401"]


def test_a_missing_token_file_fails(tmp_path: Path) -> None:
    report = VerificationReport()

    assert read_runtime_states("http://ha.test:8123", tmp_path / "missing", report) is None
    assert report.failures == ["HA token file could not be read: FileNotFoundError"]


def test_the_cli_takes_a_token_file() -> None:
    assert build_parser().parse_args([]).ha_token_file is None
    assert build_parser().parse_args(["--ha-token-file", "t"]).ha_token_file == Path("t")
