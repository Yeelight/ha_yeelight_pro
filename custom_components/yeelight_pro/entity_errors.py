"""Entity-level error helpers for Yeelight Pro service calls."""

from __future__ import annotations

from typing import NoReturn

from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .core.exceptions import safe_error_summary


def translated_error(
    translation_key: str,
    placeholders: dict[str, str] | None = None,
) -> HomeAssistantError:
    """Build a Home Assistant error whose text lives in the translation files."""
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=translation_key,
        translation_placeholders=placeholders,
    )


def raise_service_error(action: str, err: BaseException) -> NoReturn:
    """Raise a sanitized Home Assistant service error."""
    raise translated_error(
        "service_failed",
        {"action": action, "summary": safe_error_summary(err)},
    ) from None
