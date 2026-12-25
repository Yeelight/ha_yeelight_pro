"""The device filter cannot be edited from the gateway's partial device list."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.yeelight_pro.const import DOMAIN

from .degraded_helpers import (
    FakeGateway,
    make_cloud_entry,
    make_whole_home_client,
    set_up,
    start_degraded,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def _choose(hass: HomeAssistant, entry: Any, step: str) -> Any:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    with patch(
        "custom_components.yeelight_pro.options_flow.async_load_device_choices", return_value=()
    ):
        return await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": step}
        )


async def test_degraded_menu_offers_general_settings_only(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)
    await start_degraded(hass, entry, FakeGateway())

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert result["type"] == FlowResultType.MENU
    assert result["menu_options"] == ["general"]


@pytest.mark.parametrize("step", ["cloud_devices", "filter_categories"])
async def test_filter_step_opened_before_the_outage_does_not_save(
    hass: HomeAssistant, step: str
) -> None:
    entry = make_cloud_entry(hass)
    await set_up(hass, entry, make_whole_home_client())
    form = await _choose(hass, entry, step)
    assert form["type"] == FlowResultType.FORM
    before = dict(entry.options)
    hass.data[DOMAIN][entry.entry_id]["coordinator"].cloud_degraded = True

    result = await hass.config_entries.options.async_configure(form["flow_id"], {})

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "cloud_unavailable"
    assert dict(entry.options) == before


async def test_filter_confirmation_opened_before_the_outage_does_not_save(
    hass: HomeAssistant,
) -> None:
    entry = make_cloud_entry(hass)
    await set_up(hass, entry, make_whole_home_client())
    form = await _choose(hass, entry, "filter_categories")
    while form["step_id"] != "confirm_reload":
        form = await hass.config_entries.options.async_configure(
            form["flow_id"], {form["step_id"]: []}
        )
    before = dict(entry.options)
    hass.data[DOMAIN][entry.entry_id]["coordinator"].cloud_degraded = True

    result = await hass.config_entries.options.async_configure(form["flow_id"], {})

    assert result["type"] == FlowResultType.ABORT
    assert dict(entry.options) == before
