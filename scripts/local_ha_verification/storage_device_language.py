"""System-language checks for Yeelight Pro device registry entries."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import re
from typing import Any

from .i18n_payloads import ENGLISH, DisplayText
from .report import VerificationReport

CJK = re.compile(r"[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]")


def orphaned_device_ids(
    entities: Iterable[Mapping[str, Any]],
    restored_by_entity_id: Mapping[str, bool],
    *,
    domain: str = "yeelight_pro",
) -> frozenset[str]:
    """Return devices whose entities are all placeholders HA restored.

    The gateway no longer reports such a device, so the integration does not
    write its registry entry, and its model keeps the text an earlier setup
    wrote. A device with any entity the integration created is current, and so
    is a device whose entities have no state, such as disabled ones.
    """
    restored: set[str] = set()
    current: set[str] = set()
    for entity in entities:
        device_id = entity.get("device_id")
        entity_id = entity.get("entity_id")
        if entity.get("platform") != domain or not isinstance(device_id, str):
            continue
        if not isinstance(entity_id, str) or entity_id not in restored_by_entity_id:
            continue
        (restored if restored_by_entity_id[entity_id] else current).add(device_id)
    return frozenset(restored - current)


def verify_device_display_language(
    devices: Iterable[Mapping[str, Any]],
    display: DisplayText,
    report: VerificationReport,
    *,
    orphaned: frozenset[str] | None,
) -> None:
    """Fail models and default house names that are not in the system language."""
    if display.languages == (ENGLISH,):
        chinese_models = [
            device
            for device in devices
            if isinstance(model := device.get("model"), str) and CJK.search(model)
        ]
        stale = [device for device in chinese_models if device.get("id") in (orphaned or ())]
        current = len(chinese_models) - len(stale)
        if current:
            hint = (
                ""
                if orphaned is not None
                else " (pass --ha-token-file to leave out devices the gateway no longer reports)"
            )
            report.fail(
                "device registry models are in Chinese on an English system: "
                f"{current}{hint}"
            )
        if stale:
            report.warn(
                "devices the gateway no longer reports keep a Chinese model: "
                f"{len(stale)}; delete them from each device page"
            )
    other_house_names = display.other_texts(("common", "placeholder_default_home"))
    wrong_house_names = sum(
        1 for device in devices if device_display_name(device) in other_house_names
    )
    if wrong_house_names:
        report.fail(
            "device registry house helper names are not in the system language "
            f"({'/'.join(display.languages)}): {wrong_house_names}"
        )


def device_display_name(device: Mapping[str, Any]) -> str | None:
    """Return the effective HA device display name."""
    for key in ("name_by_user", "name"):
        value = device.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


__all__ = ["device_display_name", "orphaned_device_ids", "verify_device_display_language"]
