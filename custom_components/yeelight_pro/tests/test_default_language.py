"""出厂默认界面语言：运行期给新建用户补 zh-Hans（default_language）。

覆盖：
- 没有语言偏好的新用户被写成 zh-Hans
- 用户自己选过语言的不覆盖
- 系统用户 / 已停用用户 / 不存在的用户跳过
- 偏好写入失败只记日志，不打断建号
- 事件订阅：user_id 缺失时不动作
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.yeelight_pro.default_language import (
    DEFAULT_UI_LANGUAGE,
    async_register_default_language,
    async_seed_user_language,
)


class _FakeStore:
    def __init__(self, data: dict[str, object] | None = None) -> None:
        self.data = dict(data or {})
        self.set_calls: list[tuple[str, object]] = []

    async def async_set_item(self, key: str, value: object) -> None:
        self.set_calls.append((key, value))
        self.data[key] = value


def _user(*, system_generated: bool = False, is_active: bool = True) -> MagicMock:
    user = MagicMock()
    user.system_generated = system_generated
    user.is_active = is_active
    return user


def _hass(user: MagicMock | None) -> MagicMock:
    hass = MagicMock()
    hass.auth.async_get_user = AsyncMock(return_value=user)
    return hass


async def test_seeds_language_for_fresh_user() -> None:
    store = _FakeStore()
    hass = _hass(_user())
    with patch(
        "homeassistant.components.frontend.storage.async_user_store",
        AsyncMock(return_value=store),
    ):
        assert await async_seed_user_language(hass, "u1") is True
    # 前端只认 {"language": "..."} 对象（个人资料里选语言时整个 locale 原样写回）
    assert store.data == {"language": {"language": DEFAULT_UI_LANGUAGE}}


async def test_keeps_explicit_user_choice() -> None:
    store = _FakeStore({"language": {"language": "en", "number_format": "system"}, "show_advanced": True})
    hass = _hass(_user())
    with patch(
        "homeassistant.components.frontend.storage.async_user_store",
        AsyncMock(return_value=store),
    ):
        assert await async_seed_user_language(hass, "u1") is False
    assert store.set_calls == []
    assert store.data["show_advanced"] is True
    assert store.data["language"] == {"language": "en", "number_format": "system"}


async def test_legacy_string_is_wrapped_and_format_prefs_kept() -> None:
    # 早期版本只写了字符串，前端解析时会忽略：包成对象；对象里只缺 language 时只补这一个字段
    legacy = _FakeStore({"language": "zh-Hans"})
    with patch("homeassistant.components.frontend.storage.async_user_store", AsyncMock(return_value=legacy)):
        assert await async_seed_user_language(_hass(_user()), "u1") is True
    assert legacy.data["language"] == {"language": "zh-Hans"}

    partial = _FakeStore({"language": {"number_format": "comma_decimal"}, "show_advanced": True})
    with patch("homeassistant.components.frontend.storage.async_user_store", AsyncMock(return_value=partial)):
        assert await async_seed_user_language(_hass(_user()), "u1") is True
    assert partial.data["language"] == {"number_format": "comma_decimal", "language": DEFAULT_UI_LANGUAGE}
    assert partial.data["show_advanced"] is True


async def test_skips_system_inactive_and_unknown_users() -> None:
    for user in (None, _user(system_generated=True), _user(is_active=False)):
        hass = _hass(user)
        assert await async_seed_user_language(hass, "u1") is False
        hass.auth.async_get_user.assert_awaited_once_with("u1")


async def test_store_failure_is_logged_not_raised(caplog) -> None:
    hass = _hass(_user())
    with (
        patch(
            "homeassistant.components.frontend.storage.async_user_store",
            AsyncMock(side_effect=RuntimeError("boom")),
        ),
        caplog.at_level("WARNING"),
    ):
        assert await async_seed_user_language(hass, "u1") is False
    assert "seed UI language for u1 failed" in caplog.text


async def test_event_listener_seeds_only_with_user_id() -> None:
    store = _FakeStore()
    hass = _hass(_user())
    listeners = []
    hass.bus.async_listen.side_effect = lambda _event, listener: listeners.append(listener) or (lambda: None)
    unsubscribe = async_register_default_language(hass)
    assert callable(unsubscribe)
    assert len(listeners) == 1

    with patch(
        "homeassistant.components.frontend.storage.async_user_store",
        AsyncMock(return_value=store),
    ):
        await listeners[0](MagicMock(data={}))
        hass.auth.async_get_user.assert_not_awaited()
        await listeners[0](MagicMock(data={"user_id": "u9"}))
    hass.auth.async_get_user.assert_awaited_once_with("u9")
    assert store.data == {"language": {"language": DEFAULT_UI_LANGUAGE}}
