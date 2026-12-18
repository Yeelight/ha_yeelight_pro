"""Device projections behind English entity IDs and the ID migration are reused.

A device is projected once for the English names of the entities it adds, and
projected again as soon as anything a name depends on changes. Registry
maintenance projects the house in Chinese only when an entry could migrate.
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.yeelight_pro import entity_english_id, entity_lifecycle
from custom_components.yeelight_pro.entity_candidates import (
    iter_device_entity_candidates,
)
from custom_components.yeelight_pro.entity_english_id import device_english_object_id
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
from .test_entity_lifecycle_entity_id_languages import _double_switch, _presence_sensor


def _battery_unique_id(payload: dict[str, Any]) -> str:
    candidates = iter_device_entity_candidates(payload, localizer=ENGLISH_LOCALIZER)
    return next(
        candidate.unique_id
        for candidate in candidates
        if candidate.platform == "sensor" and candidate.name == "Battery"
    )


def _coordinator(payload: dict[str, Any], localizer: Localizer) -> SimpleNamespace:
    return SimpleNamespace(
        localizer=localizer,
        hide_unknown_entities=False,
        get_device=lambda device_id: payload if str(device_id) == "401" else None,
    )


@pytest.fixture
def projections(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record each device projection made for English entity IDs."""
    calls: list[str] = []

    def counting(payload: Any, **kwargs: Any) -> Iterator[Any]:
        calls.append(str(payload.get("device_id")))
        return iter_device_entity_candidates(payload, **kwargs)

    monkeypatch.setattr(entity_english_id, "iter_device_entity_candidates", counting)
    return calls


def test_device_is_projected_once_for_its_entities(projections: list[str]) -> None:
    """Several entities of one unchanged device share one projection."""
    payload = _presence_sensor()
    coordinator = _coordinator(payload, CHINESE_LOCALIZER)
    battery = _battery_unique_id(payload)

    for _ in range(3):
        object_id = device_english_object_id(
            coordinator, 401, domain="sensor", unique_id=battery
        )

    assert (object_id, projections) == ("MBR presence Battery", ["401"])


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda payload, coordinator: payload.update(name="Hall"), id="renamed"),
        pytest.param(
            lambda payload, coordinator: payload["params"].update(bl=5), id="params-in-place"
        ),
        pytest.param(
            lambda payload, coordinator: payload.update(online=False), id="online"
        ),
        pytest.param(
            lambda payload, coordinator: setattr(coordinator, "hide_unknown_entities", True),
            id="hide-unknown-option",
        ),
        pytest.param(
            lambda payload, coordinator: setattr(coordinator, "localizer", ENGLISH_LOCALIZER),
            id="localizer",
        ),
    ],
)
def test_device_is_projected_again_after_a_change(projections: list[str], change: Any) -> None:
    """A change to the payload, the unknown-entity option or the localizer reprojects."""
    payload = _presence_sensor()
    coordinator = _coordinator(payload, CHINESE_LOCALIZER)
    battery = _battery_unique_id(payload)
    device_english_object_id(coordinator, 401, domain="sensor", unique_id=battery)

    change(payload, coordinator)
    device_english_object_id(coordinator, 401, domain="sensor", unique_id=battery)

    assert projections == ["401", "401"]


def test_renamed_device_gives_new_entities_the_new_name(projections: list[str]) -> None:
    """An entity added after the device is renamed uses the new device name."""
    payload = _presence_sensor()
    coordinator = _coordinator(payload, CHINESE_LOCALIZER)
    battery = _battery_unique_id(payload)
    device_english_object_id(coordinator, 401, domain="sensor", unique_id=battery)

    payload["name"] = "Hall Presence"

    assert (
        device_english_object_id(coordinator, 401, domain="sensor", unique_id=battery)
        == "Hall Presence Battery"
    )


async def _reconcile_languages(
    monkeypatch: pytest.MonkeyPatch,
    devices: dict[int, dict[str, Any]],
    **entry: Any,
) -> list[str]:
    """Run registry maintenance on an English system; return each projection's language."""
    languages: list[str] = []
    collect = entity_lifecycle.collect_entity_candidates

    def recording(coordinator: Any, *, localizer: Localizer) -> Any:
        languages.append(localizer.language)
        return collect(coordinator, localizer=localizer)

    monkeypatch.setattr(entity_lifecycle, "collect_entity_candidates", recording)
    patch_entity_registry(monkeypatch, FakeEntityRegistry([registry_entry(**entry)]))
    await async_reconcile_entity_registry(
        SimpleNamespace(),
        SimpleNamespace(entry_id="entry_1"),
        lifecycle_coordinator(data=devices, localizer=ENGLISH_LOCALIZER),
    )
    return languages


async def test_steady_reconcile_skips_the_chinese_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With nothing to migrate, maintenance projects the house in English only."""
    payload = _presence_sensor()

    languages = await _reconcile_languages(
        monkeypatch,
        {401: payload},
        unique_id=_battery_unique_id(payload),
        entity_id="sensor.mbr_presence_battery",
        domain="sensor",
        original_name="Battery",
    )

    assert languages == ["en"]


async def test_reconcile_projects_in_chinese_for_a_migratable_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An entry the migration may move gets its Chinese target, projected once."""
    languages = await _reconcile_languages(
        monkeypatch,
        {311884747: _double_switch()},
        unique_id="yeelight_pro_311884747_switch_1",
        entity_id="switch.chu_fang_shuang_jian_kai_guan_1",
        domain="switch",
        original_name="1",
    )

    assert languages == ["en", "zh-Hans"]
