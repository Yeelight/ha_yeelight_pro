"""Local gateway control in the options of Cloud and Private entries."""

from __future__ import annotations

from typing import Any

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.yeelight_pro.const import (
    CONF_LAN_AVAILABILITY_GRACE,
    CONF_LOCAL_GATEWAY_CONTROL,
    CONF_LOCAL_GATEWAY_HOST,
    CONF_LOCAL_GATEWAY_PORT,
    CONF_PRIVATE_PUSH_DOMAIN,
    DEFAULT_LOCAL_GATEWAY_PORT,
    DOMAIN,
)

from .degraded_helpers import (
    FakeGateway,
    cloud_client,
    gateway_runtime,
    make_cloud_entry,
    make_private_entry,
    make_whole_home_client,
    set_up,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

GATEWAY = {
    CONF_LOCAL_GATEWAY_CONTROL: True,
    CONF_LOCAL_GATEWAY_HOST: "192.0.2.10",
    CONF_LOCAL_GATEWAY_PORT: 65444,
}


async def _open_general(hass: HomeAssistant, entry: Any) -> Any:
    options = hass.config_entries.options
    menu = await options.async_init(entry.entry_id)
    return await options.async_configure(menu["flow_id"], {"next_step_id": "general"})


def _defaults(form: Any) -> dict[str, Any]:
    return {marker.schema: marker.default() for marker in form["data_schema"].schema}


async def _save(hass: HomeAssistant, entry: Any, **changes: Any) -> None:
    """Open the general form, change some fields and confirm."""
    form = await _open_general(hass, entry)
    options = hass.config_entries.options
    confirm = await options.async_configure(form["flow_id"], {**_defaults(form), **changes})
    result = await options.async_configure(confirm["flow_id"], {})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


@pytest.mark.parametrize("make_entry", [make_cloud_entry, make_private_entry])
async def test_form_offers_the_control_turned_off(hass: HomeAssistant, make_entry: Any) -> None:
    entry = make_entry(hass)
    await set_up(hass, entry, make_whole_home_client())

    defaults = _defaults(await _open_general(hass, entry))

    assert defaults[CONF_LOCAL_GATEWAY_CONTROL] is False
    assert defaults[CONF_LOCAL_GATEWAY_HOST] == ""
    assert defaults[CONF_LOCAL_GATEWAY_PORT] == DEFAULT_LOCAL_GATEWAY_PORT
    assert CONF_LAN_AVAILABILITY_GRACE not in defaults


async def test_turning_the_control_on_reloads_with_the_gateway_and_is_kept(
    hass: HomeAssistant,
) -> None:
    entry = make_cloud_entry(hass)
    gateway = FakeGateway(nodes=None)
    client = make_whole_home_client()
    await set_up(hass, entry, client)
    first = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    with cloud_client(client), gateway_runtime(gateway):
        await _save(hass, entry, **GATEWAY)

        assert GATEWAY.items() <= entry.options.items()
        assert hass.data[DOMAIN][entry.entry_id]["coordinator"] is not first
        assert (gateway.host, gateway.port, gateway.starts) == ("192.0.2.10", 65444, 1)

        await _save(hass, entry)

    assert GATEWAY.items() <= entry.options.items()


async def test_private_entry_keeps_its_push_settings(hass: HomeAssistant) -> None:
    entry = make_private_entry(hass)
    client = make_whole_home_client()
    await set_up(hass, entry, client)

    with cloud_client(client), gateway_runtime(FakeGateway(nodes=None)):
        await _save(
            hass, entry, **GATEWAY, **{CONF_PRIVATE_PUSH_DOMAIN: "ws://192.0.2.21:7779"}
        )

    assert GATEWAY.items() <= entry.options.items()
    assert entry.data[CONF_PRIVATE_PUSH_DOMAIN] == "ws://192.0.2.21:7779/ws"


async def test_no_gateway_connection_while_the_control_is_off(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass, **{**GATEWAY, CONF_LOCAL_GATEWAY_CONTROL: False})
    gateway = FakeGateway()

    with gateway_runtime(gateway):
        await set_up(hass, entry, make_whole_home_client())

    assert gateway.starts == 0
