"""markframe -- Generative, component-driven README framing with GitHub-safe SVG and native GFM."""

from __future__ import annotations

from markframe.registry import COMPONENT_REGISTRY, ComponentSpec, get_component, list_components
from markframe.surface import DEFAULT_SURFACE, SURFACES, resolve_surface, validate_surface, wrap_svg_surface

__all__ = [
    "COMPONENT_REGISTRY",
    "ComponentSpec",
    "DEFAULT_SURFACE",
    "SURFACES",
    "get_component",
    "list_components",
    "resolve_surface",
    "validate_surface",
    "wrap_svg_surface",
]
