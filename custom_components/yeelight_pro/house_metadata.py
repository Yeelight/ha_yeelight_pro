"""House-level metadata helpers for Yeelight Pro entities."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo

from .const import CONF_HOUSE_NAME, DOMAIN
from .identity import coordinator_identity_scope, scoped_house_identifier
from .localization import SUPPORTED_LANGUAGES, Localizer

_HOUSE_PLACEHOLDER_RE = re.compile(
    r"^(?:house|home|project|yeelight(?:\s+pro)?)\s+(?=[\w:-]*\d)[\w:-]+$",
    re.IGNORECASE,
)
_DEFAULT_HOUSE_KEY = "placeholder_default_home"


def house_name_from_data(
    entry_data: Mapping[str, Any] | None,
    *,
    localizer: Localizer,
) -> str:
    """Return the house name stored on a config entry, in the system language.

    A stored default home name, written in either language by an earlier
    setup, is the placeholder, so it shows in the system language.
    """
    if isinstance(entry_data, Mapping):
        name = friendly_house_name(entry_data.get(CONF_HOUSE_NAME))
        if name and not _is_default_house_name(name, localizer):
            return name
    return localizer.text(_DEFAULT_HOUSE_KEY)


def house_device_fields(coordinator: Any, *, localizer: Localizer) -> dict[str, Any]:
    """Return the shared house device's identity and labels as a plain dict.

    Integration code reads these fields directly. Home Assistant's ``DeviceInfo``
    became a dataclass that can no longer be read like a dict, so only entities
    get the wrapped form from :func:`house_device_info`.
    """
    base_name = _coordinator_house_name(coordinator) or house_name_from_data(
        getattr(coordinator, "entry_data", None),
        localizer=localizer,
    )
    return {
        "identifiers": house_device_identifiers(coordinator),
        "manufacturer": "Yeelight",
        "model": localizer.text("model_home"),
        "name": base_name,
    }


def house_device_identifiers(coordinator: Any) -> set[tuple[str, str]]:
    """Return the shared house device's registry identifiers."""
    house_id = _text(getattr(coordinator, "house_id", None)) or "0"
    scope = coordinator_identity_scope(coordinator)
    return {(DOMAIN, scoped_house_identifier(scope, house_id))}


def house_device_info(coordinator: Any, *, localizer: Localizer) -> DeviceInfo:
    """返回家庭级辅助实体交给 HA 的 device_info。"""
    return DeviceInfo(**house_device_fields(coordinator, localizer=localizer))


def house_name_from_choice(
    choices: Mapping[Any, str],
    house_id: Any,
    *,
    localizer: Localizer,
) -> str:
    """Resolve a selected house id back to the friendly choice label."""
    return friendly_house_name(choices.get(house_id)) or localizer.text(_DEFAULT_HOUSE_KEY)


def _coordinator_house_name(coordinator: Any) -> str | None:
    """返回 coordinator 缓存中的首个 LAN 房屋/整屋节点名称。"""
    houses = getattr(coordinator, "houses", None)
    if not isinstance(houses, list):
        return None
    for house in houses:
        if isinstance(house, Mapping) and (name := friendly_house_name(house.get("name"))):
            return name
    return None


def friendly_house_name(value: Any) -> str | None:
    """Return a user-facing house label, dropping generated id placeholders."""
    text = _text(value)
    if text is None or is_house_placeholder_name(text):
        return None
    return text


def is_house_placeholder_name(value: Any) -> bool:
    """Return whether a house label is only a generated id placeholder."""
    text = _text(value)
    if text is None:
        return False
    return bool(_HOUSE_PLACEHOLDER_RE.match(text))


def _is_default_house_name(name: str, localizer: Localizer) -> bool:
    """Return whether ``name`` is the default home name in a supported language."""
    return any(
        localizer.in_language(language).get(_DEFAULT_HOUSE_KEY) == name
        for language in SUPPORTED_LANGUAGES
    )


def _text(value: Any) -> str | None:
    text = str(value).strip() if value not in (None, "") else ""
    return text or None


__all__ = [
    "friendly_house_name",
    "house_device_fields",
    "house_device_identifiers",
    "house_device_info",
    "house_name_from_choice",
    "house_name_from_data",
    "is_house_placeholder_name",
]
