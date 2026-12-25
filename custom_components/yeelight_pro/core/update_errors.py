"""Update errors that tell an unavailable cloud from other failures."""

from __future__ import annotations

from homeassistant.helpers.update_coordinator import UpdateFailed

from .exceptions import is_cloud_unavailable


class CloudUnavailableUpdate(UpdateFailed):
    """The cloud could not be reached or answered with a server error."""


def update_error(message: str, err: Exception) -> UpdateFailed:
    """Return the update error that keeps whether ``err`` means an unavailable cloud."""
    return CloudUnavailableUpdate(message) if is_cloud_unavailable(err) else UpdateFailed(message)


__all__ = ["CloudUnavailableUpdate", "update_error"]
