"""Config flow result type that works on every supported Home Assistant version."""
from __future__ import annotations

try:
    from homeassistant.config_entries import ConfigFlowResult  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover - 兼容旧版 HA（2024.4 之前没有 ConfigFlowResult）
    from homeassistant.data_entry_flow import (  # type: ignore[assignment]
        FlowResult as ConfigFlowResult,
    )

__all__ = ["ConfigFlowResult"]
