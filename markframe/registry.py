"""Declarative component registry for markframe.

Every registered component declares its supported visual variants and ALWAYS
includes 'native' (pure GitHub-Flavored Markdown with zero generated SVGs).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ComponentSpec:
    name: str
    default_variant: str
    variants: tuple[str, ...]
    summary: str
    supports_blocks: bool = True

    def __post_init__(self) -> None:
        if "native" not in self.variants:
            raise ValueError(f"component {self.name!r} must support the 'native' variant")
        if self.default_variant not in self.variants:
            raise ValueError(
                f"component {self.name!r} default_variant {self.default_variant!r} not in variants {self.variants!r}"
            )


COMPONENT_REGISTRY: dict[str, ComponentSpec] = {}


def register_component(spec: ComponentSpec) -> ComponentSpec:
    COMPONENT_REGISTRY[spec.name] = spec
    return spec


def get_component(name: str) -> ComponentSpec:
    if name not in COMPONENT_REGISTRY:
        valid = ", ".join(sorted(COMPONENT_REGISTRY))
        raise ValueError(f"unknown component {name!r}; expected one of: {valid}")
    return COMPONENT_REGISTRY[name]


def list_components() -> list[ComponentSpec]:
    return [COMPONENT_REGISTRY[k] for k in sorted(COMPONENT_REGISTRY)]


def resolve_variant(component_name: str, data: dict[str, Any] | None, explicit: str | None = None) -> str:
    """Resolve and validate a component's variant name."""
    comp = get_component(component_name)
    raw = explicit if explicit is not None else (data.get("variant") if isinstance(data, dict) else None)
    variant = comp.default_variant if raw is None else str(raw).strip().lower()
    if variant not in comp.variants:
        valid = ", ".join(comp.variants)
        raise ValueError(f"{component_name}.variant {variant!r} invalid; expected one of: {valid}")
    return variant


# Register built-in components (every component includes 'native').
register_component(
    ComponentSpec(
        name="hero",
        default_variant="framed",
        variants=("framed", "native"),
        summary="Top repository banner with optional emblem lockup, chips, and 3-node schematic.",
        supports_blocks=False,
    )
)
register_component(
    ComponentSpec(
        name="nav",
        default_variant="pills",
        variants=("pills", "native"),
        summary="Compact section and external link bar.",
        supports_blocks=False,
    )
)
register_component(
    ComponentSpec(
        name="stats",
        default_variant="boxed",
        variants=("monograph", "ticker", "tiles", "boxed", "native"),
        summary="2 to 5 column KPI strip: editorial monograph, compact ticker, recessed tiles, framed card, or native GFM.",
    )
)
register_component(
    ComponentSpec(
        name="section",
        default_variant="boxed",
        variants=("monograph", "ledger", "strip", "split", "kicker", "inline", "boxed", "native"),
        summary="Editorial chapter divider: monograph, ledger, strip, split, kicker, inline-badge heading, boxed, or native GFM.",
    )
)
register_component(
    ComponentSpec(
        name="diagram",
        default_variant="boxed",
        variants=("schematic", "layers", "boxed", "auto", "native"),
        summary="Architecture diagrams: editorial schematic, layer stack, framed band, auto router, or interactive Mermaid.",
    )
)
register_component(
    ComponentSpec(
        name="callout",
        default_variant="boxed",
        variants=("rule", "monograph", "notice", "boxed", "native"),
        summary="Semantic editorial notice: quiet rule, monograph rail, recessed notice, framed card, or native GFM alert.",
    )
)
register_component(
    ComponentSpec(
        name="table",
        default_variant="booktabs",
        variants=("booktabs", "spec", "matrix", "native"),
        summary="Markdown-outwards data table: booktabs PDF, spec sheet, benchmark matrix, or native GFM.",
    )
)
register_component(
    ComponentSpec(
        name="code",
        default_variant="listing",
        variants=("listing", "terminal", "diff", "split", "native"),
        summary="Markdown-outwards code block: editorial listing, quiet terminal, semantic diff, split compare, or native GFM.",
    )
)
register_component(
    ComponentSpec(
        name="prose",
        default_variant="marginalia",
        variants=("marginalia", "editorial", "native"),
        summary="Editorial prose block: Tufte marginalia two-column spread, single-column editorial block, or native GFM.",
    )
)
register_component(
    ComponentSpec(
        name="list",
        default_variant="grid",
        variants=("grid", "ruled", "native"),
        summary="Editorial numbered list: Swiss 2-column spec grid, single-column ruled rows, or native GFM.",
    )
)
register_component(
    ComponentSpec(
        name="feature",
        default_variant="boxed",
        variants=("boxed", "native"),
        summary="Multi-pillar feature highlight panel.",
    )
)
register_component(
    ComponentSpec(
        name="cards",
        default_variant="boxed",
        variants=("boxed", "native"),
        summary="Two-column showcase cards.",
    )
)
