"""Guard the climate entity against deprecated Home Assistant temperature APIs."""

from __future__ import annotations

import ast
from pathlib import Path

from homeassistant.const import UnitOfTemperature

from custom_components.yeelight_pro import climate as climate_module
from custom_components.yeelight_pro.climate import YeelightProClimate

from .projection_helpers import projection_payload


def _climate_payload() -> dict:
    """Build a schema-aware climate payload with known temperatures."""
    return projection_payload(
        device_id="12345",
        category="temp_control",
        component_id="air_conditioner",
        component_category="air_conditioner",
        state={"acp": True, "aco": True, "acm": 1, "acf": 4, "acct": 24, "actt": 26},
        params={"acp": True, "aco": True, "acm": 1, "acf": 4, "acct": 24, "actt": 26},
    )


def test_climate_defines_native_temperature_members() -> None:
    """Newer Home Assistant reads the native_* names, so the class must define them."""
    for name in (
        "native_current_temperature",
        "native_target_temperature",
        "native_temperature_unit",
    ):
        assert name in vars(YeelightProClimate), name


def test_climate_never_assigns_deprecated_temperature_unit_attribute() -> None:
    """climate.py must not assign _attr_temperature_unit, which newer HA deprecates."""
    tree = ast.parse(Path(climate_module.__file__).read_text(encoding="utf-8"))
    assigned: list[str] = []
    for node in ast.walk(tree):
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
        for target in targets:
            for sub in ast.walk(target):
                if isinstance(sub, ast.Attribute) and sub.attr == "_attr_temperature_unit":
                    assigned.append(sub.attr)
                if isinstance(sub, ast.Name) and sub.id == "_attr_temperature_unit":
                    assigned.append(sub.id)
    assert assigned == []


def test_climate_reports_same_values_through_old_and_native_names(
    mock_coordinator,
) -> None:
    """Old and native_* temperature names report identical values and unit."""
    mock_coordinator.get_device.return_value = _climate_payload()
    climate = YeelightProClimate(mock_coordinator, "12345")

    assert climate.current_temperature == 24
    assert climate.native_current_temperature == climate.current_temperature
    assert climate.target_temperature == 26
    assert climate.native_target_temperature == climate.target_temperature
    assert climate.temperature_unit == UnitOfTemperature.CELSIUS
    assert climate.native_temperature_unit == climate.temperature_unit
