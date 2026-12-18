"""Language-neutral model choices for Yeelight devices.

Model selection never produces display text. It returns either Yeelight's own
text (an official or cloud product name) or a ``model_*`` key from the
``common`` section of the translation files, and the registry boundary renders
that choice in the system language. Payloads and classification keep the
choice as chosen, so classification cannot change with the system language.
"""

from __future__ import annotations

from typing import Any

MODEL_KEY_PREFIX = "model_"

CATEGORY_MODEL_KEYS: dict[str, str] = {
    "light": "model_light",
    "contact_sensor": "model_door_sensor",
    "human_sensor": "model_motion_sensor",
    "light_sensor": "model_light_sensor",
    "curtain": "model_curtain",
    "temp_control": "model_climate_device",
    "relay_switch": "model_relay_switch",
    "scene_panel": "model_scene_panel",
    "knob_switch": "model_knob_switch",
    "gateway": "model_gateway",
}

SCREEN_MODEL_KEYS = frozenset({
    "model_full_screen_panel",
    "model_panoramic_screen",
    "model_smart_screen",
    "model_knob_screen",
})


def is_model_key(value: Any) -> bool:
    """Return whether a model choice is a translation key, not Yeelight text."""
    return isinstance(value, str) and value.startswith(MODEL_KEY_PREFIX)


__all__ = [
    "CATEGORY_MODEL_KEYS",
    "MODEL_KEY_PREFIX",
    "SCREEN_MODEL_KEYS",
    "is_model_key",
]
