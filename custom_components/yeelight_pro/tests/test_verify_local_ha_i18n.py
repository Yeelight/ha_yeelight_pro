"""Local HA installed i18n verification tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from scripts.verify_local_ha import (
    DEFAULT_ENTITY_COUNTS,
    VerificationReport,
    verify_i18n_contracts,
    verify_storage,
)

from .i18n_helpers import translation_payload, write_installed_i18n
from .storage_verifier_helpers import (
    config_entry,
    write_storage,
    yeelight_devices,
    yeelight_entities,
)

ENGLISH_SELECT_NAMES = ("Active room", "Active group", "Active scene")
CHINESE_SELECT_NAMES = ("当前房间", "当前灯组", "当前场景")


def test_verify_i18n_contracts_accepts_current_translation_boundary(
    tmp_path: Path,
) -> None:
    """i18n verifier 应接受当前安装态三份翻译和服务字段边界."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    write_installed_i18n(install_root)
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert report.ok
    assert any("i18n translations" in fact for fact in report.facts)
    metric = report.metrics["i18n_translations"]
    assert isinstance(metric, dict)
    assert metric["files"] == [
        "strings.json",
        "translations/en.json",
        "translations/zh-Hans.json",
    ]
    assert metric["service_fields"] == {
        "cleanup_registry": ["audit_id", "confirm", "entry_id"],
        "debug_emit_push_payload": [
            "entity_id",
            "node_type",
            "params",
            "payload_shape",
            "source_device_id",
        ],
        "get_gateway_health": ["entry_id"],
        "refresh": ["refresh_product_schemas"],
    }


def test_verify_i18n_contracts_rejects_leaf_key_drift(tmp_path: Path) -> None:
    """任一翻译文件少一个叶子 key 都应阻断本地 HA 验证."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    payload = translation_payload()
    del payload["options"]["step"]["general"]["data"]["debug_mode"]
    write_installed_i18n(install_root, english=payload)
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert not report.ok
    assert any("translation leaf paths mismatch" in failure for failure in report.failures)
    assert any("debug_mode" in failure for failure in report.failures)


def test_verify_i18n_contracts_rejects_options_under_config_path(
    tmp_path: Path,
) -> None:
    """options flow 翻译放在 config.options 时浏览器会显示原始字段名，必须阻断."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    payload = translation_payload()
    payload["config"]["options"] = payload.pop("options")
    write_installed_i18n(install_root, strings=payload, english=payload, chinese=payload)
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert not report.ok
    assert any("not config.options" in failure for failure in report.failures)
    assert any("options.step.general.data" in failure for failure in report.failures)


def test_verify_i18n_contracts_rejects_missing_required_service_translation(
    tmp_path: Path,
) -> None:
    """服务本身缺 name/description 翻译时应阻断 release 合同."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    payload = translation_payload()
    del payload["services"]["assign_areas"]["description"]
    write_installed_i18n(install_root, chinese=payload)
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert not report.ok
    assert any(
        "services.assign_areas.description" in failure
        for failure in report.failures
    )


def test_verify_i18n_contracts_rejects_unexpected_translated_service_field(
    tmp_path: Path,
) -> None:
    """翻译不存在于 services.yaml 的服务字段时应显式失败."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    payload = translation_payload()
    payload["services"]["refresh"]["fields"]["ghost_field"] = {
        "name": "Ghost",
        "description": "Unexpected translated field.",
    }
    write_installed_i18n(install_root, strings=payload, english=payload, chinese=payload)
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert not report.ok
    assert any(
        "i18n service field translations unexpected for refresh" in failure
        for failure in report.failures
    )
    assert any("ghost_field" in failure for failure in report.failures)


def test_verify_i18n_contracts_rejects_untranslated_option_schema_key(
    tmp_path: Path,
) -> None:
    """安装态 options schema 新增字段但未翻译时应阻断."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    write_installed_i18n(install_root, extra_option_key="future_option")
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert not report.ok
    assert any("future_option" in failure for failure in report.failures)


def test_verify_i18n_contracts_rejects_untranslated_selector_option(
    tmp_path: Path,
) -> None:
    """selector translation_key 的枚举值缺翻译时应阻断."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    payload = translation_payload()
    del payload["selector"]["device_import_filter_mode"]["options"]["and"]
    write_installed_i18n(install_root, strings=payload, english=payload, chinese=payload)
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert not report.ok
    assert any(
        "selector.device_import_filter_mode.options.and" in failure
        for failure in report.failures
    )


def test_verify_i18n_contracts_rejects_scan_login_guidance_drift(
    tmp_path: Path,
) -> None:
    """扫码登录翻译缺二维码、倒计时、轮询或刷新提示时应阻断."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    payload = translation_payload()
    payload["config"]["step"]["cloud_scan_login"]["description"] = (
        "Open Yeelight APP and scan the QR code. Status: {status}."
    )
    payload["config"]["progress"]["cloud_scan_login_wait"] = (
        "Waiting for scan authorization. Status: {status}."
    )
    write_installed_i18n(install_root, english=payload)
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert not report.ok
    assert any("Yeelight APP 1.5.0" in failure for failure in report.failures)
    assert any("refresh" in failure for failure in report.failures)
    assert any("qrcode" in failure for failure in report.failures)
    assert any("remaining_seconds" in failure for failure in report.failures)
    assert any("poll_count" in failure for failure in report.failures)


def test_verify_i18n_contracts_rejects_unknown_repair_placeholder(
    tmp_path: Path,
) -> None:
    """翻译文本引用 runtime 未提供的 Repairs 占位符时应阻断."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    payload = translation_payload()
    payload["issues"]["device_topology_changed"]["description"] += " {ghost}"
    write_installed_i18n(install_root, strings=payload, english=payload, chinese=payload)
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert not report.ok
    assert any("ghost" in failure for failure in report.failures)
    assert any("runtime placeholders missing" in failure for failure in report.failures)


def test_verify_i18n_contracts_rejects_untranslated_repair_placeholder(
    tmp_path: Path,
) -> None:
    """runtime 新增 Repairs 占位符但翻译未使用时应阻断."""
    install_root = tmp_path / "custom_components" / "yeelight_pro"
    write_installed_i18n(install_root, extra_repair_placeholder="future")
    report = VerificationReport()

    verify_i18n_contracts(install_root, report)

    assert not report.ok
    assert any("future" in failure for failure in report.failures)
    assert any(
        "translation placeholders missing runtime keys" in failure
        for failure in report.failures
    )


def _verify_house_storage(
    config_dir: Path,
    *,
    language: str | None,
    devices: list[dict[str, Any]] | None = None,
    select_names: tuple[str, ...] | None = None,
) -> VerificationReport:
    """Run the storage verifier on a house saved by an HA with ``language``."""
    if language is not None:
        write_storage(config_dir, "core.config", {"language": language})
    entities: list[dict[str, Any]] = list(yeelight_entities())
    selects = [entity for entity in entities if entity["unique_id"].endswith(
        ("_select_room", "_select_group", "_select_scene")
    )]
    for entity, name in zip(selects, select_names or ()):
        entity["original_name"] = name
    write_storage(config_dir, "core.config_entries", {"entries": [config_entry()]})
    write_storage(config_dir, "core.device_registry", {"devices": devices or yeelight_devices()})
    write_storage(config_dir, "core.entity_registry", {"entities": entities})
    report = VerificationReport()
    verify_storage(
        config_dir,
        report,
        expected_config_entries=1,
        expected_devices=2,
        expected_entities=sum(DEFAULT_ENTITY_COUNTS.values()),
        expected_entity_counts=DEFAULT_ENTITY_COUNTS,
    )
    return report


def _failures_with(report: VerificationReport, text: str) -> list[str]:
    return [failure for failure in report.failures if text in failure]


@pytest.mark.parametrize(
    ("language", "names", "accepted"),
    [
        ("en", ENGLISH_SELECT_NAMES, True),
        ("de", ENGLISH_SELECT_NAMES, True),
        ("en", CHINESE_SELECT_NAMES, False),
        ("zh-Hans", CHINESE_SELECT_NAMES, True),
        ("zh-Hans", ENGLISH_SELECT_NAMES, False),
        (None, CHINESE_SELECT_NAMES, True),
        (None, ENGLISH_SELECT_NAMES, True),
    ],
)
def test_house_select_names_follow_the_system_language(
    tmp_path: Path,
    language: str | None,
    names: tuple[str, ...],
    accepted: bool,
) -> None:
    """House selectors are named in Chinese only on a zh-Hans system."""
    report = _verify_house_storage(tmp_path, language=language, select_names=names)

    assert bool(_failures_with(report, "house selector")) is not accepted


@pytest.mark.parametrize(
    ("language", "model", "failure"),
    [
        ("en", "Color light", None),
        ("en", "Light", "generic model labels"),
        ("en", "彩光灯", "in Chinese on an English system"),
        ("en", "筒灯", "in Chinese on an English system"),
        ("zh-Hans", "彩光灯", None),
        ("zh-Hans", "筒灯", None),
        ("zh-Hans", "灯具", "generic model labels"),
        (None, "彩光灯", None),
    ],
)
def test_device_models_follow_the_system_language(
    tmp_path: Path,
    language: str | None,
    model: str,
    failure: str | None,
) -> None:
    """Models are Chinese only on zh-Hans, and broad models fail in either language."""
    devices = yeelight_devices()
    for device in devices:
        device["model"] = model

    report = _verify_house_storage(tmp_path, language=language, devices=devices)

    language_failures = [
        text
        for text in report.failures
        if "generic model labels" in text or "in Chinese on an English system" in text
    ]
    assert language_failures == ([] if failure is None else _failures_with(report, failure))
    assert bool(language_failures) is (failure is not None)


@pytest.mark.parametrize(
    ("language", "house_name", "house_model", "failures"),
    [
        ("en", "Yeelight home", "Yeelight Pro home", []),
        ("en", "易来家庭", "Yeelight Pro home", ["house helper names"]),
        ("en", "Yeelight home", "Yeelight Pro 家庭", ["in Chinese on an English system"]),
        ("zh-Hans", "易来家庭", "Yeelight Pro 家庭", []),
        ("zh-Hans", "Yeelight home", "Yeelight Pro 家庭", ["house helper names"]),
        (None, "易来家庭", "Yeelight Pro 家庭", []),
    ],
)
def test_house_helper_device_follows_the_system_language(
    tmp_path: Path,
    language: str | None,
    house_name: str,
    house_model: str,
    failures: list[str],
) -> None:
    """The default house name and model are written in the system language."""
    devices = [
        *yeelight_devices(),
        {
            "id": "house-device",
            "identifiers": [["yeelight_pro", "1"]],
            "name": house_name,
            "manufacturer": "Yeelight",
            "model": house_model,
        },
    ]
    for device in devices[:2]:
        device["model"] = "Color light" if language != "zh-Hans" else "彩光灯"

    report = _verify_house_storage(tmp_path, language=language, devices=devices)

    found = [
        marker
        for marker in ("house helper names", "in Chinese on an English system")
        if _failures_with(report, marker)
    ]
    assert found == failures
