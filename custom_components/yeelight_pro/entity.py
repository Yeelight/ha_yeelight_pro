"""Shared base for entities that read the main Yeelight Pro coordinator."""

from __future__ import annotations

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .core.coordinator import YeelightProCoordinator


class YeelightProEntity(CoordinatorEntity[YeelightProCoordinator]):
    """Coordinator entity that is unavailable while no transport carries live state."""

    @property
    def available(self) -> bool:
        """Return whether cloud polling or the LAN gateway socket is live."""
        return self.coordinator.transport_available
