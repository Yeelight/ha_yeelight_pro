"""The startup entity_id migration gives the same result on every system language.

Each case is a registry entry an older release left behind. Maintenance runs
twice, the way it does on setup and again on the next refresh, and the entity
must end on the same entity_id whether the system language is English or
Simplified Chinese.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.yeelight_pro.entity_lifecycle import (
    async_reconcile_entity_registry,
)
from custom_components.yeelight_pro.localization import Localizer

from .entity_lifecycle_helpers import (
    FakeEntityRegistry,
    lifecycle_coordinator,
    patch_entity_registry,
    registry_entry,
)
from .localization_helpers import CHINESE_LOCALIZER, ENGLISH_LOCALIZER
from .projection_helpers import projection_payload

LANGUAGES = pytest.mark.parametrize(
    "localizer",
    [CHINESE_LOCALIZER, ENGLISH_LOCALIZER],
    ids=["zh-Hans", "en"],
)


def _double_switch() -> dict[str, Any]:
    """Return the two-key kitchen switch used by the channel cases."""
    return {
        "device_id": "311884747",
        "id": 311884747,
        "name": "厨房双键开关",
        "pid": 854018,
        "category": "relay_switch",
        "type": "switch",
        "online": True,
        "params": {"1-p": True, "2-p": False},
        "device_info": {
            "identifiers": [["yeelight_pro", "311884747"]],
            "name": "厨房双键开关",
            "manufacturer": "Yeelight",
            "model": "双键开关",
        },
    }


def _generic_switch() -> dict[str, Any]:
    """Return a private-deployment switch whose component had a generic name."""
    return {
        "device_id": "711884747",
        "id": 711884747,
        "name": "M1",
        "iot_category": "relay_switch",
        "category": "relay_switch",
        "type": "switch",
        "online": True,
        "params": {"1-p": True},
        "device_info": {
            "identifiers": [["yeelight_pro", "711884747"]],
            "name": "M1",
            "manufacturer": "Yeelight",
            "model": "开关面板",
        },
    }


def _named(payload: dict[str, Any], name: str) -> dict[str, Any]:
    payload["name"] = name
    payload["ha_device_instance"]["name"] = name
    payload["ha_device_instance"]["device_info"]["name"] = name
    return payload


def _color_light() -> dict[str, Any]:
    """Return a color light with a writable default-duration helper."""
    payload = _named(
        projection_payload(
            device_id="312613269",
            category="light",
            component_id="light",
            component_category="color light",
            state={"p": True, "dd": 300},
            params={"dd": 300},
        ),
        "彩光灯",
    )
    payload["ha_device_instance"]["components"][0]["name"] = "彩光灯"
    payload["ha_product_model"]["components"][0]["name"] = "彩光灯"
    payload["ha_product_model"]["components"][0]["properties"] = [
        {"prop_id": "p", "access": "read_write", "property_type": "bool"},
        {
            "prop_id": "dd",
            "name": "default duration",
            "access": "read_write",
            "property_type": "config",
            "format": "int",
            "value_range": {"min": 0, "max": 10000, "step": 100},
            "unit": "ms",
        },
    ]
    return payload


def _angle_light() -> dict[str, Any]:
    """Return an angle light whose beam angle is a number helper."""
    payload = _named(
        projection_payload(
            device_id="402",
            category="light",
            component_id="light",
            component_category="angle color temperature light",
            state={"p": True, "angle": 30},
            params={"angle": 30},
        ),
        "MBR Cove",
    )
    payload["ha_product_model"]["components"][0]["properties"] = [
        {"prop_id": "p", "access": "read_write"},
        {
            "prop_id": "angle",
            "access": "read_write",
            "format": "int",
            "value_range": {"min": 0, "max": 255, "step": 1},
        },
    ]
    return payload


def _presence_sensor() -> dict[str, Any]:
    """Return a presence sensor with a battery reading."""
    return _named(
        projection_payload(
            device_id="401",
            category="human_sensor",
            component_id="motion",
            component_category="human body infrared sensor",
            state={"mv": True, "bl": 80},
            properties=("mv", "bl"),
        ),
        "MBR presence",
    )


async def _maintain_twice(
    monkeypatch: pytest.MonkeyPatch,
    localizer: Localizer,
    devices: dict[int, dict[str, Any]],
    **entry: Any,
) -> list[str]:
    """Run registry maintenance twice and return the entity_id after each run."""
    registry = FakeEntityRegistry([registry_entry(**entry)])
    patch_entity_registry(monkeypatch, registry)
    coordinator = lifecycle_coordinator(data=devices, localizer=localizer)
    entity_ids = []
    for _ in range(2):
        await async_reconcile_entity_registry(
            SimpleNamespace(),
            SimpleNamespace(entry_id="entry_1"),
            coordinator,
        )
        entity_ids.append(registry.entries[0].entity_id)
    return entity_ids


@LANGUAGES
async def test_bare_channel_number_entity_id_moves_to_channel_label(
    monkeypatch: pytest.MonkeyPatch,
    localizer: Localizer,
) -> None:
    """An entity_id ending in a bare channel number moves once, to the Chinese label."""
    entity_ids = await _maintain_twice(
        monkeypatch,
        localizer,
        {311884747: _double_switch()},
        unique_id="yeelight_pro_311884747_switch_1",
        entity_id="switch.chu_fang_shuang_jian_kai_guan_1",
        domain="switch",
        original_name="1",
    )

    assert entity_ids == ["switch.chu_fang_shuang_jian_kai_guan_zuo_jian"] * 2


@LANGUAGES
async def test_raw_property_name_entity_id_moves_to_catalog_label(
    monkeypatch: pytest.MonkeyPatch,
    localizer: Localizer,
) -> None:
    """A helper entity_id built from the raw property name moves once."""
    entity_ids = await _maintain_twice(
        monkeypatch,
        localizer,
        {312613269: _color_light()},
        unique_id="yeelight_pro_312613269_light_dd_number",
        entity_id="number.cai_guang_deng_cai_guang_deng_cai_guang_deng_default_duration",
        domain="number",
        original_name="彩光灯 default duration",
    )

    assert entity_ids == ["number.cai_guang_deng_mo_ren_jian_bian_shi_chang"] * 2


@LANGUAGES
async def test_generic_component_entity_id_moves_to_channel_label(
    monkeypatch: pytest.MonkeyPatch,
    localizer: Localizer,
) -> None:
    """An entity_id built from a generic component name moves once."""
    entity_ids = await _maintain_twice(
        monkeypatch,
        localizer,
        {711884747: _generic_switch()},
        unique_id="yeelight_pro_711884747_switch_1",
        entity_id="switch.m1_kai_guan_zu_jian",
        domain="switch",
        original_name="右键",
    )

    assert entity_ids == ["switch.m1_hui_lu_1"] * 2


@LANGUAGES
async def test_doubled_domain_entity_id_moves_to_chinese_name(
    monkeypatch: pytest.MonkeyPatch,
    localizer: Localizer,
) -> None:
    """An entity_id that repeats the integration domain moves once."""
    entity_ids = await _maintain_twice(
        monkeypatch,
        localizer,
        {401: _presence_sensor()},
        unique_id="yeelight_pro_401_battery",
        entity_id="sensor.yeelight_pro_yeelight_pro_401_battery",
        domain="sensor",
        original_name="电量",
    )

    assert entity_ids == ["sensor.mbr_presence_dian_liang"] * 2


@LANGUAGES
async def test_doubled_device_name_entity_id_is_kept(
    monkeypatch: pytest.MonkeyPatch,
    localizer: Localizer,
) -> None:
    """The doubled device-name entity_id v1.0.7 registered stays as it is."""
    doubled = "switch.chu_fang_shuang_jian_kai_guan_chu_fang_shuang_jian_kai_guan_zuo_jian"

    entity_ids = await _maintain_twice(
        monkeypatch,
        localizer,
        {311884747: _double_switch()},
        unique_id="yeelight_pro_311884747_switch_1",
        entity_id=doubled,
        domain="switch",
        original_name="左键",
    )

    assert entity_ids == [doubled] * 2


@LANGUAGES
async def test_user_named_legacy_entity_id_is_kept(
    monkeypatch: pytest.MonkeyPatch,
    localizer: Localizer,
) -> None:
    """A legacy entity_id the user renamed in Home Assistant is never moved."""
    entity_ids = await _maintain_twice(
        monkeypatch,
        localizer,
        {311884747: _double_switch()},
        unique_id="yeelight_pro_311884747_switch_1",
        entity_id="switch.chu_fang_shuang_jian_kai_guan_1",
        domain="switch",
        original_name="1",
        name="灶台灯",
    )

    assert entity_ids == ["switch.chu_fang_shuang_jian_kai_guan_1"] * 2


@LANGUAGES
async def test_pinyin_entity_id_is_kept_after_an_english_name_was_stored(
    monkeypatch: pytest.MonkeyPatch,
    localizer: Localizer,
) -> None:
    """A pinyin entity_id stays after an English system stored an English name."""
    entity_ids = await _maintain_twice(
        monkeypatch,
        localizer,
        {401: _presence_sensor()},
        unique_id="yeelight_pro_401_battery",
        entity_id="sensor.mbr_presence_dian_liang",
        domain="sensor",
        original_name="Battery",
    )

    assert entity_ids == ["sensor.mbr_presence_dian_liang"] * 2


@LANGUAGES
async def test_number_helper_is_kept_when_its_stored_english_name_repeats_the_property(
    monkeypatch: pytest.MonkeyPatch,
    localizer: Localizer,
) -> None:
    """An English stored name that contains the property id does not move the entity.

    The entity_id differs from the Chinese target, so only the stored name
    could make it look like a legacy raw-property helper.
    """
    entity_ids = await _maintain_twice(
        monkeypatch,
        localizer,
        {402: _angle_light()},
        unique_id="yeelight_pro_402_light_angle_number",
        entity_id="number.mbr_cove_guang_shu_jiao_2",
        domain="number",
        original_name="Beam angle",
    )

    assert entity_ids == ["number.mbr_cove_guang_shu_jiao_2"] * 2
