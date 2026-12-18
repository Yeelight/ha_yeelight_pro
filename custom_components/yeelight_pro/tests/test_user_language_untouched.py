"""The integration never changes a Home Assistant user's profile language.

The profile language lives in the frontend's per-user store
(``.storage/frontend.user_data_<user_id>``). When it is unset, the frontend
follows the browser. An earlier release wrote zh-Hans there for every new
user; these checks keep any such write from coming back.
"""

from __future__ import annotations

import ast
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant

from .cjk_literal_scan import runtime_sources
from .lan_fixture_house import async_setup_fixture_house

# HA modules and calls that read or write user profiles and their settings.
USER_SETTINGS_MODULES = ("homeassistant.components.frontend", "homeassistant.auth")
USER_SETTINGS_NAMES = frozenset({
    "EVENT_USER_ADDED",
    "async_set_item",
    "async_update_user",
    "async_user_store",
})
USER_SETTINGS_STRINGS = ("frontend.user_data", "user_added")


def user_settings_uses(source: str) -> list[str]:
    """Return each place a module touches user profiles or their settings."""
    uses: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module]
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
            names = []
        else:
            modules, names = [], []
            if isinstance(node, ast.Attribute):
                names = [node.attr]
            elif isinstance(node, ast.Name):
                names = [node.id]
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                if any(marker in node.value for marker in USER_SETTINGS_STRINGS):
                    uses.append((node.lineno, repr(node.value)))
        uses.extend(
            (node.lineno, f"import {module}")
            for module in modules
            if module.startswith(USER_SETTINGS_MODULES)
        )
        uses.extend((node.lineno, name) for name in names if name in USER_SETTINGS_NAMES)
    return [f"line {line}: {text}" for line, text in sorted(uses, key=lambda use: use[0])]


def test_runtime_code_never_touches_user_settings() -> None:
    """No runtime module imports or calls the user-settings APIs."""
    found = {
        module: uses
        for module, source in runtime_sources().items()
        if (uses := user_settings_uses(source))
    }

    assert found == {}


def test_scan_catches_the_removed_language_seeding() -> None:
    """The scan flags the shape of the seeding an earlier release shipped."""
    seeding = """
from homeassistant.auth import EVENT_USER_ADDED

async def seed(hass, user_id):
    from homeassistant.components.frontend.storage import async_user_store
    store = await async_user_store(hass, user_id)
    await store.async_set_item("language", {"language": "zh-Hans"})
"""

    assert user_settings_uses(seeding) == [
        "line 2: import homeassistant.auth",
        "line 2: EVENT_USER_ADDED",
        "line 5: import homeassistant.components.frontend.storage",
        "line 5: async_user_store",
        "line 6: async_user_store",
        "line 7: async_set_item",
    ]


async def test_new_user_after_setup_keeps_an_unset_language(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """A user created after setup gets no language, so the browser decides."""
    hass.config.language = "en"
    listeners_before = hass.bus.async_listeners().get("user_added", 0)
    entry = await async_setup_fixture_house(hass)
    user_store = AsyncMock()

    with patch(
        "homeassistant.components.frontend.storage.async_user_store",
        user_store,
    ):
        user = await hass.auth.async_create_user("New user")
        await hass.async_block_till_done()

    assert hass.bus.async_listeners().get("user_added", 0) == listeners_before
    user_store.assert_not_awaited()
    assert user.is_active
    await hass.config_entries.async_unload(entry.entry_id)
