"""Translation and Repairs runtime contract tests."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.const import (
    CONF_DEBUG_MODE,
    CONF_DEVICE_IMPORT_FILTER_INCLUDE_CATEGORIES,
    CONF_DEVICE_IMPORT_FILTER_INCLUDE_DEVICES,
    CONF_HIDE_UNKNOWN_ENTITIES,
    CONF_PRIVATE_PUSH_DOMAIN,
    CONF_SCAN_INTERVAL,
    CONF_SCAN_LOGIN_QRCODE,
    CONF_SCAN_LOGIN_REFRESH,
    CONF_TOPOLOGY_CHANGE_REPAIRS,
)
from custom_components.yeelight_pro.repair_issues import (
    async_create_topology_changed_issue,
)
from scripts.local_ha_verification.i18n_payloads import leaf_paths


def test_translations_are_valid_and_key_aligned() -> None:
    """英文、简中翻译和 strings.json 的关键配置路径必须对齐."""
    strings, english, chinese = _translation_payloads()
    required_paths = {
        ("options", "step", "init", "menu_options", "general"),
        ("options", "step", "init", "menu_options", "cloud_devices"),
        ("options", "step", "init", "menu_options", "filter_categories"),
        ("options", "step", "general", "data", CONF_SCAN_INTERVAL),
        ("options", "step", "general", "data", CONF_DEBUG_MODE),
        ("options", "step", "general", "data", CONF_HIDE_UNKNOWN_ENTITIES),
        ("options", "step", "general", "data", CONF_TOPOLOGY_CHANGE_REPAIRS),
        ("options", "step", "general", "data", CONF_PRIVATE_PUSH_DOMAIN),
        ("options", "step", "filter_categories", "data", "filter_categories"),
        ("options", "step", "filter_rooms", "data", "filter_rooms"),
        ("options", "step", "filter_gateways", "data", "filter_gateways"),
        ("options", "step", "filter_devices", "data", "filter_devices"),
        (
            "options",
            "step",
            "cloud_devices",
            "data",
            CONF_DEVICE_IMPORT_FILTER_INCLUDE_DEVICES,
        ),
        ("options", "step", "confirm_runtime", "title"),
        ("options", "step", "confirm_runtime", "description"),
        ("options", "step", "confirm_reload", "title"),
        ("options", "step", "confirm_reload", "description"),
        ("config", "step", "cloud_region", "data", "cloud_region"),
        ("config", "step", "cloud_auth_method", "data", "cloud_auth_method"),
        ("config", "step", "cloud_scan_login", "data", CONF_SCAN_LOGIN_QRCODE),
        ("config", "step", "cloud_scan_login", "data", CONF_SCAN_LOGIN_REFRESH),
        ("config", "error", "scan_login_expired"),
        ("config", "step", "cloud_devices", "data", CONF_DEVICE_IMPORT_FILTER_INCLUDE_DEVICES),
        ("config", "progress", "cloud_scan_login_wait"),
        ("config", "step", "reauth_confirm", "data", "access_token"),
        ("entity", "select", "active_room", "name"),
        ("entity", "select", "active_group", "name"),
        ("entity", "select", "active_scene", "name"),
        ("services", "debug_emit_event", "description"),
        ("services", "debug_dump_push_health", "description"),
        ("services", "debug_emit_push_payload", "description"),
        ("services", "debug_emit_push_payload", "fields", "source_device_id", "name"),
        (
            "services",
            "debug_emit_push_payload",
            "fields",
            "source_device_id",
            "description",
        ),
        ("services", "debug_emit_push_payload", "fields", "entity_id", "name"),
        (
            "services",
            "debug_emit_push_payload",
            "fields",
            "entity_id",
            "description",
        ),
        ("services", "debug_emit_push_payload", "fields", "node_type", "name"),
        (
            "services",
            "debug_emit_push_payload",
            "fields",
            "node_type",
            "description",
        ),
        ("services", "debug_emit_push_payload", "fields", "payload_shape", "name"),
        (
            "services",
            "debug_emit_push_payload",
            "fields",
            "payload_shape",
            "description",
        ),
        ("services", "debug_emit_push_payload", "fields", "params", "name"),
        (
            "services",
            "debug_emit_push_payload",
            "fields",
            "params",
            "description",
        ),
        ("services", "refresh", "description"),
        ("services", "refresh", "fields", "refresh_product_schemas", "name"),
        (
            "services",
            "refresh",
            "fields",
            "refresh_product_schemas",
            "description",
        ),
        ("services", "cleanup_registry", "description"),
        ("services", "cleanup_registry", "fields", "entry_id", "name"),
        ("services", "cleanup_registry", "fields", "entry_id", "description"),
        ("services", "cleanup_registry", "fields", "confirm", "name"),
        ("services", "cleanup_registry", "fields", "confirm", "description"),
        ("services", "cleanup_registry", "fields", "audit_id", "name"),
        ("services", "cleanup_registry", "fields", "audit_id", "description"),
    }

    for payload in (strings, english, chinese):
        paths = leaf_paths(payload)
        assert required_paths.issubset(paths)
        assert "options" in payload
        assert "options" not in payload["config"]
        assert CONF_DEVICE_IMPORT_FILTER_INCLUDE_CATEGORIES

    assert leaf_paths(strings) == leaf_paths(chinese)
    assert leaf_paths(strings) == leaf_paths(english)


def test_scan_login_translations_keep_qr_countdown_and_refresh_guidance() -> None:
    """扫码登录文本必须保留 APP 版本、倒计时、轮询和手动刷新提示."""
    strings, english, chinese = _translation_payloads()

    zh_description = chinese["config"]["step"]["cloud_scan_login"]["description"]
    zh_progress = chinese["config"]["progress"]["cloud_scan_login_wait"]
    assert "易来 APP 1.5.0" in zh_description
    assert "{qrcode}" in zh_description
    assert "{status}" in zh_description
    assert "{remaining_seconds}" in zh_description
    assert "{poll_count}" in zh_description
    assert "刷新" in zh_description
    assert "{remaining_seconds}" in zh_progress
    assert "{poll_count}" in zh_progress

    for payload in (strings, english):
        english_description = payload["config"]["step"]["cloud_scan_login"][
            "description"
        ]
        english_progress = payload["config"]["progress"]["cloud_scan_login_wait"]
        assert "Yeelight APP 1.5.0" in english_description
        assert "{qrcode}" in english_description
        assert "{status}" in english_description
        assert "{remaining_seconds}" in english_description
        assert "{poll_count}" in english_description
        assert "refresh" in english_description.casefold()
        assert "{remaining_seconds}" in english_progress
        assert "{poll_count}" in english_progress


def test_topology_repair_placeholders_match_translations(
    hass: HomeAssistant,
    mock_config_entry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Repairs 创建路径传入的占位符必须覆盖三份翻译文本."""
    expected_placeholders = set()
    for payload in _translation_payloads():
        description = payload["issues"]["device_topology_changed"]["description"]
        expected_placeholders.update(re.findall(r"{([^{}]+)}", description))

    created: dict[str, Any] = {}

    def capture_issue(*args: object, **kwargs: object) -> None:
        created.update(kwargs)

    monkeypatch.setattr(
        "custom_components.yeelight_pro.repair_issues.ir.async_create_issue",
        capture_issue,
    )
    monkeypatch.setattr(
        "custom_components.yeelight_pro.repair_issues.ir.async_delete_issue",
        lambda *args, **kwargs: None,
    )
    coordinator = type(
        "Coordinator",
        (),
        {
            "topology_generation": 2,
            "devices": {},
            "gateways": {},
            "areas": [{}],
            "rooms": {},
            "groups": {},
            "scenes": {},
        },
    )()

    async_create_topology_changed_issue(
        hass,
        mock_config_entry,
        coordinator,
        previous_generation=1,
    )

    assert set(created["translation_placeholders"]) == expected_placeholders
    assert "areas" in created["translation_placeholders"]


def test_strings_json_and_services_yaml_use_english_source() -> None:
    """strings.json 与 services.yaml 必须使用英文源文本，且与中英文翻译键完全同步."""
    base = Path(__file__).parents[1]
    strings_text = (base / "strings.json").read_text(encoding="utf-8")
    services_text = (base / "services.yaml").read_text(encoding="utf-8")
    en_payload = json.loads((base / "translations" / "en.json").read_text(encoding="utf-8"))
    zh_payload = json.loads((base / "translations" / "zh-Hans.json").read_text(encoding="utf-8"))
    strings_payload = json.loads(strings_text)

    cjk_pattern = re.compile(r"[\u4e00-\u9fff]")
    assert not cjk_pattern.search(strings_text)
    assert not cjk_pattern.search(services_text)
    assert strings_payload == en_payload
    assert (
        strings_payload["selector"]["lan_discovered_gateway"]["options"]["manual"]
        == en_payload["selector"]["lan_discovered_gateway"]["options"]["manual"]
    )
    assert cjk_pattern.search(
        zh_payload["selector"]["lan_discovered_gateway"]["options"]["manual"]
    )


def test_exception_messages_share_placeholders_across_languages() -> None:
    """每条 exceptions 文案在三份翻译里必须使用同一组占位符."""
    payloads = _translation_payloads()
    keys = set(payloads[0]["exceptions"])
    assert keys
    for payload in payloads:
        assert set(payload["exceptions"]) == keys
    for key in keys:
        placeholder_sets = [
            set(re.findall(r"{([^{}]+)}", payload["exceptions"][key]["message"]))
            for payload in payloads
        ]
        assert placeholder_sets[0] == placeholder_sets[1] == placeholder_sets[2], key


def test_selector_option_keys_pass_hassfest_key_rule() -> None:
    """hassfest 拒绝以 - 或 _ 开头/结尾的 selector option 翻译键."""
    valid_key = re.compile(r"^[a-z0-9]([a-z0-9_-]*[a-z0-9])?$")
    for payload in _translation_payloads():
        for selector_name, selector_payload in payload.get("selector", {}).items():
            for option_key in selector_payload.get("options", {}):
                assert valid_key.match(option_key), (selector_name, option_key)


def _translation_payloads() -> list[dict[str, Any]]:
    """Read production translation payloads used by the component."""
    base = Path(__file__).parents[1]
    return [
        json.loads((base / "strings.json").read_text()),
        json.loads((base / "translations" / "en.json").read_text()),
        json.loads((base / "translations" / "zh-Hans.json").read_text()),
    ]
