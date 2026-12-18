"""Runtime inference must not duplicate event components the catalog declares."""

from __future__ import annotations

import pytest

from custom_components.yeelight_pro.canonical.models import (
    ComponentModel,
    EventModel,
    HAProductModel,
    ProductModel,
)
from custom_components.yeelight_pro.converter.product import (
    RuntimeInferredProductModelBuilder,
)

_PANEL_EVENTS = ("click", "hold", "release_after_hold")


def _panel_catalog(*, category: str, events: tuple[str, ...]) -> HAProductModel:
    """只含一个按键组件的情景面板目录模型."""
    return HAProductModel(
        schema_version="catalog-test",
        product=ProductModel(
            model_id="YL-990001",
            category="scene_panel",
            categories=["scene_panel"],
        ),
        components=[
            ComponentModel(
                component_id="scene_panel_1",
                index=1,
                category=category,
                events=[EventModel(name=event, semantic=event) for event in events],
            )
        ],
    )


def _live_panel_component_ids(
    monkeypatch: pytest.MonkeyPatch,
    catalog_model: HAProductModel,
) -> list[str]:
    """返回目录面板带实时属性构建后的组件 id."""
    monkeypatch.setattr(
        "custom_components.yeelight_pro.converter.runtime_inference.product_model_from_catalog",
        lambda _pid: catalog_model,
    )
    product = RuntimeInferredProductModelBuilder().build({
        "pid": 990001,
        "type": "scene_panel",
        "category": "scene_panel",
        "iot_category": "scene_panel",
        "params": {"bl": 80},
    })
    assert product is not None
    return [component.component_id for component in product.components]


def test_runtime_builder_drops_event_fallback_the_catalog_buttons_already_cover(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """目录按键组件已声明全部事件时，实时属性不应再合并出未编号的 scene_panel 组件."""
    catalog_model = _panel_catalog(category="scene_panel", events=_PANEL_EVENTS)

    assert _live_panel_component_ids(monkeypatch, catalog_model) == ["scene_panel_1"]


def test_runtime_builder_keeps_event_fallback_when_catalog_covers_only_some_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """目录只声明部分事件（仅 click）时，运行时事件兜底组件仍需保留."""
    catalog_model = _panel_catalog(category="scene_panel", events=("click",))

    assert _live_panel_component_ids(monkeypatch, catalog_model) == [
        "scene_panel_1",
        "scene_panel",
    ]


def test_runtime_builder_keeps_event_fallback_when_catalog_events_are_another_category(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """目录事件属于其他品类的组件时，运行时事件兜底组件仍需保留."""
    catalog_model = _panel_catalog(category="knob_switch", events=_PANEL_EVENTS)

    assert _live_panel_component_ids(monkeypatch, catalog_model) == [
        "scene_panel_1",
        "scene_panel",
    ]


def test_runtime_builder_keeps_reported_buttons_the_catalog_does_not_declare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """设备上报的按键比目录多时，带编号的按键事件组件不属于兜底组件，仍需保留."""
    monkeypatch.setattr(
        "custom_components.yeelight_pro.converter.runtime_inference.product_model_from_catalog",
        lambda _pid: _panel_catalog(category="scene_panel", events=_PANEL_EVENTS),
    )

    product = RuntimeInferredProductModelBuilder().build({
        "pid": 990001,
        "type": "scene_panel",
        "category": "scene_panel",
        "iot_category": "scene_panel",
        "subDeviceList": [
            {
                "index": index,
                "category": "scene_panel",
                "events": [{"name": event} for event in _PANEL_EVENTS],
            }
            for index in (1, 2)
        ],
    })

    assert product is not None
    assert [component.component_id for component in product.components] == [
        "scene_panel_1",
        "scene_panel_2",
    ]
