"""Client retry-on-401 tests for OAuth refresh handlers."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import AsyncMock

from aiohttp import ClientSession
import pytest

from custom_components.yeelight_pro.core.client import YeelightProClient
from custom_components.yeelight_pro.core.exceptions import AuthenticationError


class _FakeResponse:
    """提供 OAuth refresh 所需的最小 aiohttp response 接口。"""

    def __init__(self, status: int, payload: Any) -> None:
        self.status = status
        self._payload = payload

    async def __aenter__(self) -> "_FakeResponse":
        return self

    async def __aexit__(self, _exc_type, _exc, _traceback) -> None:
        return None

    async def json(self) -> Any:
        return self._payload


class _SequenceSession:
    """Return queued responses for retry-on-401 client tests."""

    def __init__(self, payloads: list[dict[str, Any]]) -> None:
        self.payloads = payloads
        self.calls: list[dict[str, Any]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> _FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        return _FakeResponse(200, self.payloads.pop(0))


def _client(session: Any) -> YeelightProClient:
    """Build a Yeelight client backed by a fake session."""
    return YeelightProClient(
        domain="https://api.yeelight.com/apis/iot",
        access_token="access-old",
        client_id="client-old",
        session=cast(ClientSession, session),
    )


@pytest.mark.asyncio
async def test_client_retries_once_after_token_refresh() -> None:
    """运行时 401 只 refresh 后重试一次，并使用新 access token。"""
    session = _SequenceSession([
        {"code": "401", "msg": "invalid_token"},
        {"code": "0", "data": {"ok": True}},
    ])
    client = _client(session)
    refresh_handler = AsyncMock()

    async def _refresh() -> None:
        await refresh_handler()
        client.access_token = "access-new"
        client.client_id = "client-new"

    client.set_token_refresh_handler(_refresh)

    result = await client._request("GET", "/v1/open/node/house/1/r/info")

    assert result == {"code": "0", "data": {"ok": True}}
    refresh_handler.assert_awaited_once()
    assert len(session.calls) == 2
    assert session.calls[0]["headers"]["Authorization"] == "Bearer access-old"
    assert session.calls[1]["headers"]["Authorization"] == "Bearer access-new"
    assert session.calls[1]["headers"]["clientId"] == "client-new"


@pytest.mark.asyncio
async def test_client_does_not_retry_token_refresh_twice() -> None:
    """第二次 401 不应无限循环 refresh。"""
    session = _SequenceSession([
        {"code": "401", "msg": "invalid_token"},
        {"code": "401", "msg": "invalid_token"},
    ])
    client = _client(session)
    refresh_handler = AsyncMock()
    client.set_token_refresh_handler(refresh_handler)

    with pytest.raises(AuthenticationError):
        await client._request("GET", "/v1/open/node/house/1/r/info")

    refresh_handler.assert_awaited_once()
    assert len(session.calls) == 2


@pytest.mark.asyncio
async def test_client_concurrent_401_passes_failed_token_and_refreshes_once(
    hass: Any,
) -> None:
    """两个并发请求使用同一旧 token 撞 401 时，client+oauth_refresh 仅刷新一次并双双成功。"""
    import asyncio
    from unittest.mock import MagicMock
    from homeassistant.config_entries import ConfigEntry
    from custom_components.yeelight_pro import _async_refresh_runtime_token
    from custom_components.yeelight_pro.const import (
        CONF_ACCESS_TOKEN,
        CONF_ACCOUNT_USER_ID,
        CONF_ACCOUNT_USERNAME,
        CONF_CLOUD_REGION,
        CONF_CONNECTION_MODE,
        CONF_OPEN_API_CLIENT_ID,
        CONF_OPEN_API_CLIENT_SECRET,
        CONF_REFRESH_TOKEN,
        CONF_TOKEN_EXPIRES_IN,
        CONNECTION_MODE_CLOUD,
        DOMAIN,
    )
    from custom_components.yeelight_pro.entry_migration import normalize_entry_data

    hass.data.setdefault(DOMAIN, {})
    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = "entry-concurrent-401"
    entry.data = normalize_entry_data({
        CONF_CONNECTION_MODE: CONNECTION_MODE_CLOUD,
        CONF_ACCESS_TOKEN: "access-old",
        CONF_REFRESH_TOKEN: "refresh-old",
        CONF_TOKEN_EXPIRES_IN: 7200,
        CONF_CLOUD_REGION: "cn",
        CONF_OPEN_API_CLIENT_ID: "client-old",
        CONF_OPEN_API_CLIENT_SECRET: "secret-old",
        CONF_ACCOUNT_USER_ID: 122349,
        CONF_ACCOUNT_USERNAME: "user-1",
        "house_id": 1,
    })

    def _update_entry(target: ConfigEntry, *, data: dict[str, Any], **_kw: Any) -> None:
        target.data = data

    hass.config_entries.async_update_entry = MagicMock(side_effect=_update_entry)
    both_first_requests_sent = asyncio.Event()
    first_req_count = 0
    refresh_posts = 0

    class _ConcurrentSession:
        def __init__(self) -> None:
            self.request_headers: list[str] = []

        def request(self, method: str, url: str, **kwargs: Any) -> Any:
            auth = kwargs["headers"]["Authorization"]
            self.request_headers.append(auth)

            class _BarrierResp(_FakeResponse):
                async def __aenter__(self) -> "_BarrierResp":
                    nonlocal first_req_count
                    if auth == "Bearer access-old":
                        first_req_count += 1
                        if first_req_count == 2:
                            both_first_requests_sent.set()
                        await both_first_requests_sent.wait()
                    return self

            if auth == "Bearer access-old":
                return _BarrierResp(200, {"code": "401", "msg": "invalid_token"})
            return _FakeResponse(200, {"code": "0", "data": {"ok": True}})

        def post(self, url: str, **kwargs: Any) -> _FakeResponse:
            nonlocal refresh_posts
            refresh_posts += 1
            return _FakeResponse(
                200,
                {
                    "accessToken": "access-new",
                    "tokenType": "bearer",
                    "refreshToken": "refresh-new",
                    "expiresIn": 7200,
                    "scope": "read write",
                    "id": 122349,
                    "region": "CN",
                    "device": "ha-device",
                    "clientId": "client-new",
                    "clientSecret": "secret-new",
                    "username": "user-1",
                    "jti": "jti-new",
                },
            )

    session = _ConcurrentSession()
    client = _client(session)
    client.set_token_refresh_handler(
        lambda failed_token=None: _async_refresh_runtime_token(
            hass, entry, client, failed_token=failed_token
        )
    )

    res1, res2 = await asyncio.gather(
        client._request("GET", "/v1/open/node/house/1/r/info"),
        client._request("GET", "/v1/open/node/house/1/r/info"),
    )

    assert res1 == {"code": "0", "data": {"ok": True}}
    assert res2 == {"code": "0", "data": {"ok": True}}
    assert refresh_posts == 1
    assert client.access_token == "access-new"
