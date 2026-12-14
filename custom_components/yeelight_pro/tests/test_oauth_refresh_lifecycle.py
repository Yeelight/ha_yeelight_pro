"""Regression tests for OAuth refresh race safety, absolute expiry, and lock cleanup."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import MagicMock

from aiohttp import ClientSession
import pytest

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.const import (
    CONF_ACCESS_TOKEN,
    CONF_TOKEN_EXPIRES_IN,
    DOMAIN,
)
from custom_components.yeelight_pro.oauth_refresh import async_refresh_entry_token
from custom_components.yeelight_pro.tests.test_oauth_refresh import (
    _FakeOAuthSession,
    _FakeResponse,
    _client,
    _entry,
    _entry_data,
    _oauth_token_payload,
)

@pytest.mark.asyncio
async def test_concurrent_forced_refresh_with_same_failed_token_refreshes_once(
    hass: HomeAssistant,
) -> None:
    """并发 401 使用同一旧 token 触发强刷时，锁内应复用已刷新的新 token 避免双刷。"""
    import asyncio
    from custom_components.yeelight_pro.oauth_refresh import async_refresh_entry_token

    hass.data.setdefault(DOMAIN, {})
    entry = _entry(_entry_data())

    def _update_entry(target_entry: ConfigEntry, *, data: dict[str, Any], **_kwargs: Any) -> None:
        target_entry.data = data

    hass.config_entries.async_update_entry = MagicMock(side_effect=_update_entry)
    session = _FakeOAuthSession(payload=_oauth_token_payload())
    client = _client(session)
    entered = asyncio.Event()
    release = asyncio.Event()
    original_post = session.post

    class _SlowResponse(_FakeResponse):
        async def __aenter__(self) -> "_SlowResponse":
            entered.set()
            await release.wait()
            return self

    def _slow_post(url: str, **kwargs: Any) -> _FakeResponse:
        original_post(url, **kwargs)
        return _SlowResponse(session.status, session.payload)

    session.post = _slow_post  # type: ignore[method-assign]

    task1 = asyncio.create_task(
        async_refresh_entry_token(
            hass,
            entry,
            client,
            force=True,
            failed_token="access-old",
            session=cast(ClientSession, session),
        )
    )
    await entered.wait()
    task2 = asyncio.create_task(
        async_refresh_entry_token(
            hass,
            entry,
            client,
            force=True,
            failed_token="access-old",
            session=cast(ClientSession, session),
        )
    )
    await asyncio.sleep(0)
    release.set()
    result1, result2 = await asyncio.gather(task1, task2)

    assert len(session.calls) == 1
    assert result1.refreshed is True
    assert result2.refreshed is False
    assert result2.entry_data[CONF_ACCESS_TOKEN] == "access-new"
    assert client.access_token == "access-new"


@pytest.mark.asyncio
async def test_proactive_refresh_uses_absolute_expires_at_with_legacy_fallback(
    hass: HomeAssistant,
) -> None:
    """_token_needs_refresh 应优先按绝对时间戳判断，缺失时回退静态 expires_in。"""
    import time
    from custom_components.yeelight_pro.const import CONF_TOKEN_EXPIRES_AT

    hass.data.setdefault(DOMAIN, {})
    hass.config_entries.async_update_entry = MagicMock()
    now = int(time.time())

    # Fresh 7200s token with absolute expires_at far in the future -> no refresh
    fresh_entry = _entry(
        _entry_data(
            **{
                CONF_TOKEN_EXPIRES_IN: 7200,
                CONF_TOKEN_EXPIRES_AT: now + 7000,
            }
        )
    )
    fresh_session = _FakeOAuthSession()
    fresh_res = await async_refresh_entry_token(
        hass, fresh_entry, _client(fresh_session), session=cast(ClientSession, fresh_session)
    )
    assert fresh_res.refreshed is False
    assert len(fresh_session.calls) == 0

    # 7200s token that is now within 3600s of absolute expiry -> must proactively refresh
    expiring_entry = _entry(
        _entry_data(
            **{
                CONF_TOKEN_EXPIRES_IN: 7200,
                CONF_TOKEN_EXPIRES_AT: now + 1800,
            }
        )
    )
    expiring_session = _FakeOAuthSession()
    expiring_res = await async_refresh_entry_token(
        hass, expiring_entry, _client(expiring_session), session=cast(ClientSession, expiring_session)
    )
    assert expiring_res.refreshed is True
    assert len(expiring_session.calls) == 1
    assert isinstance(expiring_res.entry_data.get(CONF_TOKEN_EXPIRES_AT), int)
    assert expiring_res.entry_data[CONF_TOKEN_EXPIRES_AT] >= now + 7000

    # Legacy entry without expires_at falls back to expires_in <= 3600
    legacy_data = _entry_data(**{CONF_TOKEN_EXPIRES_IN: 1800})
    legacy_data.pop(CONF_TOKEN_EXPIRES_AT, None)
    legacy_entry = _entry(legacy_data)
    legacy_session = _FakeOAuthSession()
    legacy_res = await async_refresh_entry_token(
        hass, legacy_entry, _client(legacy_session), session=cast(ClientSession, legacy_session)
    )
    assert legacy_res.refreshed is True


@pytest.mark.asyncio
async def test_unload_and_remove_entry_cleans_up_oauth_refresh_lock(
    hass: HomeAssistant,
) -> None:
    """卸载/删除 config entry 时必须清理 oauth_refresh_locks 防止字典泄漏。"""
    from unittest.mock import patch
    from custom_components.yeelight_pro import async_remove_entry, async_unload_entry

    hass.data.setdefault(DOMAIN, {})
    hass.config_entries.async_update_entry = MagicMock()
    entry = _entry(_entry_data())
    entry.options = {}
    session = _FakeOAuthSession()
    await async_refresh_entry_token(
        hass, entry, _client(session), force=True, session=cast(ClientSession, session)
    )
    assert entry.entry_id in hass.data[DOMAIN]["oauth_refresh_locks"]

    with patch.object(hass.config_entries, "async_unload_platforms", return_value=True):
        assert await async_unload_entry(hass, entry) is True
    assert entry.entry_id not in hass.data[DOMAIN].get("oauth_refresh_locks", {})

    # Re-create lock and verify async_remove_entry also cleans it up
    await async_refresh_entry_token(
        hass, entry, _client(session), force=True, session=cast(ClientSession, session)
    )
    assert entry.entry_id in hass.data[DOMAIN]["oauth_refresh_locks"]
    assert await async_remove_entry(hass, entry) is True
    assert entry.entry_id not in hass.data[DOMAIN].get("oauth_refresh_locks", {})