"""Modular markframe component renderers."""

from __future__ import annotations

from markframe.components.table import (
    TABLE_ALIGNS,
    TABLE_STYLES,
    TABLE_VARIANTS,
    TABLE_WIDTH,
    collect_table_urls,
    derive_table_alt,
    render_table_native,
    render_table_svg,
    validate_table_layout,
)

__all__ = [
    "TABLE_ALIGNS",
    "TABLE_STYLES",
    "TABLE_VARIANTS",
    "TABLE_WIDTH",
    "collect_table_urls",
    "derive_table_alt",
    "render_table_native",
    "render_table_svg",
    "validate_table_layout",
]
