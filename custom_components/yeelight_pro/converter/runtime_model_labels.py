"""Runtime-inferred model keys derived from capability evidence."""

from __future__ import annotations

from ..core.model_keys import CATEGORY_MODEL_KEYS

_CAPABILITY_MODEL_KEYS = {
    **{
        category: CATEGORY_MODEL_KEYS[category]
        for category in (
            "contact_sensor",
            "human_sensor",
            "light_sensor",
            "curtain",
            "temp_control",
            "knob_switch",
            "scene_panel",
        )
    },
    "relay_switch": "model_switch_controller",
}


def capability_model_name(runtime_category: str | None, fallback: str) -> str:
    """Return a neutral model choice from runtime capability evidence."""
    if runtime_category in _CAPABILITY_MODEL_KEYS:
        return _CAPABILITY_MODEL_KEYS[runtime_category]
    return runtime_category or fallback


__all__ = ["capability_model_name"]
