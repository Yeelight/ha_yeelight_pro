"""Keep runtime event fallbacks from duplicating catalog event components."""

from __future__ import annotations

from dataclasses import replace

from ..canonical.models import ComponentModel, HAProductModel


def catalog_event_names(catalog_model: HAProductModel, category: str | None) -> set[str | None]:
    """Return the events declared by the catalog components of one category."""
    return {
        event.semantic or event.name
        for component in catalog_model.components
        if component.category == category
        for event in component.events
    }


def without_catalog_covered_event_fallbacks(
    runtime_model: HAProductModel,
    catalog_model: HAProductModel,
) -> HAProductModel:
    """Drop unindexed event-only runtime components the catalog already covers.

    Runtime inference names its fallback event component after the category
    (``scene_panel``), while the catalog declares one component per button
    (``scene_panel_1`` ...).  The ids never collide, so merging by component id
    would add the fallback as one more event component next to the catalog ones.
    Indexed components are buttons the device reported and are always kept.
    """
    catalog_ids = {component.component_id for component in catalog_model.components}
    components = [
        component
        for component in runtime_model.components
        if component.component_id in catalog_ids
        or not _is_catalog_covered_event_fallback(component, catalog_model)
    ]
    if len(components) == len(runtime_model.components):
        return runtime_model
    return replace(runtime_model, components=components)


def _is_catalog_covered_event_fallback(
    component: ComponentModel,
    catalog_model: HAProductModel,
) -> bool:
    """Return true when an unindexed component only repeats same-category catalog events."""
    if component.index is not None:
        return False
    if not component.events or component.properties or component.actions:
        return False
    events = {event.semantic or event.name for event in component.events}
    return events <= catalog_event_names(catalog_model, component.category)
