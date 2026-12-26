"""Guards for Home Assistant API changes that only newer releases report.

The CI run on the newest test harness cannot see everything Home Assistant
2026.12 reports, so these checks hold the same line on every HA version.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yeelight_pro import house_metadata, node_device
from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.entity_candidates import iter_entity_candidates
from custom_components.yeelight_pro.ha_device_registry import (
    active_device_identifiers,
    async_sync_gateway_devices,
)
from custom_components.yeelight_pro.identity import (
    entry_identity_scope,
    scoped_house_identifier,
)

from .entity_candidate_test_helpers import _Coordinator, _uid
from .ha_device_registry_helpers import DeviceRegistryCoordinator, registry_device
from .localization_helpers import CHINESE_LOCALIZER

_SCOPE_HOUSE_12345 = entry_identity_scope({}, 12345)


class _StrictDeviceInfo:
    """Stand-in for HA 2026.12's dataclass ``DeviceInfo``: fields only, no mapping access."""

    def __init__(self, **fields: Any) -> None:
        """Store each keyword field as an attribute."""
        for key, value in fields.items():
            setattr(self, key, value)


@pytest.fixture
def strict_device_info(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every ``device_info`` builder return an object that cannot be read like a dict."""
    for module in (house_metadata, node_device):
        monkeypatch.setattr(module, "DeviceInfo", _StrictDeviceInfo)


@pytest.mark.usefixtures("strict_device_info")
def test_node_light_names_do_not_read_device_info_as_mapping() -> None:
    """The whole-home light drops its name and area lights keep theirs."""
    coordinator = _Coordinator(
        data={},
        areas=[{"id": "area_1", "name": "一楼"}],
        houses=[{"id": "house_1", "name": "星河暖居"}],
        house_id=12345,
    )

    candidates = {(item.platform, item.unique_id): item for item in iter_entity_candidates(coordinator, localizer=CHINESE_LOCALIZER)}

    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "house", "house_1", "light"))].name is None
    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "area", "area_1", "light"))].name == "一楼"


@pytest.mark.usefixtures("strict_device_info")
def test_analytics_object_ids_do_not_read_device_info_as_mapping() -> None:
    """House analytics sensors keep their house-based suggested object id."""
    coordinator = _Coordinator(data={}, house_id=12345, analytics_enabled=True)

    candidates = {(item.platform, item.unique_id): item for item in iter_entity_candidates(coordinator, localizer=CHINESE_LOCALIZER)}

    alarm_total = candidates[("sensor", _uid(_SCOPE_HOUSE_12345, "analytics", "alarm_total"))]
    assert alarm_total.suggested_object_id == "易来家庭 报警总数"


@pytest.mark.usefixtures("strict_device_info")
async def test_house_device_registry_sync_does_not_read_device_info_as_mapping(
    hass: HomeAssistant,
) -> None:
    """Registry sync creates the house device and counts it as active."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="entry-1")
    entry.add_to_hass(hass)
    coordinator = DeviceRegistryCoordinator({})
    scope = entry_identity_scope(coordinator.entry_data, coordinator.house_id)
    house_identifier = (DOMAIN, scoped_house_identifier(scope, coordinator.house_id))

    await async_sync_gateway_devices(hass, entry, coordinator)

    house_device = registry_device(hass, entry.entry_id, house_identifier)
    assert house_device is not None
    assert house_device.name == "绿地中央公园"
    assert house_device.manufacturer == "Yeelight"
    assert house_device.model == "Yeelight Pro 家庭"
    assert house_identifier in active_device_identifiers(coordinator)


def test_runtime_modules_do_not_import_the_undefined_sentinel() -> None:
    """Newer HA deprecates the UNDEFINED alias, so runtime code passes only changed fields."""
    package = Path(house_metadata.__file__).parent
    offenders: list[str] = []
    for path in sorted(package.rglob("*.py")):
        if "tests" in path.relative_to(package).parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "homeassistant.helpers.typing":
                names = {alias.name for alias in node.names}
                if names & {"UNDEFINED", "UndefinedType"}:
                    offenders.append(str(path.relative_to(package)))
    assert offenders == []
