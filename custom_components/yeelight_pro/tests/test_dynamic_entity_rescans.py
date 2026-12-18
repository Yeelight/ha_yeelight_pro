"""The dynamic entity scan must rebuild candidates only when its inputs changed.

Each platform registers one scan listener. Rebuilding every candidate entity on
every coordinator notification cost about 40% of a cloud poll's listener time.
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from homeassistant.helpers.entity import Entity

from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.core.poll_wakeups import DYNAMIC_ENTITY_CONTEXT
from custom_components.yeelight_pro.dynamic_entities import async_track_dynamic_entities

from .dynamic_entity_helpers import DummyEntity, entry_with_unload_hook


class _Scan:
    """A tracked platform whose entity factory counts its calls."""

    def __init__(self) -> None:
        """Track a platform on a coordinator with one lamp."""
        self.coordinator = SimpleNamespace(
            hass=None,
            topology_generation=1,
            options={"hide_unknown_entities": True},
            data={1: {"id": 1, "params": {"p": True}}},
        )
        self.factory_calls = 0
        self.contexts: list[Any] = []
        self._listeners: list[Callable[[], None]] = []
        self.coordinator.async_add_listener = self._add_listener
        async_track_dynamic_entities(
            entry_with_unload_hook(),
            self.coordinator,  # type: ignore[arg-type]
            MagicMock(),
            self._factory,
            logger=MagicMock(),
            platform_name="light",
        )

    def _add_listener(self, listener: Callable[[], None], context: Any = None) -> Callable[[], None]:
        """Record the scan listener and the context it registers with."""
        self._listeners.append(listener)
        self.contexts.append(context)
        return lambda: None

    def _factory(self, coordinator: Any) -> list[Entity]:
        """Return one candidate per device and count the rebuild."""
        self.factory_calls += 1
        return [DummyEntity(f"{DOMAIN}_{device_id}") for device_id in coordinator.data]

    def notify(self) -> None:
        """Fire the scan listener like a coordinator notification would."""
        for listener in self._listeners:
            listener()


def test_scan_registers_with_the_dynamic_entity_context() -> None:
    """Scoped poll notifications reach the scan through its own context."""
    scan = _Scan()

    assert scan.contexts == [DYNAMIC_ENTITY_CONTEXT]


def test_notification_with_unchanged_inputs_skips_the_rebuild() -> None:
    """A wake-all caused by, say, a scene state change does not rebuild entities."""
    scan = _Scan()
    assert scan.factory_calls == 1

    scan.notify()

    assert scan.factory_calls == 1


def test_changed_device_data_rebuilds_candidates() -> None:
    """A poll that replaced a device payload with different content rescans."""
    scan = _Scan()

    scan.coordinator.data = {1: {"id": 1, "params": {"p": True, "pm": 12}}}
    scan.notify()

    assert scan.factory_calls == 2


def test_changed_options_rebuild_candidates() -> None:
    """Options such as hide_unknown_entities decide which entities exist."""
    scan = _Scan()

    scan.coordinator.options = {"hide_unknown_entities": False}
    scan.notify()

    assert scan.factory_calls == 2


def test_new_topology_generation_rebuilds_candidates() -> None:
    """A topology change always rescans."""
    scan = _Scan()

    scan.coordinator.topology_generation = 2
    scan.notify()

    assert scan.factory_calls == 2
