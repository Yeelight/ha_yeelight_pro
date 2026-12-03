"""出厂默认中文：新建用户没有界面语言偏好时补 zh-Hans。

HA 的用户界面语言存在 frontend 集成的 per-user store
（``.storage/frontend.user_data_<user_id>`` → ``data.language``，值是
``{"language": "en", ...}`` 对象，前端只认对象）。缺失时前端跟随浏览器语言；产品的用户多半是英文系统手机或被识别成 en 的浏览器，首屏
会变成英文。用户在个人资料里选过语言后永不覆盖；系统用户没有前端，跳过。

启动迁移脚本里的 ``ensure_user_language`` 处理存量用户，这里补上运行期新建
的用户（onboarding 建号）——那一瞬 HA 不会重启，光靠迁移脚本要等到下次重启
才生效。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from homeassistant.auth import EVENT_USER_ADDED
from homeassistant.core import Event, HomeAssistant, callback

_LOGGER = logging.getLogger(__name__)

DEFAULT_UI_LANGUAGE = "zh-Hans"


async def async_seed_user_language(hass: HomeAssistant, user_id: str) -> bool:
    """给单个用户补默认界面语言；已有语言偏好或系统用户返回 False。"""
    user = await hass.auth.async_get_user(user_id)
    if user is None or user.system_generated or not user.is_active:
        return False
    # frontend.storage 不是稳定 API：调用时再导入，避免本集成先于 frontend 加载时失败
    from homeassistant.components.frontend.storage import (  # noqa: PLC0415
        async_user_store,
    )

    try:
        store = await async_user_store(hass, user_id)
    except Exception as exc:  # noqa: BLE001 - 建号不该被一个偏好写失败打断
        _LOGGER.warning("seed UI language for %s failed: %s", user_id, exc)
        return False
    current = store.data.get("language")
    if isinstance(current, dict):
        # 前端写回的是整个 locale 对象；只补 language 字段，格式偏好原样保留
        if current.get("language"):
            return False
        seeded = {**current, "language": DEFAULT_UI_LANGUAGE}
    elif isinstance(current, str) and current.strip():
        # 早期版本只写了字符串，前端解析时会忽略：包成对象让既有数据生效
        seeded = {"language": current.strip()}
    else:
        seeded = {"language": DEFAULT_UI_LANGUAGE}
    await store.async_set_item("language", seeded)
    _LOGGER.info("seeded %s UI language for user %s", DEFAULT_UI_LANGUAGE, user_id)
    return True


@callback
def async_register_default_language(hass: HomeAssistant) -> Callable[[], None]:
    """监听建号事件；返回退订函数。"""

    async def _on_user_added(event: Event) -> None:
        user_id: Any = event.data.get("user_id")
        if isinstance(user_id, str) and user_id:
            await async_seed_user_language(hass, user_id)

    return hass.bus.async_listen(EVENT_USER_ADDED, _on_user_added)
