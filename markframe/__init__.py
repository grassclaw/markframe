"""markframe -- Generative, component-driven README framing with GitHub-safe SVG and native GFM."""

from __future__ import annotations

from markframe.registry import COMPONENT_REGISTRY, ComponentSpec, get_component, list_components

__all__ = [
    "COMPONENT_REGISTRY",
    "ComponentSpec",
    "get_component",
    "list_components",
]
