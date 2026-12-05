"""Modular markframe component renderers."""

from __future__ import annotations

from markframe.components.code import (
    CODE_VARIANTS,
    CODE_WIDTH,
    DIFF_OPS,
    TERMINAL_KINDS,
    collect_code_urls,
    derive_code_alt,
    render_code_native,
    render_code_svg,
    validate_code_layout,
)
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
    "CODE_VARIANTS",
    "CODE_WIDTH",
    "DIFF_OPS",
    "TERMINAL_KINDS",
    "TABLE_ALIGNS",
    "TABLE_STYLES",
    "TABLE_VARIANTS",
    "TABLE_WIDTH",
    "collect_code_urls",
    "collect_table_urls",
    "derive_code_alt",
    "derive_table_alt",
    "render_code_native",
    "render_code_svg",
    "render_table_native",
    "render_table_svg",
    "validate_code_layout",
    "validate_table_layout",
]
