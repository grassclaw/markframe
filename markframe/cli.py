#!/usr/bin/env python3
"""markframe -- Render webpage-grade, GitHub-safe SVG modules and README layouts.

Zero third-party dependencies (Python 3.9+ standard library only).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import sys
import threading
import unicodedata
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from xml.sax.saxutils import escape

from markframe import __version__
from markframe.components.callout import (  # noqa: E402
    CALLOUT_PRESETS,
    CALLOUT_VARIANTS,
    CALLOUT_WIDTH,
    collect_callout_urls,
    derive_callout_alt,
    render_callout_native,
    render_callout_svg,
    validate_callout_layout,
)
from markframe.components.code import (  # noqa: E402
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
from markframe.components.diagram import (  # noqa: E402
    DIAGRAM_KINDS,
    DIAGRAM_PREFERENCES,
    DIAGRAM_VARIANTS,
    DIAGRAM_WIDTH,
    collect_diagram_urls,
    derive_diagram_alt,
    render_diagram_layers_svg,
    render_diagram_native,
    render_diagram_schematic_svg,
    resolve_diagram_variant,
    validate_diagram_layout,
    validate_diagram_preference,
)
from markframe.components.section import (  # noqa: E402
    SECTION_LEVELS,
    SECTION_VARIANTS,
    SECTION_WIDTH,
    collect_section_urls,
    derive_section_alt,
    render_section_native,
    render_section_svg,
    resolve_section_anchor,
    resolve_section_level,
    validate_section_layout,
)
from markframe.components.stats import (  # noqa: E402
    STATS_VARIANTS,
    STATS_WIDTH,
    collect_stats_urls,
    derive_stats_alt,
    render_stats_native,
    render_stats_svg,
    validate_stats_layout,
)
from markframe.components.table import (  # noqa: E402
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
from markframe.native import (  # noqa: E402
    render_cards_native,
    render_feature_native,
    render_hero_native,
    render_nav_native,
)
from markframe.registry import (  # noqa: E402
    COMPONENT_REGISTRY,
    get_component,
    list_components,
    resolve_variant,
)
from markframe.surface import (  # noqa: E402
    DEFAULT_SURFACE,
    SURFACES,
    resolve_surface,
    validate_surface,
)

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
SERIF = "Georgia, 'Times New Roman', serif"
MONO = "'SFMono-Regular', ui-monospace, Menlo, Consolas, monospace"

README_START_MARKER = "<!-- markframe:start -->"
README_END_MARKER = "<!-- markframe:end -->"
TOP_MARKER_RE = re.compile(r"<!--\s*markframe:(start|end)\s*-->")
BLOCK_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
BLOCK_ANY_MARKER_RE = re.compile(r"<!--\s*markframe:block:([^\s>]+)\s*-->")

BLOCK_TYPES = frozenset(name for name, comp in COMPONENT_REGISTRY.items() if comp.supports_blocks)

# Cross-platform proportional glyph advance widths (in em units, calibrated
# against Helvetica/Arial for sans and Georgia for serif, with a 4% safety
# factor so layouts verified on macOS do not clip on Windows or Linux).
CROSS_PLATFORM_MARGIN = 1.04
MONO_ADVANCE_EM = 0.62

SANS_WIDTHS: dict[str, float] = {
    " ": 0.278, "!": 0.278, '"': 0.355, "#": 0.556, "$": 0.556, "%": 0.889,
    "&": 0.667, "'": 0.191, "(": 0.333, ")": 0.333, "*": 0.389, "+": 0.584,
    ",": 0.278, "-": 0.333, ".": 0.278, "/": 0.278,
    "0": 0.556, "1": 0.556, "2": 0.556, "3": 0.556, "4": 0.556,
    "5": 0.556, "6": 0.556, "7": 0.556, "8": 0.556, "9": 0.556,
    ":": 0.278, ";": 0.278, "<": 0.584, "=": 0.584, ">": 0.584, "?": 0.556,
    "@": 1.015,
    "A": 0.667, "B": 0.667, "C": 0.722, "D": 0.722, "E": 0.667, "F": 0.611,
    "G": 0.778, "H": 0.722, "I": 0.278, "J": 0.500, "K": 0.667, "L": 0.556,
    "M": 0.833, "N": 0.722, "O": 0.778, "P": 0.667, "Q": 0.778, "R": 0.722,
    "S": 0.667, "T": 0.611, "U": 0.722, "V": 0.667, "W": 0.944, "X": 0.667,
    "Y": 0.667, "Z": 0.611,
    "[": 0.278, "\\": 0.278, "]": 0.278, "^": 0.469, "_": 0.556, "`": 0.333,
    "a": 0.556, "b": 0.556, "c": 0.500, "d": 0.556, "e": 0.556, "f": 0.278,
    "g": 0.556, "h": 0.556, "i": 0.222, "j": 0.222, "k": 0.500, "l": 0.222,
    "m": 0.833, "n": 0.556, "o": 0.556, "p": 0.556, "q": 0.556, "r": 0.333,
    "s": 0.500, "t": 0.278, "u": 0.556, "v": 0.500, "w": 0.722, "x": 0.500,
    "y": 0.500, "z": 0.500,
    "{": 0.334, "|": 0.260, "}": 0.334, "~": 0.584,
    "·": 0.278, "—": 1.000, "–": 0.556, "↗": 0.750, "§": 0.556,
    "●": 0.600, "▲": 0.750, "■": 0.600,
}

SERIF_WIDTHS: dict[str, float] = {
    **SANS_WIDTHS,
    " ": 0.250, "a": 0.500, "b": 0.556, "c": 0.444, "d": 0.556, "e": 0.480,
    "f": 0.333, "g": 0.500, "h": 0.580, "i": 0.289, "j": 0.289, "k": 0.540,
    "l": 0.289, "m": 0.850, "n": 0.580, "o": 0.530, "p": 0.560, "q": 0.550,
    "r": 0.410, "s": 0.430, "t": 0.340, "u": 0.570, "v": 0.500, "w": 0.740,
    "x": 0.510, "y": 0.510, "z": 0.450,
    "A": 0.680, "B": 0.650, "C": 0.660, "D": 0.740, "E": 0.650, "F": 0.600,
    "G": 0.730, "H": 0.790, "I": 0.380, "J": 0.520, "K": 0.700, "L": 0.600,
    "M": 0.920, "N": 0.760, "O": 0.750, "P": 0.610, "Q": 0.750, "R": 0.700,
    "S": 0.560, "T": 0.620, "U": 0.750, "V": 0.680, "W": 0.980, "X": 0.680,
    "Y": 0.630, "Z": 0.620,
}

MANAGED_SVG_RE = re.compile(
    r"^(?:hero|feature|stats|diagram|callout|table|code|"
    r"(?:nav|card|feature|stats|section|diagram|callout|table|code)-[a-z0-9-]+)(?:-light)?\.svg$"
)

SAFE_VIEWBOX_RE = re.compile(r"^\s*-?\d+(?:\.\d+)?(?:\s+-?\d+(?:\.\d+)?){3}\s*$")
SAFE_PATH_D_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9.,+\-\sEe]+$")
SAFE_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]*$")
URL_REF_RE = re.compile(r"^url\(#([A-Za-z_][A-Za-z0-9_.:-]*)\)$")

SKIP_GEOMETRY_CONTAINERS = frozenset({"defs", "clipPath", "mask", "pattern", "symbol", "metadata", "title", "desc"})
SAFE_ARTWORK_TAGS = frozenset(
    {
        "defs",
        "style",
        "linearGradient",
        "radialGradient",
        "stop",
        "clipPath",
        "mask",
        "filter",
        "feGaussianBlur",
        "g",
        "path",
        "circle",
        "ellipse",
        "rect",
        "polygon",
        "polyline",
        "line",
        "animate",
        "animateTransform",
    }
)
SAFE_ARTWORK_ATTRS = frozenset(
    {
        "id",
        "class",
        "d",
        "fill",
        "fill-rule",
        "fill-opacity",
        "stroke",
        "stroke-width",
        "stroke-linecap",
        "stroke-linejoin",
        "stroke-opacity",
        "opacity",
        "clip-path",
        "mask",
        "filter",
        "transform",
        "cx",
        "cy",
        "r",
        "rx",
        "ry",
        "x",
        "y",
        "x1",
        "y1",
        "x2",
        "y2",
        "width",
        "height",
        "points",
        "offset",
        "stop-color",
        "stop-opacity",
        "gradientUnits",
        "gradientTransform",
        "spreadMethod",
        "fx",
        "fy",
        "stdDeviation",
        "attributeName",
        "values",
        "keyTimes",
        "keySplines",
        "calcMode",
        "dur",
        "repeatCount",
        "begin",
        "type",
        "from",
        "to",
    }
)
SAFE_ANIMATE_ATTRS = frozenset(
    {"d", "opacity", "transform", "cx", "cy", "r", "rx", "ry", "x", "y", "stroke-dashoffset"}
)
FORBIDDEN_STYLE_PATTERNS = (
    re.compile(r"@import\b", re.IGNORECASE),
    re.compile(r"javascript\s*:", re.IGNORECASE),
    re.compile(r"expression\s*\(", re.IGNORECASE),
    re.compile(r"behavior\s*:", re.IGNORECASE),
    re.compile(r"url\s*\(\s*['\"]?\s*(?:https?:|//|data:)", re.IGNORECASE),
)
SAFE_CLASS_RE = re.compile(r"^[A-Za-z0-9_\-\s]+$")
SAFE_TRANSFORM_RE = re.compile(
    r"^(?:\s*(?:translate|scale|rotate|skewX|skewY|matrix)\(\s*[-+0-9.,\sEe]+\)\s*)+$"
)
SAFE_ATTR_VAL_RE = re.compile(r"^[A-Za-z0-9#.,+\-%\s()_:;]+$")

PALETTES: dict[str, dict[str, str]] = {
    "spectral-navy": {
        "bg": "#070d1d",
        "card": "#0d162d",
        "subcard": "#111d3a",
        "chip": "#132142",
        "border": "#243356",
        "border_light": "#304470",
        "fg": "#f1f5fb",
        "muted": "#98a7c4",
        "dim": "#6d7fa3",
        "cyan": "#5bc8ff",
        "blue": "#6f8eff",
        "violet": "#a285f2",
        "teal": "#38d9c0",
        "amber": "#f5b855",
        "coral": "#ff6b7a",
    },
    "github-slate": {
        "bg": "#0d1117",
        "card": "#161b22",
        "subcard": "#1c222b",
        "chip": "#21262d",
        "border": "#30363d",
        "border_light": "#484f58",
        "fg": "#f0f6fc",
        "muted": "#8b949e",
        "dim": "#6e7681",
        "cyan": "#58a6ff",
        "blue": "#79c0ff",
        "violet": "#bc8cff",
        "teal": "#3fb950",
        "amber": "#d29922",
        "coral": "#f78166",
    },
    "obsidian-emerald": {
        "bg": "#07110e",
        "card": "#0d1c17",
        "subcard": "#122620",
        "chip": "#162e27",
        "border": "#214238",
        "border_light": "#2f5c4e",
        "fg": "#eef7f3",
        "muted": "#94b5a9",
        "dim": "#68897d",
        "cyan": "#34d399",
        "blue": "#2dd4bf",
        "violet": "#60a5fa",
        "teal": "#10b981",
        "amber": "#fbbf24",
        "coral": "#fb7185",
    },
    "warm-paper": {
        "bg": "#faf8f5",
        "card": "#ffffff",
        "subcard": "#f4f1ea",
        "chip": "#efeae0",
        "border": "#ddd6c8",
        "border_light": "#c8bfb0",
        "fg": "#18181b",
        "muted": "#52525b",
        "dim": "#71717a",
        "cyan": "#0284c7",
        "blue": "#2563eb",
        "violet": "#7c3aed",
        "teal": "#0d9488",
        "amber": "#b45309",
        "coral": "#dc2626",
    },
}

FORBIDDEN_SVG_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("script element", re.compile(r"<\s*script\b", re.IGNORECASE)),
    ("foreignObject element", re.compile(r"<\s*foreignObject\b", re.IGNORECASE)),
    ("javascript: URI", re.compile(r"javascript\s*:", re.IGNORECASE)),
    ("external @import", re.compile(r"@import\b", re.IGNORECASE)),
]


_URL_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")


def is_safe_url(url: str) -> bool:
    """Allow http(s), mailto, fragment anchors, and scheme-less relative paths."""
    if not isinstance(url, str) or _URL_CONTROL_CHAR_RE.search(url):
        return False
    raw = url.strip()
    if not raw:
        return False
    if any(ord(ch) < 32 for ch in raw):
        return False
    if raw.startswith("//"):
        return False
    if raw.startswith("#"):
        return True
    parsed = urlparse(raw)
    if parsed.scheme:
        return parsed.scheme.lower() in ("http", "https", "mailto")
    return True


def resolve_palette(
    spec: dict[str, Any],
    palette_key: str = "palette",
    overrides_key: str = "palette_overrides",
    default_palette: str = "spectral-navy",
) -> dict[str, str]:
    raw_name = spec.get(palette_key)
    name = default_palette if raw_name is None else raw_name
    if name not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        raise ValueError(f"unknown palette {name!r}; expected one of: {valid}")
    palette = dict(PALETTES[name])
    overrides = spec.get(overrides_key) or {}
    valid_tokens = set(palette.keys())
    for key, val in overrides.items():
        if key not in valid_tokens:
            raise ValueError(f"unknown palette override token {key!r}")
        if not isinstance(val, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", val):
            raise ValueError(f"palette override {key!r} must be a 6-digit hex color, got {val!r}")
        palette[key] = val
    return palette


def _deep_merge_spec(
    parent: dict[str, Any],
    child: dict[str, Any],
    _path: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Merge a child spec on top of a parent theme/spec dict."""
    merged = dict(parent)
    for key, val in child.items():
        if key == "extends":
            continue
        # Setting an inherited named block to null removes it from the child spec.
        if _path == ("blocks",) and val is None:
            merged.pop(key, None)
            continue
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            sub_path = (*_path, key)
            # Replacing a named block with a different module type must not inherit stale fields.
            if (
                len(sub_path) == 2
                and sub_path[0] == "blocks"
                and "type" in val
                and merged[key].get("type") != val.get("type")
            ):
                merged[key] = dict(val)
                continue
            sub_merged = _deep_merge_spec(merged[key], val, _path=sub_path)
            # Switching mark source mode in a child must clear incompatible parent source keys.
            if sub_path == ("hero", "mark"):
                child_has_inline = ("path" in val) or ("paths" in val)
                child_has_file = "svg_file" in val
                if child_has_inline and not child_has_file:
                    sub_merged.pop("svg_file", None)
                    sub_merged.pop("preserve_colors", None)
                elif child_has_file and not child_has_inline:
                    sub_merged.pop("path", None)
                    sub_merged.pop("paths", None)
            merged[key] = sub_merged
        else:
            merged[key] = val
    return merged


def _resolve_relative_mark_paths(spec: dict[str, Any], source_dir: Path) -> dict[str, Any]:
    """Pin relative hero.mark.svg_file paths to their declaring file's directory."""
    hero = spec.get("hero")
    if not isinstance(hero, dict):
        return spec
    mark = hero.get("mark")
    if not isinstance(mark, dict) or not mark.get("svg_file"):
        return spec
    svg_file = Path(str(mark["svg_file"]))
    if svg_file.is_absolute():
        return spec
    updated = dict(spec)
    updated_hero = dict(hero)
    updated_mark = dict(mark)
    updated_mark["svg_file"] = str((source_dir / svg_file).resolve())
    updated_hero["mark"] = updated_mark
    updated["hero"] = updated_hero
    return updated


def load_spec_with_deps(
    spec_path: Path,
    _seen: tuple[Path, ...] = (),
) -> tuple[dict[str, Any], list[Path]]:
    """Load a spec.json file, resolving any 'extends' base theme files."""
    resolved = spec_path.resolve()
    if resolved in _seen:
        chain = " -> ".join(str(p) for p in (*_seen, resolved))
        raise ValueError(f"cyclic 'extends' reference: {chain}")
    if not resolved.is_file():
        raise ValueError(f"spec file not found: {resolved}")

    raw = json.loads(resolved.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"spec root must be a JSON object: {resolved}")

    raw = _resolve_relative_mark_paths(raw, resolved.parent)
    deps: list[Path] = [resolved]
    extends = raw.get("extends")
    if extends is None:
        return raw, deps
    if isinstance(extends, str):
        parents = [extends]
    elif isinstance(extends, list):
        parents = extends
    else:
        raise ValueError(f"'extends' must be a path string or list of paths in {resolved}")
    if not parents:
        return raw, deps

    merged: dict[str, Any] = {}
    for parent_ref in parents:
        if not isinstance(parent_ref, str) or not parent_ref.strip():
            raise ValueError(f"invalid 'extends' entry in {resolved}: {parent_ref!r}")
        parent_path = Path(parent_ref)
        if not parent_path.is_absolute():
            parent_path = (resolved.parent / parent_path).resolve()
        parent_spec, parent_deps = load_spec_with_deps(parent_path, _seen=(*_seen, resolved))
        deps.extend(parent_deps)
        merged = _deep_merge_spec(merged, parent_spec)

    merged = _deep_merge_spec(merged, raw)
    return merged, deps


def load_spec(spec_path: Path) -> dict[str, Any]:
    spec, _ = load_spec_with_deps(spec_path)
    return spec


def color_of(palette: dict[str, str], token: str | None, default: str = "cyan") -> str:
    if not token:
        return palette[default]
    if token.startswith("#") and re.fullmatch(r"#[0-9a-fA-F]{6}", token):
        return token
    if token in palette:
        return palette[token]
    raise ValueError(f"unknown color token {token!r}")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "item"


def esc(value: str) -> str:
    return escape(value, {'"': "&quot;"})


def is_managed_svg_name(filename: str) -> bool:
    return bool(MANAGED_SVG_RE.fullmatch(filename))


def measure_text_px(
    text: str,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
    letter_spacing: float = 0.0,
) -> float:
    """Estimate rendered SVG text width in px using proportional glyph metrics."""
    if not text:
        return 0.0
    if family == "mono":
        total_em = sum(
            1.0 if unicodedata.east_asian_width(ch) in ("W", "F") else MONO_ADVANCE_EM
            for ch in text
        )
        return total_em * font_size + letter_spacing * max(0, len(text) - 1)

    table = SERIF_WIDTHS if family == "serif" else SANS_WIDTHS
    total_em = 0.0
    for ch in text:
        if ch in table:
            total_em += table[ch]
        elif unicodedata.east_asian_width(ch) in ("W", "F"):
            total_em += 1.0
        else:
            total_em += 0.56
    weight_mult = 1.06 if bold else 1.0
    return total_em * font_size * weight_mult * CROSS_PLATFORM_MARGIN + letter_spacing * max(
        0, len(text) - 1
    )


def wrap_text_lines(
    text: str,
    max_px: float,
    max_lines: int,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
) -> list[str]:
    """Deterministically word-wrap a string to fit within max_px and max_lines.

    Never drops trailing words: if text cannot fit within max_lines, the
    overflow remains on the last line so validate_layout() flags it explicitly.
    """
    words = text.split()
    if not words or max_lines <= 0:
        return []
    lines: list[str] = []
    idx = 0
    while idx < len(words) and len(lines) < max_lines:
        if len(lines) == max_lines - 1:
            lines.append(" ".join(words[idx:]))
            break
        current = words[idx]
        idx += 1
        while idx < len(words):
            candidate = f"{current} {words[idx]}"
            if measure_text_px(candidate, font_size, family=family, bold=bold) <= max_px:
                current = candidate
                idx += 1
            else:
                break
        lines.append(current)
    return lines


def resolve_lines(
    raw: Any,
    max_px: float,
    max_lines: int,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
    auto_wrap: bool = False,
) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return wrap_text_lines(raw, max_px, max_lines, font_size, family=family, bold=bold)
    if not isinstance(raw, (list, tuple)):
        return []
    items = [str(line) for line in raw if str(line).strip()]
    if auto_wrap and items:
        return wrap_text_lines(" ".join(items), max_px, max_lines, font_size, family=family, bold=bold)
    return items[:max_lines]


def chip_width(chip: dict[str, Any]) -> int:
    if chip.get("width"):
        return int(chip["width"])
    label = str(chip["label"])
    return max(76, round(measure_text_px(label, 11.5, family="sans") + 39))


def nav_pill_width(item: dict[str, Any]) -> int:
    if item.get("width"):
        return int(item["width"])
    label = str(item["label"])
    return max(76, round(measure_text_px(label, 12.0, family="sans") + 40))


def feature_cta_width(cta: str) -> int:
    return max(84, round(measure_text_px(cta, 10.5, family="mono", bold=True) + 28))


def section_meta_width(meta: str) -> int:
    return max(64, round(measure_text_px(meta, 10.5, family="mono") + 24))


def _opt_str(val: Any) -> str:
    return "" if val is None else str(val).strip()


def _single_line_opt(val: Any) -> str:
    return "" if val is None else re.sub(r"[\r\n\t]+", " ", str(val)).strip()


def diagram_arrow_gap(nodes: list[Any]) -> int:
    has_edge_label = any(
        isinstance(node, dict) and bool(_opt_str(node.get("arrow_label")))
        for node in nodes[:-1]
    )
    return 46 if has_edge_label else 34


def derive_hero_alt(hero: dict[str, Any]) -> str:
    explicit = _single_line_opt(hero.get("alt"))
    if explicit:
        return explicit
    wordmark = _single_line_opt(hero.get("wordmark"))
    raw_hl = hero.get("headline", [])
    if isinstance(raw_hl, str):
        hl_text = raw_hl.strip()
    else:
        hl_text = " ".join(str(x).strip() for x in raw_hl if str(x).strip())
    if wordmark and hl_text:
        return f"{wordmark} -- {hl_text}"
    if hl_text:
        return hl_text
    if wordmark:
        return wordmark
    return "Header"


def github_heading_slug(heading: str) -> str:
    """Compute GitHub's Markdown anchor slug for a heading line."""
    text = re.sub(r"`([^`]*)`", r"\1", heading)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    # Strip Markdown emphasis wrappers (*em*, **strong**, _em_, __strong__) while
    # preserving intra-word underscores such as snake_case.
    text = re.sub(r"(?<!\w)_{1,2}([^_]+?)_{1,2}(?!\w)", r"\1", text)
    text = re.sub(r"\*{1,2}([^*]+?)\*{1,2}", r"\1", text)
    out: list[str] = []
    for ch in text.strip().lower():
        if ch.isalnum() or ch in ("-", "_"):
            out.append(ch)
        elif ch.isspace():
            out.append("-")
    return "".join(out)


_HTML_ANCHOR_RE = re.compile(r"""<a\b[^>]*\s(?:id|name)\s*=\s*(?P<q>["'])(?P<val>[^"']+)(?P=q)""", re.IGNORECASE)


def _strip_inline_code_spans(line: str) -> str:
    """Replace CommonMark §6.1 backtick code spans with spaces so HTML scanning ignores them."""
    runs = [(m.start(), m.end() - m.start()) for m in re.finditer(r"`+", line)]
    spans: list[tuple[int, int]] = []
    idx = 0
    while idx < len(runs):
        start_pos, run_len = runs[idx]
        close_idx = idx + 1
        while close_idx < len(runs) and runs[close_idx][1] != run_len:
            close_idx += 1
        if close_idx < len(runs):
            spans.append((start_pos, runs[close_idx][0] + runs[close_idx][1]))
            idx = close_idx + 1
        else:
            idx += 1
    if not spans:
        return line
    parts: list[str] = []
    cur = 0
    for s, e in spans:
        parts.append(line[cur:s])
        parts.append(" ")
        cur = e
    parts.append(line[cur:])
    return "".join(parts)


def extract_markdown_anchors(md_text: str) -> set[str]:
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    fence_char = ""
    fence_len = 0
    in_html_comment = False
    for line in md_text.splitlines():
        m_fence = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if m_fence:
            marker = m_fence.group(1)
            if not fence_char:
                fence_char, fence_len = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and line[m_fence.end() :].strip() == "":
                fence_char, fence_len = "", 0
            continue
        if fence_char:
            continue
        if line.startswith("    ") or line.startswith("\t"):
            continue
        scan_line = _strip_inline_code_spans(line)
        # Strip HTML comments (single-line and multi-line) before scanning for <a id|name>.
        if in_html_comment:
            end_idx = scan_line.find("-->")
            if end_idx == -1:
                continue
            scan_line = scan_line[end_idx + 3 :]
            in_html_comment = False
        scan_line = re.sub(r"<!--.*?-->", "", scan_line)
        start_idx = scan_line.find("<!--")
        if start_idx != -1:
            scan_line = scan_line[:start_idx]
            in_html_comment = True
        for m_anchor in _HTML_ANCHOR_RE.finditer(scan_line):
            raw_id = m_anchor.group("val").strip().lower()
            if raw_id:
                anchors.add(raw_id)
        m = re.match(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if not m:
            continue
        base = github_heading_slug(m.group(1))
        if not base:
            continue
        seen = counts.get(base, 0)
        counts[base] = seen + 1
        anchors.add(base if seen == 0 else f"{base}-{seen}")
    return anchors


def _check_variant(
    component_name: str,
    data: dict[str, Any] | None,
    prefix: str,
    errors: list[str],
    explicit: str | None = None,
) -> str | None:
    try:
        return resolve_variant(component_name, data, explicit=explicit)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith(f"{component_name}.variant "):
            rest = msg[len(f"{component_name}.variant ") :]
            msg = f"{prefix} {rest}" if prefix.endswith("_variant") else f"{prefix}.variant {rest}"
        elif msg.startswith(f"{component_name}."):
            msg = f"{prefix}.{msg[len(component_name) + 1:]}"
        else:
            msg = f"{prefix}: {msg}"
        errors.append(msg)
        return None


def _validate_feature_layout(
    feat: Any,
    prefix: str,
    auto_wrap: bool,
    errors: list[str],
) -> None:
    if not isinstance(feat, dict):
        errors.append(f"{prefix} must be an object")
        return
    variant = _check_variant("feature", feat, prefix, errors)
    if feat.get("url") and not is_safe_url(str(feat["url"])):
        errors.append(f"{prefix}.url uses disallowed URL scheme: {feat['url']!r}")

    pillars = feat.get("pillars", [])
    if not isinstance(pillars, list) or not pillars or len(pillars) > 4:
        count = len(pillars) if isinstance(pillars, list) else type(pillars).__name__
        errors.append(f"{prefix}.pillars must have 1 to 4 items, got {count}")
        return
    if variant == "native":
        for pi, pillar in enumerate(pillars):
            if not isinstance(pillar, dict):
                errors.append(f"{prefix}.pillars[{pi}] must be an object")
                continue
            raw_pl = pillar.get("lines", [])
            if raw_pl is not None and not isinstance(raw_pl, (str, list)):
                errors.append(f"{prefix}.pillars[{pi}].lines must be a string or list of strings")
        return

    feat_wrap = bool(feat.get("auto_wrap", auto_wrap))
    cta_raw = str(feat.get("cta", "OPEN ↗"))
    cta_x = 832 - feature_cta_width(cta_raw)
    eb = str(feat.get("eyebrow", ""))
    eb_w = measure_text_px(eb, 10.5, family="mono", bold=True, letter_spacing=1.4)
    if 28 + eb_w > cta_x - 12:
        errors.append(f"{prefix}.eyebrow collides with CTA pill ({28 + eb_w:.0f}px > {cta_x - 12}px)")

    for field, size, fam, bold in (
        ("title", 20.5, "serif", True),
        ("lead", 13.0, "sans", False),
        ("lead_emphasis", 13.0, "sans", False),
    ):
        val = str(feat.get(field, ""))
        w = measure_text_px(val, size, family=fam, bold=bold)
        if w > 804:
            errors.append(f"{prefix}.{field} overflows 804px ({w:.0f}px > 804px)")

    n = len(pillars)
    card_w = (804 - 12 * (n - 1)) // n
    inner_w = card_w - 28
    for pi, pillar in enumerate(pillars):
        if not isinstance(pillar, dict):
            errors.append(f"{prefix}.pillars[{pi}] must be an object")
            continue
        p_label = str(pillar.get("label", f"0{pi + 1}"))
        lw = measure_text_px(p_label, 10, family="mono", bold=True)
        if lw > inner_w:
            errors.append(f"{prefix}.pillars[{pi}].label overflows ({lw:.0f}px > {inner_w}px)")
        raw_pl = pillar.get("lines", [])
        if raw_pl is not None and not isinstance(raw_pl, (str, list)):
            errors.append(f"{prefix}.pillars[{pi}].lines must be a string or list of strings")
            continue
        if isinstance(raw_pl, list) and not feat_wrap and len(raw_pl) > 3:
            errors.append(f"{prefix}.pillars[{pi}].lines has {len(raw_pl)} lines (max 3)")
        p_lines = resolve_lines(raw_pl, inner_w, 3, 12.0, family="sans", auto_wrap=feat_wrap)
        for li, line in enumerate(p_lines):
            w = measure_text_px(line, 12.0, family="sans")
            if w > inner_w:
                errors.append(
                    f"{prefix}.pillars[{pi}].lines[{li}] overflows ({w:.0f}px > {inner_w}px): {line!r}"
                )


def _validate_cards_layout(
    cards: Any,
    prefix: str,
    auto_wrap: bool,
    errors: list[str],
    variant: str = "boxed",
) -> None:
    if not isinstance(cards, list):
        errors.append(f"{prefix} must be a list of cards")
        return
    for ci, card in enumerate(cards):
        if not isinstance(card, dict):
            errors.append(f"{prefix}[{ci}] must be an object")
            continue
        if card.get("url") and not is_safe_url(str(card["url"])):
            errors.append(f"{prefix}[{ci}].url uses disallowed URL scheme: {card['url']!r}")
        title = str(card.get("title", "")).strip()
        if not title:
            errors.append(f"{prefix}[{ci}].title is required")
        raw_cl = card.get("lines", [])
        if raw_cl is not None and not isinstance(raw_cl, (str, list)):
            errors.append(f"{prefix}[{ci}].lines must be a string or list of strings")
            continue
        if variant == "native":
            continue
        card_wrap = bool(card.get("auto_wrap", auto_wrap))
        eb = str(card.get("eyebrow", ""))
        eb_w = measure_text_px(eb, 10, family="mono", bold=True, letter_spacing=1.2)
        if eb_w > 342:
            errors.append(f"{prefix}[{ci}].eyebrow overflows ({eb_w:.0f}px > 342px)")
        if title:
            tw = measure_text_px(title, 19, family="serif", bold=True)
            if tw > 378:
                errors.append(f"{prefix}[{ci}].title overflows ({tw:.0f}px > 378px): {title!r}")
        if isinstance(raw_cl, list) and not card_wrap and len(raw_cl) > 2:
            errors.append(f"{prefix}[{ci}].lines has {len(raw_cl)} lines (max 2)")
        c_lines = resolve_lines(raw_cl, 378, 2, 12.5, family="sans", auto_wrap=card_wrap)
        for li, line in enumerate(c_lines):
            w = measure_text_px(line, 12.5, family="sans")
            if w > 378:
                errors.append(f"{prefix}[{ci}].lines[{li}] overflows ({w:.0f}px > 378px): {line!r}")
        footer = str(card.get("footer", ""))
        fw = measure_text_px(footer, 10.5, family="mono")
        if fw > 378:
            errors.append(f"{prefix}[{ci}].footer overflows ({fw:.0f}px > 378px): {footer!r}")


def _validate_stats_boxed_layout(stats: dict[str, Any], prefix: str, errors: list[str]) -> None:
    items = stats.get("items", [])
    eb = _opt_str(stats.get("eyebrow"))
    if eb:
        eb_w = measure_text_px(eb, 10.0, family="mono", bold=True, letter_spacing=1.4)
        if eb_w > 804:
            errors.append(f"{prefix}.eyebrow overflows 804px ({eb_w:.0f}px > 804px)")
    n = len(items)
    card_w = (804 - 12 * (n - 1)) // n
    inner_w = card_w - 28
    for idx, item in enumerate(items):
        label = _opt_str(item.get("label"))
        value = _opt_str(item.get("value"))
        detail = _opt_str(item.get("detail"))
        if label:
            lw = measure_text_px(label, 10.0, family="mono", bold=True, letter_spacing=0.9)
            if lw > inner_w:
                errors.append(f"{prefix}.items[{idx}].label overflows ({lw:.0f}px > {inner_w}px): {label!r}")
        if value:
            val_size = 22.0 if detail else 24.0
            vw = measure_text_px(value, val_size, family="serif", bold=True)
            if vw > inner_w:
                errors.append(f"{prefix}.items[{idx}].value overflows ({vw:.0f}px > {inner_w}px): {value!r}")
        if detail:
            dw = measure_text_px(detail, 11.0, family="sans")
            if dw > inner_w:
                errors.append(f"{prefix}.items[{idx}].detail overflows ({dw:.0f}px > {inner_w}px): {detail!r}")


def _validate_stats_layout(stats: Any, prefix: str, errors: list[str]) -> None:
    errors.extend(
        validate_stats_layout(
            stats,
            measure_fn=measure_text_px,
            safe_url_fn=is_safe_url,
            boxed_validate_fn=_validate_stats_boxed_layout,
            prefix=prefix,
        )
    )


def _validate_section_boxed_layout(sec: dict[str, Any], prefix: str, errors: list[str]) -> None:
    try:
        level = resolve_section_level(sec, field=f"{prefix}.level")
    except ValueError:
        level = 2
    title = _opt_str(sec.get("title"))
    index = _opt_str(sec.get("index"))
    eyebrow = _opt_str(sec.get("eyebrow"))
    meta = _opt_str(sec.get("meta"))
    if index:
        iw = measure_text_px(index, 11.0, family="mono", bold=True)
        if iw > 28:
            errors.append(f"{prefix}.index overflows 28px badge ({iw:.0f}px > 28px): {index!r}")
    meta_w = 0
    if meta:
        meta_w = section_meta_width(meta)
        if meta_w > 300:
            errors.append(f"{prefix}.meta pill overflows 300px ({meta_w}px > 300px): {meta!r}")
    title_x = 68 if index else 24
    right_bound = (836 - meta_w - 16) if meta else 836
    avail_w = right_bound - title_x
    if avail_w <= 0:
        errors.append(f"{prefix} leaves no horizontal space for title")
        return
    if eyebrow:
        ew = measure_text_px(eyebrow, 10.0, family="mono", bold=True, letter_spacing=1.3)
        if ew > avail_w:
            errors.append(f"{prefix}.eyebrow overflows ({ew:.0f}px > {avail_w}px): {eyebrow!r}")
    if title:
        if level == 1:
            t_size = 21.0 if eyebrow else 24.0
        elif level == 3:
            t_size = 15.0 if eyebrow else 16.5
        else:
            t_size = 18.0 if eyebrow else 20.0
        tw = measure_text_px(title, t_size, family="serif", bold=True)
        if tw > avail_w:
            errors.append(f"{prefix}.title overflows ({tw:.0f}px > {avail_w}px): {title!r}")


def _validate_section_layout(sec: Any, prefix: str, errors: list[str]) -> None:
    errors.extend(
        validate_section_layout(
            sec,
            measure_fn=measure_text_px,
            safe_url_fn=is_safe_url,
            boxed_validate_fn=_validate_section_boxed_layout,
            prefix=prefix,
        )
    )


def _validate_diagram_boxed_layout(diag: dict[str, Any], prefix: str, errors: list[str]) -> None:
    nodes = diag.get("nodes", [])
    if not isinstance(nodes, list) or len(nodes) < 2 or len(nodes) > 5:
        count = len(nodes) if isinstance(nodes, list) else type(nodes).__name__
        errors.append(f"{prefix}.nodes must have 2 to 5 items, got {count}")
        return
    title_val = diag.get("title")
    title = "ARCHITECTURE" if title_val is None else str(title_val).strip()
    caption = _opt_str(diag.get("caption"))
    title_w = measure_text_px(title, 10.5, family="mono", bold=True, letter_spacing=1.4) if title else 0.0
    caption_w = measure_text_px(caption, 10.5, family="mono") if caption else 0.0
    if title_w > 804:
        errors.append(f"{prefix}.title overflows 804px ({title_w:.0f}px > 804px)")
    if caption_w > 804:
        errors.append(f"{prefix}.caption overflows 804px ({caption_w:.0f}px > 804px)")
    if title and caption and 28 + title_w + 16 > 832 - caption_w:
        errors.append(
            f"{prefix}.title collides with caption ({28 + title_w + 16:.0f}px > {832 - caption_w:.0f}px)"
        )

    n = len(nodes)
    arrow_gap = diagram_arrow_gap(nodes)
    node_w = (804 - arrow_gap * (n - 1)) // n
    inner_w = node_w - 20
    for idx, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(f"{prefix}.nodes[{idx}] must be an object")
            continue
        ntitle = _opt_str(node.get("title"))
        if not ntitle:
            errors.append(f"{prefix}.nodes[{idx}].title is required")
        else:
            tw = measure_text_px(ntitle, 11.5, family="mono", bold=True)
            if tw > inner_w:
                errors.append(f"{prefix}.nodes[{idx}].title overflows ({tw:.0f}px > {inner_w}px): {ntitle!r}")
        sub1_raw = _opt_str(node.get("sub1"))
        sub2_raw = _opt_str(node.get("sub2"))
        sub_raw = _opt_str(node.get("sub"))
        sub_fields = (("sub1", sub1_raw), ("sub2", sub2_raw)) if (sub1_raw or sub2_raw) else (("sub", sub_raw),)
        for field, val in sub_fields:
            if val:
                sw = measure_text_px(val, 11.0, family="sans")
                if sw > inner_w:
                    errors.append(f"{prefix}.nodes[{idx}].{field} overflows ({sw:.0f}px > {inner_w}px): {val!r}")
        edge = _opt_str(node.get("arrow_label"))
        if edge and idx < n - 1:
            ew = measure_text_px(edge, 9.0, family="mono")
            if ew > arrow_gap - 4:
                errors.append(
                    f"{prefix}.nodes[{idx}].arrow_label overflows gap ({ew:.0f}px > {arrow_gap - 4}px): {edge!r}"
                )

    status = _opt_str(diag.get("status"))
    if status:
        sw = measure_text_px(status, 10.5, family="mono")
        if sw > 764:
            errors.append(f"{prefix}.status overflows status bar ({sw:.0f}px > 764px): {status!r}")


def _validate_diagram_layout(
    diag: Any,
    prefix: str,
    errors: list[str],
    *,
    preference: str | None = None,
) -> None:
    errors.extend(
        validate_diagram_layout(
            diag,
            measure_fn=measure_text_px,
            safe_url_fn=is_safe_url,
            boxed_validate_fn=_validate_diagram_boxed_layout,
            prefix=prefix,
            preference=preference,
        )
    )


def _validate_callout_boxed_layout(
    callout: dict[str, Any],
    prefix: str,
    callout_wrap: bool,
    errors: list[str],
) -> None:
    raw_kind = callout.get("kind")
    kind = raw_kind.strip().lower() if isinstance(raw_kind, str) else "note"
    _, preset_badge = CALLOUT_PRESETS.get(kind, ("blue", "NOTE"))
    badge = _opt_str(callout.get("badge")) or preset_badge
    cta_raw = _opt_str(callout.get("cta"))
    badge_right = 41 + measure_text_px(badge, 10.0, family="mono", bold=True, letter_spacing=1.3)
    if cta_raw:
        cta_x = 832 - feature_cta_width(cta_raw)
        if badge_right > cta_x - 12:
            errors.append(f"{prefix}.badge collides with CTA pill ({badge_right:.0f}px > {cta_x - 12}px)")
    elif badge_right > 832:
        errors.append(f"{prefix}.badge overflows 832px ({badge_right:.0f}px > 832px)")

    title = _opt_str(callout.get("title"))
    if title:
        tw = measure_text_px(title, 17.5, family="serif", bold=True)
        if tw > 808:
            errors.append(f"{prefix}.title overflows 808px ({tw:.0f}px > 808px): {title!r}")

    raw_lines = callout.get("lines", [])
    if isinstance(raw_lines, list) and not callout_wrap and len(raw_lines) > 2:
        errors.append(f"{prefix}.lines has {len(raw_lines)} lines (max 2)")
    c_lines = resolve_lines(raw_lines, 808, 2, 13.0, family="sans", auto_wrap=callout_wrap)
    for li, line in enumerate(c_lines):
        w = measure_text_px(line, 13.0, family="sans")
        if w > 808:
            errors.append(f"{prefix}.lines[{li}] overflows 808px ({w:.0f}px > 808px): {line!r}")


def _validate_callout_layout(
    callout: Any,
    prefix: str,
    auto_wrap: bool,
    errors: list[str],
) -> None:
    errors.extend(
        validate_callout_layout(
            callout,
            measure_fn=measure_text_px,
            resolve_lines_fn=resolve_lines,
            safe_url_fn=is_safe_url,
            boxed_validate_fn=_validate_callout_boxed_layout,
            auto_wrap=auto_wrap,
            prefix=prefix,
        )
    )


def validate_layout(spec: dict[str, Any]) -> list[str]:
    """Validate text widths and geometric bounds against SVG box dimensions."""
    errors: list[str] = []
    auto_wrap = bool(spec.get("auto_wrap", False))

    if "hero" in spec:
        hero = spec["hero"]
        if not isinstance(hero, dict):
            errors.append("hero must be an object")
        else:
            hero_variant = _check_variant("hero", hero, "hero", errors)
            if hero.get("url") and not is_safe_url(str(hero["url"])):
                errors.append(f"hero.url uses disallowed URL scheme: {hero['url']!r}")
            if hero_variant != "native":
                hero_wrap = bool(hero.get("auto_wrap", auto_wrap))
                has_mark = bool(hero.get("mark"))
                raw_wm = hero.get("wordmark")
                raw_eb = hero.get("eyebrow")
                if raw_wm is not None and not isinstance(raw_wm, str):
                    errors.append("hero.wordmark must be a string")
                elif _has_control_char(raw_wm):
                    errors.append("hero.wordmark contains XML-illegal control characters")
                if raw_eb is not None and not isinstance(raw_eb, str):
                    errors.append("hero.eyebrow must be a string")
                elif _has_control_char(raw_eb):
                    errors.append("hero.eyebrow contains XML-illegal control characters")
                wordmark = _single_line_opt(raw_wm) if isinstance(raw_wm, str) else ""
                has_wordmark = bool(wordmark)
                has_lockup = has_mark or has_wordmark
                has_schematic = bool(hero.get("schematic"))
                max_x = 516 if has_schematic else 824
                left_max_w = max_x - 36
                header_x = 86 if has_mark else (49 if has_wordmark else 36)
                header_max_w = max_x - header_x

                eyebrow = _single_line_opt(raw_eb) if isinstance(raw_eb, str) else ""
                if has_mark and has_wordmark:
                    w = measure_text_px(wordmark, 16, family="mono", bold=True, letter_spacing=0.4)
                    if w > header_max_w:
                        errors.append(f"hero.wordmark overflows left column ({w:.0f}px > {header_max_w}px)")
                elif has_wordmark:
                    wm_size = 22 if eyebrow else 24
                    w = measure_text_px(wordmark, wm_size, family="sans", bold=True, letter_spacing=-0.3)
                    if w > header_max_w:
                        errors.append(f"hero.wordmark overflows left column ({w:.0f}px > {header_max_w}px)")

                if eyebrow:
                    eb_size = 10.5 if has_wordmark else 11.0
                    eb_ls = 1.4 if (has_mark and has_wordmark) else (1.3 if has_wordmark else 1.5)
                    w = measure_text_px(eyebrow, eb_size, family="mono", bold=True, letter_spacing=eb_ls)
                    if w > header_max_w:
                        errors.append(f"hero.eyebrow overflows left column ({w:.0f}px > {header_max_w}px)")

                hl_size = 29 if has_lockup else 30
                raw_hl = hero.get("headline", [])
                if isinstance(raw_hl, list) and not hero_wrap and len(raw_hl) > 2:
                    errors.append(f"hero.headline has {len(raw_hl)} lines (max 2)")
                headlines = resolve_lines(raw_hl, left_max_w, 2, hl_size, family="serif", bold=True, auto_wrap=hero_wrap)
                for idx, line in enumerate(headlines):
                    w = measure_text_px(line, hl_size, family="serif", bold=True)
                    if w > left_max_w:
                        errors.append(f"hero.headline[{idx}] overflows left column ({w:.0f}px > {left_max_w}px): {line!r}")

                raw_sub = hero.get("subtitle", [])
                if isinstance(raw_sub, list) and not hero_wrap and len(raw_sub) > 2:
                    errors.append(f"hero.subtitle has {len(raw_sub)} lines (max 2)")
                subtitles = resolve_lines(raw_sub, left_max_w, 2, 13.5, family="sans", auto_wrap=hero_wrap)
                for idx, line in enumerate(subtitles):
                    w = measure_text_px(line, 13.5, family="sans")
                    if w > left_max_w:
                        errors.append(f"hero.subtitle[{idx}] overflows left column ({w:.0f}px > {left_max_w}px): {line!r}")

                chips = hero.get("chips", [])
                if not isinstance(chips, list):
                    errors.append("hero.chips must be a list of chip objects")
                else:
                    if len(chips) > 4:
                        errors.append(f"hero.chips has {len(chips)} items (max 4)")
                    valid_chips: list[dict[str, Any]] = []
                    for ci, chip in enumerate(chips[:4]):
                        if not isinstance(chip, dict) or not str(chip.get("label", "")).strip():
                            errors.append(f"hero.chips[{ci}] must be an object with a non-empty 'label'")
                            continue
                        valid_chips.append(chip)
                        cw = chip_width(chip)
                        if cw < 40:
                            errors.append(f"hero.chips[{ci}].width ({cw}px) must be at least 40px")
                        needed = measure_text_px(str(chip["label"]), 11.5, family="sans") + 32
                        if cw < needed:
                            errors.append(
                                f"hero.chips[{ci}] explicit width ({cw}px) is narrower than label ({needed:.0f}px)"
                            )
                    if valid_chips:
                        total_chips_w = sum(chip_width(c) for c in valid_chips) + 10 * max(0, len(valid_chips) - 1)
                        if 36 + total_chips_w > max_x:
                            errors.append(
                                f"hero.chips right edge ({36 + total_chips_w}px) exceeds safe bound ({max_x}px)"
                            )

                schematic = hero.get("schematic")
                if schematic is not None and not isinstance(schematic, dict):
                    errors.append("hero.schematic must be an object")
                elif isinstance(schematic, dict):
                    s_title = str(schematic.get("title", "ARCHITECTURE"))
                    w = measure_text_px(s_title, 10, family="mono", letter_spacing=1.2)
                    if w > 264:
                        errors.append(f"hero.schematic.title overflows ({w:.0f}px > 264px)")

                    left = schematic.get("left", {"title": "INPUT", "sub": "parsed"})
                    if isinstance(left, dict):
                        for field, size, fam, bold in (
                            ("title", 10.5, "mono", True),
                            ("sub", 10.0, "sans", False),
                        ):
                            val = str(left.get(field, ""))
                            w = measure_text_px(val, size, family=fam, bold=bold)
                            if w > 72:
                                errors.append(f"hero.schematic.left.{field} overflows node ({w:.0f}px > 72px): {val!r}")

                    center = schematic.get("center", {"title": "CORE", "sub1": "policy", "sub2": "gate"})
                    if isinstance(center, dict):
                        for field, size, fam, bold in (
                            ("title", 10.5, "mono", True),
                            ("sub1", 10.0, "sans", False),
                            ("sub2", 10.0, "sans", False),
                        ):
                            val = str(center.get(field, ""))
                            w = measure_text_px(val, size, family=fam, bold=bold)
                            if w > 76:
                                errors.append(f"hero.schematic.center.{field} overflows node ({w:.0f}px > 76px): {val!r}")

                    right = schematic.get("right", {"title": "OUT", "sub": "verified"})
                    if isinstance(right, dict):
                        for field, size, fam, bold in (
                            ("title", 10.0, "mono", True),
                            ("sub", 10.0, "sans", False),
                        ):
                            val = str(right.get(field, ""))
                            w = measure_text_px(val, size, family=fam, bold=bold)
                            if w > 50:
                                errors.append(f"hero.schematic.right.{field} overflows node ({w:.0f}px > 50px): {val!r}")

                    status = str(schematic.get("status", "status: nominal"))
                    w = measure_text_px(status, 10, family="mono")
                    if w > 231:
                        errors.append(f"hero.schematic.status overflows status bar ({w:.0f}px > 231px): {status!r}")

    nav_variant = _check_variant("nav", None, "nav_variant", errors, explicit=spec.get("nav_variant"))
    if "nav" in spec:
        nav_items = spec["nav"]
        if not isinstance(nav_items, list):
            errors.append("nav must be a list of link objects")
        elif nav_items:
            valid_nav: list[dict[str, Any]] = []
            for ni, item in enumerate(nav_items):
                if not isinstance(item, dict) or not str(item.get("label", "")).strip():
                    errors.append(f"nav[{ni}] must be an object with a non-empty 'label'")
                    continue
                if not str(item.get("url", "")).strip():
                    errors.append(f"nav[{ni}].url is required")
                if item.get("url") and not is_safe_url(str(item["url"])):
                    errors.append(f"nav[{ni}].url uses disallowed URL scheme: {item['url']!r}")
                valid_nav.append(item)
                if nav_variant != "native":
                    nw = nav_pill_width(item)
                    if nw < 40:
                        errors.append(f"nav[{ni}].width ({nw}px) must be at least 40px")
                    needed = measure_text_px(str(item["label"]), 12.0, family="sans") + 32
                    if nw < needed:
                        errors.append(
                            f"nav[{ni}] explicit width ({nw}px) is narrower than label ({needed:.0f}px)"
                        )
            if valid_nav and nav_variant != "native":
                total_nav_w = sum(nav_pill_width(item) for item in valid_nav) + 6 * max(0, len(valid_nav) - 1)
                if total_nav_w > 860:
                    errors.append(f"nav pills row overflows 860px ({total_nav_w}px > 860px)")

    if "stats" in spec:
        _validate_stats_layout(spec["stats"], "stats", errors)

    if "feature" in spec:
        _validate_feature_layout(spec["feature"], "feature", auto_wrap, errors)

    diagram_pref: str | None = None
    try:
        diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))
    except ValueError as exc:
        errors.append(str(exc))
    try:
        validate_surface(spec.get("surface"), field="surface")
    except ValueError as exc:
        errors.append(str(exc))

    if "diagram" in spec:
        _validate_diagram_layout(spec["diagram"], "diagram", errors, preference=diagram_pref)

    if "callout" in spec:
        _validate_callout_layout(spec["callout"], "callout", auto_wrap, errors)

    if "table" in spec:
        validate_table_layout(
            spec["table"],
            "table",
            errors,
            measure_fn=measure_text_px,
            is_safe_url_fn=is_safe_url,
        )

    if "code" in spec:
        errors.extend(
            validate_code_layout(
                spec["code"],
                measure_fn=measure_text_px,
                safe_url_fn=is_safe_url,
                prefix="code",
            )
        )

    if "sections" in spec:
        secs = spec["sections"]
        if not isinstance(secs, list):
            errors.append("sections must be a list of section objects")
        else:
            for si, sec in enumerate(secs):
                _validate_section_layout(sec, f"sections[{si}]", errors)

    cards_variant = _check_variant("cards", None, "cards_variant", errors, explicit=spec.get("cards_variant"))
    if "cards" in spec:
        _validate_cards_layout(spec["cards"], "cards", auto_wrap, errors, variant=cards_variant or "boxed")

    if "blocks" in spec and spec["blocks"] is not None:
        blocks = spec["blocks"]
        if not isinstance(blocks, dict):
            errors.append("blocks must be a JSON object mapping block IDs to module definitions")
        else:
            for bid, block in blocks.items():
                if not isinstance(bid, str) or not BLOCK_ID_RE.fullmatch(bid):
                    errors.append(f"blocks.{bid!r} ID must match ^[a-z0-9]+(?:-[a-z0-9]+)*$")
                    continue
                if not isinstance(block, dict):
                    errors.append(f"blocks.{bid} must be an object")
                    continue
                btype = block.get("type")
                if btype not in BLOCK_TYPES:
                    valid = ", ".join(sorted(BLOCK_TYPES))
                    errors.append(f"blocks.{bid}.type {btype!r} invalid; expected one of: {valid}")
                    continue
                bwrap = block["auto_wrap"] if isinstance(block.get("auto_wrap"), bool) else auto_wrap
                if btype == "stats":
                    _validate_stats_layout(block, f"blocks.{bid}", errors)
                elif btype == "section":
                    _validate_section_layout(block, f"blocks.{bid}", errors)
                elif btype == "diagram":
                    _validate_diagram_layout(block, f"blocks.{bid}", errors, preference=diagram_pref)
                elif btype == "callout":
                    _validate_callout_layout(block, f"blocks.{bid}", bwrap, errors)
                elif btype == "table":
                    validate_table_layout(
                        block,
                        f"blocks.{bid}",
                        errors,
                        measure_fn=measure_text_px,
                        is_safe_url_fn=is_safe_url,
                    )
                elif btype == "code":
                    errors.extend(
                        validate_code_layout(
                            block,
                            measure_fn=measure_text_px,
                            safe_url_fn=is_safe_url,
                            prefix=f"blocks.{bid}",
                        )
                    )
                elif btype == "feature":
                    _validate_feature_layout(block, f"blocks.{bid}", bwrap, errors)
                elif btype == "cards":
                    bvar = _check_variant("cards", block, f"blocks.{bid}", errors)
                    cards_list = block.get("cards")
                    if not isinstance(cards_list, list) or not cards_list:
                        errors.append(f"blocks.{bid}.cards must be a non-empty list")
                    else:
                        _validate_cards_layout(
                            cards_list, f"blocks.{bid}.cards", bwrap, errors, variant=bvar or "boxed"
                        )

    return errors


def validate_links(
    spec: dict[str, Any],
    repo_root: Path,
    readme_text: str | None = None,
) -> list[str]:
    """Validate that local relative URLs and in-README anchor links resolve."""
    errors: list[str] = []
    urls: list[tuple[str, str]] = []
    if "hero" in spec and isinstance(spec["hero"], dict) and spec["hero"].get("url"):
        urls.append(("hero.url", str(spec["hero"]["url"])))
    for idx, item in enumerate(spec.get("nav", [])):
        if isinstance(item, dict) and item.get("url"):
            urls.append((f"nav[{idx}].url", str(item["url"])))
    if "stats" in spec and isinstance(spec["stats"], dict):
        urls.extend(collect_stats_urls(spec["stats"], "stats"))
    if "feature" in spec and isinstance(spec["feature"], dict) and spec["feature"].get("url"):
        urls.append(("feature.url", str(spec["feature"]["url"])))
    if "diagram" in spec and isinstance(spec["diagram"], dict):
        urls.extend(collect_diagram_urls(spec["diagram"], "diagram"))
    if "callout" in spec and isinstance(spec["callout"], dict):
        urls.extend(collect_callout_urls(spec["callout"], "callout"))
    if "table" in spec:
        urls.extend(collect_table_urls(spec["table"], "table"))
    if "code" in spec and isinstance(spec["code"], dict):
        urls.extend(collect_code_urls(spec["code"], "code"))
    for idx, sec in enumerate(spec.get("sections", [])):
        if isinstance(sec, dict):
            urls.extend(collect_section_urls(sec, f"sections[{idx}]"))
    for idx, card in enumerate(spec.get("cards", [])):
        if isinstance(card, dict) and card.get("url"):
            urls.append((f"cards[{idx}].url", str(card["url"])))
    blocks = spec.get("blocks")
    if isinstance(blocks, dict):
        for bid, block in blocks.items():
            if not isinstance(block, dict):
                continue
            if block.get("type") == "table":
                urls.extend(collect_table_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "code":
                urls.extend(collect_code_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "diagram":
                urls.extend(collect_diagram_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "callout":
                urls.extend(collect_callout_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "section":
                urls.extend(collect_section_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "stats":
                urls.extend(collect_stats_urls(block, f"blocks.{bid}"))
            elif block.get("url"):
                urls.append((f"blocks.{bid}.url", str(block["url"])))
            if block.get("type") == "cards" and isinstance(block.get("cards"), list):
                for ci, card in enumerate(block["cards"]):
                    if isinstance(card, dict) and card.get("url"):
                        urls.append((f"blocks.{bid}.cards[{ci}].url", str(card["url"])))

    readme_anchors = extract_markdown_anchors(readme_text) if readme_text is not None else None
    resolved_root = repo_root.resolve()

    for field, raw_url in urls:
        url = raw_url.strip()
        if not is_safe_url(url):
            errors.append(f"{field}: disallowed URL scheme: {raw_url!r}")
            continue
        parsed = urlparse(url)
        if parsed.scheme.lower() in ("http", "https", "mailto"):
            continue
        if url.startswith("#"):
            if readme_anchors is not None:
                frag = unquote(url[1:]).strip().lower()
                if frag not in readme_anchors:
                    errors.append(f"{field}: anchor {url!r} not found in README headings")
            continue
        raw_path, _, frag = url.partition("#")
        path_part = unquote(raw_path.split("?", 1)[0])
        if path_part.startswith("/"):
            errors.append(f"{field}: absolute local path not allowed in repo links: {url!r}")
            continue
        target = (resolved_root / path_part).resolve()
        if not target.is_relative_to(resolved_root):
            errors.append(f"{field}: local link escapes repository root: {url!r}")
            continue
        if not target.exists():
            errors.append(f"{field}: local target does not exist: {url!r}")
            continue
        if frag and target.is_file() and target.suffix.lower() in (".md", ".markdown"):
            target_anchors = extract_markdown_anchors(target.read_text(encoding="utf-8", errors="ignore"))
            if unquote(frag).strip().lower() not in target_anchors:
                errors.append(f"{field}: anchor #{frag} not found in {path_part}")

    return errors


def validate_svg(svg_text: str, filename: str = "<memory>") -> None:
    if not svg_text.strip():
        raise ValueError(f"{filename}: empty SVG output")
    for label, pattern in FORBIDDEN_SVG_PATTERNS:
        if pattern.search(svg_text):
            raise ValueError(f"{filename}: forbidden GitHub SVG construct ({label})")
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        raise ValueError(f"{filename}: invalid XML: {exc}") from exc
    if not root.tag.endswith("svg"):
        raise ValueError(f"{filename}: root element must be <svg>, got {root.tag}")
    for elem in root.iter():
        tag_lower = _local_tag(elem.tag).lower()
        if tag_lower in ("script", "foreignobject"):
            raise ValueError(f"{filename}: forbidden GitHub SVG construct (<{tag_lower}> element)")
        for attr in elem.attrib:
            if _local_tag(attr).lower().startswith("on"):
                raise ValueError(f"{filename}: forbidden GitHub SVG construct (inline event handler {attr!r})")


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _collect_visible_paths(elem: ET.Element, out: list[tuple[str, str | None]]) -> None:
    for child in elem:
        name = _local_tag(child.tag)
        if name in SKIP_GEOMETRY_CONTAINERS:
            continue
        if name == "path":
            d_attr = (child.attrib.get("d") or "").strip()
            if d_attr:
                out.append((d_attr, child.attrib.get("fill-rule")))
        _collect_visible_paths(child, out)


def _sanitize_style_text(css: str) -> str:
    if "<" in css or ">" in css:
        raise ValueError("hero.mark <style> may not contain angle brackets")
    for pattern in FORBIDDEN_STYLE_PATTERNS:
        if pattern.search(css):
            raise ValueError("hero.mark <style> contains forbidden CSS construct")
    return css.strip()


def _sanitize_artwork_element(elem: ET.Element, id_prefix: str, indent: int = 8) -> str:
    name = _local_tag(elem.tag)
    if name in ("metadata", "title", "desc"):
        return ""
    if name not in SAFE_ARTWORK_TAGS:
        raise ValueError(f"hero.mark preserve_colors disallows SVG element <{name}>")

    pad = " " * indent
    if name == "style":
        css_text = _sanitize_style_text(elem.text or "")
        if not css_text:
            return ""
        return f"{pad}<style>{css_text}</style>"

    anim_attr = (elem.attrib.get("attributeName") or "").strip() if name in ("animate", "animateTransform") else ""
    if name in ("animate", "animateTransform") and anim_attr not in SAFE_ANIMATE_ATTRS:
        raise ValueError(f"hero.mark disallows animated attributeName {anim_attr!r}")

    attrs: list[str] = []
    for raw_k, raw_v in elem.attrib.items():
        if "}" in raw_k:
            raise ValueError(f"hero.mark preserve_colors disallows namespaced attribute {raw_k!r}")
        if raw_k not in SAFE_ARTWORK_ATTRS:
            continue
        val = raw_v.strip()
        if raw_k == "id":
            if not SAFE_ID_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains invalid SVG id {val!r}")
            val = f"{id_prefix}{val}"
        elif raw_k == "class":
            if not SAFE_CLASS_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains invalid class {val!r}")
        elif raw_k == "d":
            if not SAFE_PATH_D_RE.fullmatch(val):
                raise ValueError("hero.mark contains unsupported characters in SVG path data")
        elif raw_k == "values" and name == "animate" and anim_attr == "d":
            frames = [frame.strip() for frame in val.split(";") if frame.strip()]
            if not frames or any(not SAFE_PATH_D_RE.fullmatch(frame) for frame in frames):
                raise ValueError("hero.mark <animate> values contain unsupported SVG path data")
        elif raw_k == "transform":
            if not SAFE_TRANSFORM_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains unsupported SVG transform {val!r}")
        elif raw_k in ("fill", "stroke", "clip-path", "mask", "filter"):
            m = URL_REF_RE.fullmatch(val)
            if m:
                val = f"url(#{id_prefix}{m.group(1)})"
            elif not SAFE_ATTR_VAL_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains unsupported {raw_k} value {val!r}")
        else:
            if not SAFE_ATTR_VAL_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains unsupported {raw_k} value {val!r}")
        attrs.append(f'{raw_k}="{esc(val)}"')

    attr_str = (" " + " ".join(attrs)) if attrs else ""
    children = [
        rendered
        for child in elem
        if (rendered := _sanitize_artwork_element(child, id_prefix, indent + 2))
    ]
    if children:
        inner = "\n".join(children)
        return f"{pad}<{name}{attr_str}>\n{inner}\n{pad}</{name}>"
    return f"{pad}<{name}{attr_str}/>"


def load_mark_artwork(mark: dict[str, Any], base_dir: Path | None = None, id_prefix: str = "mfm-") -> tuple[str, str]:
    """Load and sanitize multi-color static vector artwork from an SVG file."""
    svg_file = mark.get("svg_file")
    if not svg_file:
        raise ValueError("hero.mark with preserve_colors=true requires 'svg_file'")
    src = Path(svg_file)
    if not src.is_absolute() and base_dir is not None:
        src = (base_dir / src).resolve()
    if not src.is_file():
        raise ValueError(f"hero.mark.svg_file not found: {src}")
    raw_svg = src.read_text(encoding="utf-8")
    validate_svg(raw_svg, str(src))
    root = ET.fromstring(raw_svg)
    view_box = mark.get("view_box") or root.attrib.get("viewBox")
    if not view_box or not SAFE_VIEWBOX_RE.fullmatch(str(view_box)):
        raise ValueError(f"hero.mark requires a valid 4-number view_box, got {view_box!r}")
    parts = [
        rendered
        for child in root
        if (rendered := _sanitize_artwork_element(child, id_prefix, indent=8))
    ]
    if not parts:
        raise ValueError("hero.mark.svg_file contains no renderable SVG artwork")
    return str(view_box).strip(), "\n".join(parts)


def load_mark_geometry(mark: dict[str, Any], base_dir: Path | None = None) -> tuple[str, list[tuple[str, str | None]]]:
    """Resolve and sanitize vector path geometry for a hero brand mark."""
    view_box = mark.get("view_box")
    paths: list[tuple[str, str | None]] = []

    svg_file = mark.get("svg_file")
    if svg_file:
        src = Path(svg_file)
        if not src.is_absolute() and base_dir is not None:
            src = (base_dir / src).resolve()
        if not src.is_file():
            raise ValueError(f"hero.mark.svg_file not found: {src}")
        raw_svg = src.read_text(encoding="utf-8")
        validate_svg(raw_svg, str(src))
        root = ET.fromstring(raw_svg)
        if not view_box:
            view_box = root.attrib.get("viewBox")
        _collect_visible_paths(root, paths)
    else:
        raw_paths = mark.get("paths")
        if raw_paths is None and "path" in mark:
            raw_paths = [mark["path"]]
        if isinstance(raw_paths, str):
            raw_paths = [raw_paths]
        for entry in raw_paths or []:
            if isinstance(entry, dict):
                d_attr = str(entry.get("d", "")).strip()
                rule = entry.get("fill_rule")
            else:
                d_attr = str(entry).strip()
                rule = mark.get("fill_rule")
            if d_attr:
                paths.append((d_attr, rule))

    if not view_box or not SAFE_VIEWBOX_RE.fullmatch(str(view_box)):
        raise ValueError(f"hero.mark requires a valid 4-number view_box, got {view_box!r}")
    if not paths:
        raise ValueError("hero.mark requires at least one SVG path via 'path', 'paths', or 'svg_file'")

    sanitized: list[tuple[str, str | None]] = []
    default_rule = mark.get("fill_rule")
    for d_attr, rule in paths:
        if not SAFE_PATH_D_RE.fullmatch(d_attr):
            raise ValueError("hero.mark contains unsupported characters in SVG path data")
        final_rule = rule or default_rule
        if final_rule is not None and final_rule not in ("evenodd", "nonzero"):
            raise ValueError(f"hero.mark fill_rule must be 'evenodd' or 'nonzero', got {final_rule!r}")
        sanitized.append((d_attr, final_rule))

    return str(view_box).strip(), sanitized


def render_hero(
    hero: dict[str, Any],
    p: dict[str, str],
    base_dir: Path | None = None,
    auto_wrap: bool = False,
) -> str:
    for field in ("wordmark", "eyebrow"):
        val = hero.get(field)
        if val is not None and not isinstance(val, str):
            raise ValueError(f"hero.{field} must be a string")
        if _has_control_char(val):
            raise ValueError(f"hero.{field} contains XML-illegal control characters")
    eyebrow_raw = _single_line_opt(hero.get("eyebrow"))
    wordmark_raw = _single_line_opt(hero.get("wordmark"))
    eyebrow = esc(eyebrow_raw)
    wordmark = esc(wordmark_raw)
    mark = hero.get("mark")
    schematic = hero.get("schematic")
    hero_wrap = bool(hero.get("auto_wrap", auto_wrap))
    left_max_w = (516 if schematic else 824) - 36
    has_mark = bool(mark)
    has_wordmark = bool(wordmark_raw)
    has_lockup = has_mark or has_wordmark
    headline_size = 29 if has_lockup else 30

    headlines = resolve_lines(
        hero.get("headline", []),
        left_max_w,
        2,
        headline_size,
        family="serif",
        bold=True,
        auto_wrap=hero_wrap,
    )
    subtitles = resolve_lines(
        hero.get("subtitle", []),
        left_max_w,
        2,
        13.5,
        family="sans",
        auto_wrap=hero_wrap,
    )
    chips: list[dict[str, Any]] = hero.get("chips", [])
    headline_accent = hero.get("headline_second_accent")

    height = 238 if has_lockup else 220

    mark_defs = ""
    header_svg = ""
    if has_mark:
        tile_from = color_of(p, mark.get("tile_from"), "border_light")
        tile_to = color_of(p, mark.get("tile_to"), "subcard")
        tile_border = color_of(p, mark.get("tile_border"), "border_light")
        tile_sheen = mark.get("tile_sheen")
        sheen_dur = str(mark.get("tile_sheen_dur", "7.5s"))
        if not re.fullmatch(r"\d+(?:\.\d+)?s", sheen_dur):
            raise ValueError(f"hero.mark.tile_sheen_dur must be seconds like '7.5s', got {sheen_dur!r}")
        full_bleed = bool(mark.get("full_bleed"))
        mark_defs = (
            f'    <linearGradient id="markTile" x1="0" y1="0" x2="1" y2="1">\n'
            f'      <stop offset="0%" stop-color="{tile_from}"/>\n'
            f'      <stop offset="100%" stop-color="{tile_to}"/>\n'
            f"    </linearGradient>\n"
            f'    <clipPath id="markTileClip">\n'
            f'      <rect x="36" y="22" width="40" height="42" rx="10"/>\n'
            f"    </clipPath>\n"
        )
        sheen_svg = ""
        if tile_sheen:
            sheen_color = color_of(p, tile_sheen if isinstance(tile_sheen, str) else None, "fg")
            mark_defs += (
                f'    <linearGradient id="markSheen" x1="0" y1="0" x2="1" y2="1">\n'
                f'      <stop offset="0%" stop-color="{sheen_color}" stop-opacity="0"/>\n'
                f'      <stop offset="50%" stop-color="{sheen_color}" stop-opacity="1"/>\n'
                f'      <stop offset="100%" stop-color="{sheen_color}" stop-opacity="0"/>\n'
                f"    </linearGradient>\n"
                f"    <style>\n"
                f"      @keyframes mfTileSheen {{ 0%, 26% {{ transform: translateX(-46px); opacity: 0; }} 48% {{ opacity: 0.22; }} 72%, 100% {{ transform: translateX(52px); opacity: 0; }} }}\n"
                f"      .mf-tile-sheen {{ opacity: 0; animation: mfTileSheen {sheen_dur} ease-in-out infinite; }}\n"
                f"      @media (prefers-reduced-motion: reduce) {{ .mf-tile-sheen {{ animation: none !important; opacity: 0 !important; }} }}\n"
                f"    </style>\n"
            )
            sheen_svg = (
                '      <rect class="mf-tile-sheen" x="30" y="20" width="22" height="46" '
                'transform="skewX(-18)" fill="url(#markSheen)"/>\n'
            )

        if mark.get("preserve_colors"):
            view_box, inner_svg = load_mark_artwork(mark, base_dir=base_dir)
            if full_bleed:
                ix, iy, iw, ih = 36, 22, 40, 42
            else:
                ix, iy, iw, ih = 39, 25, 34, 36
            tile_svg = (
                f'    <g clip-path="url(#markTileClip)">\n'
                f'      <rect x="36" y="22" width="40" height="42" rx="10" fill="url(#markTile)"/>\n'
                f"{sheen_svg}"
                f'      <svg x="{ix}" y="{iy}" width="{iw}" height="{ih}" viewBox="{esc(view_box)}" '
                f'preserveAspectRatio="xMidYMid meet">\n'
                f"{inner_svg}\n"
                f"      </svg>\n"
                f"    </g>\n"
                f'    <rect x="36.5" y="22.5" width="39" height="41" rx="9.5" '
                f'stroke="{tile_border}" stroke-opacity="0.85" stroke-width="1"/>\n'
            )
        else:
            view_box, mark_paths = load_mark_geometry(mark, base_dir=base_dir)
            mark_fill = color_of(p, mark.get("fill"), "fg")
            path_tags = "\n".join(
                f'        <path fill="{mark_fill}"'
                + (f' fill-rule="{rule}"' if rule else "")
                + f' d="{d_attr}"/>'
                for d_attr, rule in mark_paths
            )
            tile_svg = (
                f'    <g clip-path="url(#markTileClip)">\n'
                f'      <rect x="36" y="22" width="40" height="42" rx="10" fill="url(#markTile)"/>\n'
                f"{sheen_svg}"
                f'      <svg x="41" y="27" width="30" height="32" viewBox="{esc(view_box)}" '
                f'preserveAspectRatio="xMidYMid meet">\n'
                f"{path_tags}\n"
                f"      </svg>\n"
                f"    </g>\n"
                f'    <rect x="36.5" y="22.5" width="39" height="41" rx="9.5" '
                f'stroke="{tile_border}" stroke-opacity="0.85" stroke-width="1"/>\n'
            )
        if wordmark:
            lockup_text = (
                f'    <text x="86" y="40" fill="{p["fg"]}" font-family="{MONO}" '
                f'font-size="16" font-weight="700" letter-spacing="0.4">{wordmark}</text>\n'
                f'    <text x="86" y="57" fill="{p["cyan"]}" font-family="{MONO}" '
                f'font-size="10.5" font-weight="600" letter-spacing="1.4">{eyebrow}</text>'
            )
        else:
            lockup_text = (
                f'    <text x="86" y="47" fill="{p["cyan"]}" font-family="{MONO}" '
                f'font-size="11" font-weight="600" letter-spacing="1.5">{eyebrow}</text>'
            )
        header_svg = tile_svg + lockup_text
        headline_y0 = 98
        headline_step = 33
        headline_size = 29
        sub_start_y = 159 if len(headlines) >= 2 else 128
        chips_y = 196 if len(headlines) >= 2 else 174
        schematic_y = 38
    elif has_wordmark:
        bar_fill = color_of(p, headline_accent, "cyan")
        if eyebrow:
            header_svg = (
                f'    <rect x="36" y="22" width="3.5" height="38" rx="1.75" fill="{bar_fill}"/>\n'
                f'    <text x="49" y="42" fill="{p["fg"]}" font-family="{SANS}" '
                f'font-size="22" font-weight="700" letter-spacing="-0.3">{wordmark}</text>\n'
                f'    <text x="49" y="58" fill="{p["cyan"]}" font-family="{MONO}" '
                f'font-size="10.5" font-weight="600" letter-spacing="1.3">{eyebrow}</text>'
            )
        else:
            header_svg = (
                f'    <rect x="36" y="26" width="3.5" height="26" rx="1.75" fill="{bar_fill}"/>\n'
                f'    <text x="49" y="47" fill="{p["fg"]}" font-family="{SANS}" '
                f'font-size="24" font-weight="700" letter-spacing="-0.3">{wordmark}</text>'
            )
        headline_y0 = 98
        headline_step = 33
        headline_size = 29
        sub_start_y = 159 if len(headlines) >= 2 else 128
        chips_y = 196 if len(headlines) >= 2 else 174
        schematic_y = 38
    else:
        header_svg = (
            f'    <text x="36" y="42" fill="{p["cyan"]}" font-family="{MONO}" '
            f'font-size="11" font-weight="600" letter-spacing="1.5">{eyebrow}</text>'
        )
        headline_y0 = 84
        headline_step = 34
        headline_size = 30
        sub_start_y = 148 if len(headlines) >= 2 else 118
        chips_y = 182
        schematic_y = 30

    headline_svg: list[str] = []
    for idx, line in enumerate(headlines[:2]):
        y = headline_y0 + idx * headline_step
        fill = color_of(p, headline_accent) if (idx == 1 and headline_accent) else p["fg"]
        headline_svg.append(
            f'    <text x="36" y="{y}" fill="{fill}" font-family="{SERIF}" '
            f'font-size="{headline_size}" font-weight="700">{esc(line)}</text>'
        )

    subtitle_svg = [
        f'    <text x="36" y="{sub_start_y + idx * 19}" fill="{p["muted"]}" '
        f'font-family="{SANS}" font-size="13.5">{esc(line)}</text>'
        for idx, line in enumerate(subtitles[:2])
    ]

    chip_svg: list[str] = []
    cx = 0
    for chip in chips[:4]:
        label = str(chip["label"])
        dot = color_of(p, chip.get("accent"), "cyan")
        w = chip_width(chip)
        chip_svg.append(
            f'      <rect x="{cx}" y="0" width="{w}" height="24" rx="12" '
            f'fill="{p["chip"]}" stroke="{p["border"]}"/>\n'
            f'      <circle cx="{cx + 14}" cy="12" r="3.5" fill="{dot}"/>\n'
            f'      <text x="{cx + 25}" y="16" fill="{p["fg"]}" font-family="{SANS}" '
            f'font-size="11.5" font-weight="500">{esc(label)}</text>'
        )
        cx += w + 10

    schematic_svg = ""
    if schematic:
        s_title = esc(schematic.get("title", "ARCHITECTURE"))
        left = schematic.get("left", {"title": "INPUT", "sub": "parsed"})
        center = schematic.get("center", {"title": "CORE", "sub1": "policy", "sub2": "gate"})
        right = schematic.get("right", {"title": "OUT", "sub": "verified"})
        status = esc(schematic.get("status", "status: nominal"))
        status_color = color_of(p, schematic.get("status_accent"), "teal")
        status_pulse = bool(schematic.get("status_pulse"))
        status_ring_svg = ""
        if status_pulse:
            mark_defs += (
                "    <style>\n"
                "      @keyframes mfStatusRing { 0%, 100% { transform: scale(1); opacity: 0.55; } 50% { transform: scale(2.0); opacity: 0; } }\n"
                "      .mf-status-ring { transform-box: fill-box; transform-origin: center; animation: mfStatusRing 3.8s ease-out infinite; }\n"
                "      @media (prefers-reduced-motion: reduce) { .mf-status-ring { animation: none !important; opacity: 0 !important; } }\n"
                "    </style>\n"
            )
            status_ring_svg = (
                f'      <circle class="mf-status-ring" cx="30" cy="133" r="3.2" fill="none" stroke="{status_color}" stroke-width="1.2"/>\n'
            )
        schematic_svg = f"""
    <g transform="translate(528, {schematic_y})">
      <rect x="0" y="0" width="296" height="162" rx="12" fill="{p['card']}" fill-opacity="0.92" stroke="{p['border']}"/>
      <text x="16" y="24" fill="{p['dim']}" font-family="{MONO}" font-size="10" letter-spacing="1.2">{s_title}</text>
      <line x1="16" y1="34" x2="280" y2="34" stroke="{p['border']}" stroke-width="1"/>

      <rect x="16" y="54" width="76" height="44" rx="8" fill="{p['subcard']}" stroke="{p['border_light']}"/>
      <text x="54" y="73" text-anchor="middle" fill="{p['cyan']}" font-family="{MONO}" font-size="10.5" font-weight="600">{esc(left.get('title', ''))}</text>
      <text x="54" y="88" text-anchor="middle" fill="{p['muted']}" font-family="{SANS}" font-size="10">{esc(left.get('sub', ''))}</text>

      <line x1="92" y1="76" x2="112" y2="76" stroke="{p['cyan']}" stroke-width="1.5"/>
      <polygon points="112,72 119,76 112,80" fill="{p['cyan']}"/>

      <rect x="120" y="46" width="80" height="60" rx="8" fill="{p['subcard']}" stroke="url(#spec)" stroke-width="1.5"/>
      <text x="160" y="70" text-anchor="middle" fill="{p['fg']}" font-family="{MONO}" font-size="10.5" font-weight="700">{esc(center.get('title', ''))}</text>
      <text x="160" y="85" text-anchor="middle" fill="{p['blue']}" font-family="{SANS}" font-size="10">{esc(center.get('sub1', ''))}</text>
      <text x="160" y="97" text-anchor="middle" fill="{p['violet']}" font-family="{SANS}" font-size="10">{esc(center.get('sub2', ''))}</text>

      <line x1="200" y1="76" x2="218" y2="76" stroke="{p['violet']}" stroke-width="1.5"/>
      <polygon points="218,72 225,76 218,80" fill="{p['violet']}"/>

      <rect x="226" y="54" width="54" height="44" rx="8" fill="{p['subcard']}" stroke="{p['border_light']}"/>
      <text x="253" y="73" text-anchor="middle" fill="{p['teal']}" font-family="{MONO}" font-size="10" font-weight="600">{esc(right.get('title', ''))}</text>
      <text x="253" y="88" text-anchor="middle" fill="{p['muted']}" font-family="{SANS}" font-size="10">{esc(right.get('sub', ''))}</text>

      <rect x="16" y="120" width="264" height="26" rx="6" fill="{p['bg']}" stroke="{p['border']}"/>
{status_ring_svg}      <circle cx="30" cy="133" r="3" fill="{status_color}"/>
      <text x="41" y="137" fill="{p['muted']}" font-family="{MONO}" font-size="10">{status}</text>
    </g>"""

    dots_layer = (
        f'    <rect x="490" y="0" width="370" height="{height}" fill="url(#dots)"/>\n'
        if schematic
        else ""
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <linearGradient id="spec" x1="0" y1="0" x2="860" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{p['cyan']}"/>
      <stop offset="50%" stop-color="{p['blue']}"/>
      <stop offset="100%" stop-color="{p['violet']}"/>
    </linearGradient>
    <radialGradient id="glow" cx="82%" cy="35%" r="50%">
      <stop offset="0%" stop-color="{p['blue']}" stop-opacity="0.20"/>
      <stop offset="55%" stop-color="{p['violet']}" stop-opacity="0.07"/>
      <stop offset="100%" stop-color="{p['bg']}" stop-opacity="0"/>
    </radialGradient>
{mark_defs}    <pattern id="dots" width="20" height="20" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="{p['border']}" fill-opacity="0.45"/>
    </pattern>
    <clipPath id="heroClip">
      <rect width="860" height="{height}" rx="14"/>
    </clipPath>
  </defs>

  <g clip-path="url(#heroClip)">
    <rect width="860" height="{height}" fill="{p['bg']}"/>
    <rect width="860" height="{height}" fill="url(#glow)"/>
{dots_layer}    <rect x="0" y="0" width="860" height="3" fill="url(#spec)"/>

{header_svg}
{chr(10).join(headline_svg)}
{chr(10).join(subtitle_svg)}

    <g transform="translate(36, {chips_y})">
{chr(10).join(chip_svg)}
    </g>{schematic_svg}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="14" stroke="{p['border']}"/>
</svg>
"""


def render_nav_pill(item: dict[str, Any], p: dict[str, str]) -> str:
    label = str(item["label"])
    dot = color_of(p, item.get("accent"), "cyan")
    w = nav_pill_width(item)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="28" viewBox="0 0 {w} 28" fill="none">
  <rect x="0.5" y="0.5" width="{w - 1}" height="27" rx="8" fill="{p['card']}" stroke="{p['border']}"/>
  <circle cx="15" cy="14" r="3.5" fill="{dot}"/>
  <text x="26" y="18" fill="{p['fg']}" font-family="{SANS}" font-size="12" font-weight="500">{esc(label)}</text>
</svg>
"""


def render_feature(
    feature: dict[str, Any],
    p: dict[str, str],
    auto_wrap: bool = False,
) -> str:
    eyebrow = esc(feature.get("eyebrow", ""))
    cta_raw = str(feature.get("cta", "OPEN ↗"))
    cta = esc(cta_raw)
    title = esc(feature.get("title", ""))
    lead = esc(feature.get("lead", ""))
    lead_emphasis = esc(feature.get("lead_emphasis", ""))
    feat_wrap = bool(feature.get("auto_wrap", auto_wrap))
    pillars: list[dict[str, Any]] = feature.get("pillars", [])[:4]
    if not pillars:
        raise ValueError("feature block requires 1 to 4 pillars")

    n = len(pillars)
    gap = 12
    total_w = 804
    card_w = (total_w - gap * (n - 1)) // n
    inner_w = card_w - 28
    default_accents = ["cyan", "coral", "blue", "violet"]

    pillar_blocks: list[str] = []
    for idx, pillar in enumerate(pillars):
        x = 28 + idx * (card_w + gap)
        accent = color_of(p, pillar.get("accent"), default_accents[idx % len(default_accents)])
        p_label = esc(pillar.get("label", f"0{idx + 1}"))
        p_lines = resolve_lines(
            pillar.get("lines", []),
            inner_w,
            3,
            12.0,
            family="sans",
            auto_wrap=feat_wrap,
        )
        lines_svg = "\n".join(
            f'      <text x="14" y="{47 + li * 16}" fill="{p["muted"]}" '
            f'font-family="{SANS}" font-size="12">{esc(line)}</text>'
            for li, line in enumerate(p_lines)
        )
        pillar_blocks.append(
            f"""    <g transform="translate({x}, 128)">
      <rect width="{card_w}" height="94" rx="10" fill="{p['subcard']}" stroke="{p['border']}"/>
      <rect x="1" y="1" width="{card_w - 2}" height="3" rx="1.5" fill="{accent}"/>
      <text x="14" y="25" fill="{accent}" font-family="{MONO}" font-size="10" font-weight="600">{p_label}</text>
{lines_svg}
    </g>"""
        )

    cta_w = feature_cta_width(cta_raw)
    cta_x = 832 - cta_w
    cta_cx = cta_x + cta_w // 2

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="244" viewBox="0 0 860 244" fill="none">
  <defs>
    <linearGradient id="leftBar" x1="0" y1="0" x2="0" y2="244" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{p['cyan']}"/>
      <stop offset="50%" stop-color="{p['blue']}"/>
      <stop offset="100%" stop-color="{p['violet']}"/>
    </linearGradient>
    <clipPath id="featureClip">
      <rect width="860" height="244" rx="14"/>
    </clipPath>
  </defs>

  <g clip-path="url(#featureClip)">
    <rect width="860" height="244" fill="{p['card']}"/>
    <rect x="0" y="0" width="4" height="244" fill="url(#leftBar)"/>

    <text x="28" y="34" fill="{p['cyan']}" font-family="{MONO}" font-size="10.5" font-weight="600" letter-spacing="1.4">{eyebrow}</text>

    <rect x="{cta_x}" y="16" width="{cta_w}" height="26" rx="13" fill="{p['subcard']}" stroke="{p['border_light']}"/>
    <text x="{cta_cx}" y="33" text-anchor="middle" fill="{p['cyan']}" font-family="{MONO}" font-size="10.5" font-weight="600">{cta}</text>

    <text x="28" y="66" fill="{p['fg']}" font-family="{SERIF}" font-size="20.5" font-weight="700">{title}</text>
    <text x="28" y="92" fill="{p['muted']}" font-family="{SANS}" font-size="13">{lead}</text>
    <text x="28" y="110" fill="{p['fg']}" font-family="{SANS}" font-size="13" font-weight="500">{lead_emphasis}</text>

{chr(10).join(pillar_blocks)}
  </g>
  <rect x="0.5" y="0.5" width="859" height="243" rx="14" stroke="{p['border']}"/>
</svg>
"""


def render_card(
    card: dict[str, Any],
    p: dict[str, str],
    auto_wrap: bool = False,
) -> str:
    accent = color_of(p, card.get("accent"), "cyan")
    eyebrow = esc(card.get("eyebrow", ""))
    title = esc(card.get("title", ""))
    card_wrap = bool(card.get("auto_wrap", auto_wrap))
    lines = resolve_lines(
        card.get("lines", []),
        378,
        2,
        12.5,
        family="sans",
        auto_wrap=card_wrap,
    )
    footer = esc(card.get("footer", ""))

    body_svg = "\n".join(
        f'  <text x="22" y="{80 + idx * 18}" fill="{p["muted"]}" '
        f'font-family="{SANS}" font-size="12.5">{esc(line)}</text>'
        for idx, line in enumerate(lines)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="422" height="158" viewBox="0 0 422 158" fill="none">
  <rect x="0.5" y="0.5" width="421" height="157" rx="12" fill="{p['card']}" stroke="{p['border']}"/>
  <circle cx="27" cy="26" r="4" fill="{accent}"/>
  <text x="39" y="30" fill="{accent}" font-family="{MONO}" font-size="10" font-weight="600" letter-spacing="1.2">{eyebrow}</text>
  <text x="398" y="31" text-anchor="end" fill="{p['dim']}" font-family="{MONO}" font-size="13">↗</text>

  <text x="22" y="57" fill="{p['fg']}" font-family="{SERIF}" font-size="19" font-weight="700">{title}</text>
{body_svg}

  <line x1="22" y1="126" x2="400" y2="126" stroke="{p['border']}" stroke-width="1"/>
  <text x="22" y="144" fill="{p['dim']}" font-family="{MONO}" font-size="10.5">{footer}</text>
</svg>
"""


def render_stats_boxed(stats: dict[str, Any], p: dict[str, str]) -> str:
    if not isinstance(stats, dict):
        raise ValueError("stats must be an object")
    if _has_control_char(stats.get("eyebrow")):
        raise ValueError("stats.eyebrow contains XML-illegal control characters")
    raw_items = stats.get("items")
    if not isinstance(raw_items, list) or len(raw_items) < 2 or len(raw_items) > 5:
        count = len(raw_items) if isinstance(raw_items, list) else type(raw_items).__name__
        raise ValueError(f"stats module requires 2 to 5 items, got {count}")
    if not all(isinstance(it, dict) for it in raw_items):
        raise ValueError("stats.items must contain objects")
    items: list[dict[str, Any]] = list(raw_items)

    eyebrow_raw = _opt_str(stats.get("eyebrow"))
    has_eyebrow = bool(eyebrow_raw)
    height = 128 if has_eyebrow else 104
    tile_y = 38 if has_eyebrow else 14

    n = len(items)
    gap = 12
    card_w = (804 - gap * (n - 1)) // n
    row_w = n * card_w + gap * (n - 1)
    x0 = 28 + (804 - row_w) // 2
    default_accents = ["cyan", "teal", "blue", "violet", "amber"]

    tile_blocks: list[str] = []
    for idx, item in enumerate(items):
        for field in ("label", "value", "detail"):
            if _has_control_char(item.get(field)):
                raise ValueError(f"stats.items[{idx}].{field} contains XML-illegal control characters")
        x = x0 + idx * (card_w + gap)
        accent = color_of(p, item.get("accent"), default_accents[idx % len(default_accents)])
        label_raw = _opt_str(item.get("label"))
        value_raw = _opt_str(item.get("value"))
        if not label_raw:
            raise ValueError(f"stats.items[{idx}].label is required")
        if not value_raw:
            raise ValueError(f"stats.items[{idx}].value is required")
        label = esc(label_raw)
        value = esc(value_raw)
        detail_raw = _opt_str(item.get("detail"))
        if detail_raw:
            val_svg = (
                f'      <text x="14" y="48" fill="{p["fg"]}" font-family="{SERIF}" '
                f'font-size="22" font-weight="700">{value}</text>\n'
                f'      <text x="14" y="65" fill="{p["muted"]}" font-family="{SANS}" '
                f'font-size="11">{esc(detail_raw)}</text>'
            )
        else:
            val_svg = (
                f'      <text x="14" y="54" fill="{p["fg"]}" font-family="{SERIF}" '
                f'font-size="24" font-weight="700">{value}</text>'
            )
        tile_blocks.append(
            f"""    <g transform="translate({x}, {tile_y})">
      <g clip-path="url(#statsTileClip)">
        <rect width="{card_w}" height="76" fill="{p['subcard']}"/>
        <rect x="0" y="0" width="{card_w}" height="3" fill="{accent}"/>
      </g>
      <rect x="0.5" y="0.5" width="{card_w - 1}" height="75" rx="9.5" stroke="{p['border']}"/>
      <text x="14" y="21" fill="{accent}" font-family="{MONO}" font-size="10" font-weight="600" letter-spacing="0.9">{label}</text>
{val_svg}
    </g>"""
        )

    eyebrow_svg = (
        f'    <text x="28" y="27" fill="{p["cyan"]}" font-family="{MONO}" '
        f'font-size="10" font-weight="600" letter-spacing="1.4">{esc(eyebrow_raw)}</text>\n'
        if has_eyebrow
        else ""
    )
    tiles_joined = "\n".join(tile_blocks)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <linearGradient id="statsSpec" x1="0" y1="0" x2="860" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{p['cyan']}"/>
      <stop offset="50%" stop-color="{p['blue']}"/>
      <stop offset="100%" stop-color="{p['violet']}"/>
    </linearGradient>
    <clipPath id="statsClip">
      <rect width="860" height="{height}" rx="14"/>
    </clipPath>
    <clipPath id="statsTileClip">
      <rect width="{card_w}" height="76" rx="10"/>
    </clipPath>
  </defs>

  <g clip-path="url(#statsClip)">
    <rect width="860" height="{height}" fill="{p['card']}"/>
    <rect x="0" y="0" width="860" height="3" fill="url(#statsSpec)"/>
{eyebrow_svg}{tiles_joined}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="14" stroke="{p['border']}"/>
</svg>
"""


def render_stats(
    stats: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render an SVG stats strip (monograph, ticker, tiles, or legacy boxed)."""
    if not isinstance(stats, dict):
        raise ValueError("stats must be an object")
    variant = resolve_variant("stats", stats)
    effective_surface = resolve_surface(stats, default_surface=surface, field="stats.surface")
    if variant in ("monograph", "ticker", "tiles"):
        return render_stats_svg(
            stats,
            p,
            sans=SANS,
            serif=SERIF,
            mono=MONO,
            color_fn=color_of,
            esc_fn=esc,
            surface=effective_surface,
        )
    if variant == "boxed":
        return render_stats_boxed(stats, p)
    raise ValueError(f"render_stats supports SVG variants only, resolved {variant!r}")


def _has_control_char(val: Any) -> bool:
    return isinstance(val, str) and bool(re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]", val))


def render_section_boxed(section: dict[str, Any], p: dict[str, str]) -> str:
    if not isinstance(section, dict):
        raise ValueError("section must be an object")
    level = resolve_section_level(section)
    for field in ("title", "index", "eyebrow", "meta"):
        if _has_control_char(section.get(field)):
            raise ValueError(f"section.{field} contains XML-illegal control characters")
    title_raw = _opt_str(section.get("title"))
    if not title_raw:
        raise ValueError("section module requires a non-empty 'title'")
    accent = color_of(p, section.get("accent"), "cyan")
    index_raw = _opt_str(section.get("index"))
    eyebrow_raw = _opt_str(section.get("eyebrow"))
    meta_raw = _opt_str(section.get("meta"))

    if level == 1:
        height, bar_w, badge_y, badge_ty = 70, 5, 22, 39
        eyebrow_y, title_ey_y, title_ey_sz = 24, 52, "21"
        title_plain_y, title_plain_sz = 43, "24"
    elif level == 3:
        height, bar_w, badge_y, badge_ty = 52, 3, 13, 30
        eyebrow_y, title_ey_y, title_ey_sz = 20, 39, "15"
        title_plain_y, title_plain_sz = 32, "16.5"
    else:
        height, bar_w, badge_y, badge_ty = 62, 4, 18, 35
        eyebrow_y, title_ey_y, title_ey_sz = 23, 46, "18"
        title_plain_y, title_plain_sz = 38, "20"

    index_svg = ""
    if index_raw:
        index_svg = (
            f'    <rect x="20" y="{badge_y}" width="34" height="26" rx="8" fill="{p["subcard"]}" '
            f'stroke="{p["border_light"]}"/>\n'
            f'    <text x="37" y="{badge_ty}" text-anchor="middle" fill="{accent}" font-family="{MONO}" '
            f'font-size="11" font-weight="700">{esc(index_raw)}</text>\n'
        )
        title_x = 68
    else:
        title_x = 24

    if eyebrow_raw:
        heading_svg = (
            f'    <text x="{title_x}" y="{eyebrow_y}" fill="{accent}" font-family="{MONO}" '
            f'font-size="10" font-weight="600" letter-spacing="1.3">{esc(eyebrow_raw)}</text>\n'
            f'    <text x="{title_x}" y="{title_ey_y}" fill="{p["fg"]}" font-family="{SERIF}" '
            f'font-size="{title_ey_sz}" font-weight="700">{esc(title_raw)}</text>'
        )
    else:
        heading_svg = (
            f'    <text x="{title_x}" y="{title_plain_y}" fill="{p["fg"]}" font-family="{SERIF}" '
            f'font-size="{title_plain_sz}" font-weight="700">{esc(title_raw)}</text>'
        )

    meta_svg = ""
    if meta_raw:
        meta_w = section_meta_width(meta_raw)
        meta_x = 836 - meta_w
        meta_cx = meta_x + meta_w // 2
        meta_svg = (
            f'\n    <rect x="{meta_x}" y="{badge_y}" width="{meta_w}" height="26" rx="13" '
            f'fill="{p["subcard"]}" stroke="{p["border"]}"/>\n'
            f'    <text x="{meta_cx}" y="{badge_ty}" text-anchor="middle" fill="{p["muted"]}" '
            f'font-family="{MONO}" font-size="10.5">{esc(meta_raw)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <clipPath id="secClip">
      <rect width="860" height="{height}" rx="12"/>
    </clipPath>
  </defs>

  <g clip-path="url(#secClip)">
    <rect width="860" height="{height}" fill="{p['card']}"/>
    <rect x="0" y="0" width="{bar_w}" height="{height}" fill="{accent}"/>
{index_svg}{heading_svg}{meta_svg}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="12" stroke="{p['border']}"/>
</svg>
"""


def render_section(
    section: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render an SVG section divider (monograph, ledger, strip, or legacy boxed)."""
    if not isinstance(section, dict):
        raise ValueError("section must be an object")
    variant = resolve_variant("section", section)
    effective_surface = resolve_surface(section, default_surface=surface, field="section.surface")
    if variant in ("monograph", "ledger", "strip"):
        return render_section_svg(
            section,
            p,
            sans=SANS,
            serif=SERIF,
            mono=MONO,
            measure_fn=measure_text_px,
            color_fn=color_of,
            esc_fn=esc,
            surface=effective_surface,
        )
    if variant == "boxed":
        return render_section_boxed(section, p)
    raise ValueError(f"render_section supports SVG variants only, resolved {variant!r}")


def render_diagram_boxed(diagram: dict[str, Any], p: dict[str, str]) -> str:
    raw_nodes = diagram.get("nodes")
    if not isinstance(raw_nodes, list) or len(raw_nodes) < 2 or len(raw_nodes) > 5 or not all(isinstance(n, dict) for n in raw_nodes):
        count = len(raw_nodes) if isinstance(raw_nodes, list) else type(raw_nodes).__name__
        raise ValueError(f"diagram module requires 2 to 5 node objects, got {count}")
    nodes: list[dict[str, Any]] = list(raw_nodes)

    title_val = diagram.get("title")
    title_raw = "ARCHITECTURE" if title_val is None else str(title_val).strip()
    caption_raw = _opt_str(diagram.get("caption"))
    status_raw = _opt_str(diagram.get("status"))
    has_status = bool(status_raw)
    height = 206 if has_status else 166

    n = len(nodes)
    arrow_gap = diagram_arrow_gap(nodes)
    node_w = (804 - arrow_gap * (n - 1)) // n
    row_w = n * node_w + arrow_gap * (n - 1)
    x0 = 28 + (804 - row_w) // 2
    default_accents = ["cyan", "blue", "violet", "teal", "amber"]

    elements: list[str] = []
    for idx, node in enumerate(nodes):
        x = x0 + idx * (node_w + arrow_gap)
        cx = x + node_w / 2
        accent = color_of(p, node.get("accent"), default_accents[idx % len(default_accents)])
        highlight = bool(node.get("highlight", False))
        ntitle_raw = _opt_str(node.get("title"))
        if not ntitle_raw:
            raise ValueError(f"diagram.nodes[{idx}].title is required")
        ntitle = esc(ntitle_raw)

        sub1_raw = _opt_str(node.get("sub1"))
        sub2_raw = _opt_str(node.get("sub2"))
        sub_raw = _opt_str(node.get("sub"))
        if sub1_raw or sub2_raw:
            subs = [s for s in (sub1_raw, sub2_raw) if s]
        elif sub_raw:
            subs = [sub_raw]
        else:
            subs = []

        if highlight:
            box_svg = (
                f'    <rect x="{x}" y="54" width="{node_w}" height="92" rx="10" '
                f'fill="{p["card"]}" stroke="url(#diagSpec)" stroke-width="1.5"/>\n'
                f'    <rect x="{x + 12}" y="60" width="{node_w - 24}" height="2" rx="1" '
                f'fill="url(#diagSpec)" opacity="0.75"/>'
            )
            title_fill = p["fg"]
        else:
            box_svg = (
                f'    <g transform="translate({x}, 58)">\n'
                f'      <g clip-path="url(#diagNodeClip)">\n'
                f'        <rect width="{node_w}" height="84" fill="{p["subcard"]}"/>\n'
                f'        <rect x="0" y="0" width="{node_w}" height="3" fill="{accent}"/>\n'
                f'      </g>\n'
                f'      <rect x="0.5" y="0.5" width="{node_w - 1}" height="83" rx="9.5" stroke="{p["border_light"]}"/>\n'
                f'    </g>'
            )
            title_fill = accent

        if len(subs) == 0:
            text_svg = (
                f'    <text x="{cx:.1f}" y="104" text-anchor="middle" fill="{title_fill}" '
                f'font-family="{MONO}" font-size="11.5" font-weight="700">{ntitle}</text>'
            )
        elif len(subs) == 1:
            text_svg = (
                f'    <text x="{cx:.1f}" y="95" text-anchor="middle" fill="{title_fill}" '
                f'font-family="{MONO}" font-size="11.5" font-weight="700">{ntitle}</text>\n'
                f'    <text x="{cx:.1f}" y="114" text-anchor="middle" fill="{p["muted"]}" '
                f'font-family="{SANS}" font-size="11">{esc(subs[0])}</text>'
            )
        else:
            sub1_fill = p["blue"] if highlight else p["muted"]
            sub2_fill = p["violet"] if highlight else p["dim"]
            text_svg = (
                f'    <text x="{cx:.1f}" y="87" text-anchor="middle" fill="{title_fill}" '
                f'font-family="{MONO}" font-size="11.5" font-weight="700">{ntitle}</text>\n'
                f'    <text x="{cx:.1f}" y="106" text-anchor="middle" fill="{sub1_fill}" '
                f'font-family="{SANS}" font-size="11">{esc(subs[0])}</text>\n'
                f'    <text x="{cx:.1f}" y="122" text-anchor="middle" fill="{sub2_fill}" '
                f'font-family="{SANS}" font-size="11">{esc(subs[1])}</text>'
            )

        elements.append(f"{box_svg}\n{text_svg}")

        if idx < n - 1:
            ax1 = x + node_w + 3
            ax2 = x + node_w + arrow_gap - 9
            tip = x + node_w + arrow_gap - 2
            amid = (ax1 + tip) / 2
            arrow_parts = [
                f'    <line x1="{ax1}" y1="100" x2="{ax2}" y2="100" stroke="{accent}" stroke-width="1.5"/>',
                f'    <polygon points="{ax2},96 {tip},100 {ax2},104" fill="{accent}"/>',
            ]
            edge_raw = _opt_str(node.get("arrow_label"))
            if edge_raw:
                arrow_parts.append(
                    f'    <text x="{amid:.1f}" y="91" text-anchor="middle" fill="{p["dim"]}" '
                    f'font-family="{MONO}" font-size="9">{esc(edge_raw)}</text>'
                )
            elements.append("\n".join(arrow_parts))

    caption_svg = (
        f'    <text x="832" y="29" text-anchor="end" fill="{p["dim"]}" font-family="{MONO}" '
        f'font-size="10.5">{esc(caption_raw)}</text>\n'
        if caption_raw
        else ""
    )

    pulse_defs = ""
    status_svg = ""
    if has_status:
        status_color = color_of(p, diagram.get("status_accent"), "teal")
        status_ring = ""
        if diagram.get("status_pulse"):
            pulse_defs = (
                "    <style>\n"
                "      @keyframes mfDiagStatusRing { 0%, 100% { transform: scale(1); opacity: 0.55; } 50% { transform: scale(2.0); opacity: 0; } }\n"
                "      .mf-diag-status-ring { transform-box: fill-box; transform-origin: center; animation: mfDiagStatusRing 3.8s ease-out infinite; }\n"
                "      @media (prefers-reduced-motion: reduce) { .mf-diag-status-ring { animation: none !important; opacity: 0 !important; } }\n"
                "    </style>\n"
            )
            status_ring = (
                f'    <circle class="mf-diag-status-ring" cx="44" cy="174" r="3.4" '
                f'fill="none" stroke="{status_color}" stroke-width="1.2"/>\n'
            )
        status_svg = (
            f'\n    <rect x="28" y="160" width="804" height="28" rx="8" fill="{p["card"]}" stroke="{p["border"]}"/>\n'
            f'{status_ring}    <circle cx="44" cy="174" r="3.2" fill="{status_color}"/>\n'
            f'    <text x="56" y="178" fill="{p["muted"]}" font-family="{MONO}" font-size="10.5">{esc(status_raw)}</text>'
        )

    nodes_joined = "\n\n".join(elements)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <linearGradient id="diagSpec" x1="0" y1="0" x2="860" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{p['cyan']}"/>
      <stop offset="50%" stop-color="{p['blue']}"/>
      <stop offset="100%" stop-color="{p['violet']}"/>
    </linearGradient>
    <radialGradient id="diagGlow" cx="50%" cy="40%" r="55%">
      <stop offset="0%" stop-color="{p['blue']}" stop-opacity="0.14"/>
      <stop offset="55%" stop-color="{p['violet']}" stop-opacity="0.05"/>
      <stop offset="100%" stop-color="{p['bg']}" stop-opacity="0"/>
    </radialGradient>
{pulse_defs}    <pattern id="diagDots" width="20" height="20" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="{p['border']}" fill-opacity="0.38"/>
    </pattern>
    <clipPath id="diagClip">
      <rect width="860" height="{height}" rx="14"/>
    </clipPath>
    <clipPath id="diagNodeClip">
      <rect width="{node_w}" height="84" rx="10"/>
    </clipPath>
  </defs>

  <g clip-path="url(#diagClip)">
    <rect width="860" height="{height}" fill="{p['bg']}"/>
    <rect width="860" height="{height}" fill="url(#diagGlow)"/>
    <rect width="860" height="{height}" fill="url(#diagDots)"/>
    <rect x="0" y="0" width="860" height="3" fill="url(#diagSpec)"/>

    <text x="28" y="29" fill="{p['cyan']}" font-family="{MONO}" font-size="10.5" font-weight="600" letter-spacing="1.4">{esc(title_raw)}</text>
{caption_svg}    <line x1="28" y1="41" x2="832" y2="41" stroke="{p['border']}" stroke-width="1"/>

{nodes_joined}{status_svg}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="14" stroke="{p['border']}"/>
</svg>
"""


def render_callout_boxed(
    callout: dict[str, Any],
    p: dict[str, str],
    auto_wrap: bool = False,
) -> str:
    if not isinstance(callout, dict):
        raise ValueError("callout must be an object")
    for field in ("title", "badge", "cta"):
        if _has_control_char(callout.get(field)):
            raise ValueError(f"callout.{field} contains XML-illegal control characters")
    raw_kind = callout.get("kind")
    if raw_kind is None:
        kind = "note"
    elif isinstance(raw_kind, str):
        kind = raw_kind.strip().lower()
    else:
        valid = ", ".join(sorted(CALLOUT_PRESETS))
        raise ValueError(f"unknown callout kind {raw_kind!r}; expected one of: {valid}")
    if kind not in CALLOUT_PRESETS:
        valid = ", ".join(sorted(CALLOUT_PRESETS))
        raise ValueError(f"unknown callout kind {kind!r}; expected one of: {valid}")
    preset_accent, preset_badge = CALLOUT_PRESETS[kind]
    accent = color_of(p, callout.get("accent"), preset_accent)
    badge = esc(_opt_str(callout.get("badge")) or preset_badge)
    title_raw = _opt_str(callout.get("title"))
    if not title_raw:
        raise ValueError("callout module requires a non-empty 'title'")
    raw_lines = callout.get("lines")
    if raw_lines is not None and not isinstance(raw_lines, (str, list)):
        raise ValueError("callout.lines must be a string or list of strings")
    if isinstance(raw_lines, list) and not all(isinstance(x, str) for x in raw_lines):
        raise ValueError("callout.lines items must be strings")
    if isinstance(raw_lines, str) and _has_control_char(raw_lines):
        raise ValueError("callout.lines contains XML-illegal control characters")
    if isinstance(raw_lines, list) and any(_has_control_char(x) for x in raw_lines):
        raise ValueError("callout.lines contains XML-illegal control characters")
    callout_wrap = callout["auto_wrap"] if isinstance(callout.get("auto_wrap"), bool) else auto_wrap
    lines = resolve_lines(raw_lines, 808, 2, 13.0, family="sans", auto_wrap=callout_wrap)
    height = 76 if len(lines) == 0 else (100 if len(lines) == 1 else 118)

    cta_raw = _opt_str(callout.get("cta"))
    cta_svg = ""
    if cta_raw:
        cta_w = feature_cta_width(cta_raw)
        cta_x = 832 - cta_w
        cta_cx = cta_x + cta_w // 2
        cta_svg = (
            f'\n    <rect x="{cta_x}" y="13" width="{cta_w}" height="24" rx="12" '
            f'fill="{p["subcard"]}" stroke="{p["border_light"]}"/>\n'
            f'    <text x="{cta_cx}" y="29" text-anchor="middle" fill="{accent}" '
            f'font-family="{MONO}" font-size="10" font-weight="600">{esc(cta_raw)}</text>'
        )

    body_svg = ""
    if lines:
        body_svg = "\n" + "\n".join(
            f'    <text x="24" y="{78 + li * 19}" fill="{p["muted"]}" '
            f'font-family="{SANS}" font-size="13">{esc(line)}</text>'
            for li, line in enumerate(lines)
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <clipPath id="calloutClip">
      <rect width="860" height="{height}" rx="12"/>
    </clipPath>
  </defs>

  <g clip-path="url(#calloutClip)">
    <rect width="860" height="{height}" fill="{p['card']}"/>
    <rect x="0" y="0" width="4" height="{height}" fill="{accent}"/>

    <circle cx="29" cy="24" r="3.5" fill="{accent}"/>
    <text x="41" y="28" fill="{accent}" font-family="{MONO}" font-size="10" font-weight="600" letter-spacing="1.3">{badge}</text>{cta_svg}

    <text x="24" y="55" fill="{p['fg']}" font-family="{SERIF}" font-size="17.5" font-weight="700">{esc(title_raw)}</text>{body_svg}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="12" stroke="{p['border']}"/>
</svg>
"""


def render_callout(
    callout: dict[str, Any],
    p: dict[str, str],
    auto_wrap: bool = False,
    *,
    surface: str | None = None,
) -> str:
    """Render an SVG callout (rule, monograph, notice, or legacy boxed)."""
    if not isinstance(callout, dict):
        raise ValueError("callout must be an object")
    variant = resolve_variant("callout", callout)
    effective_surface = resolve_surface(callout, default_surface=surface, field="callout.surface")
    if variant in ("rule", "monograph", "notice"):
        return render_callout_svg(
            callout,
            p,
            sans=SANS,
            mono=MONO,
            measure_fn=measure_text_px,
            resolve_lines_fn=resolve_lines,
            color_fn=color_of,
            esc_fn=esc,
            auto_wrap=auto_wrap,
            surface=effective_surface,
        )
    if variant == "boxed":
        return render_callout_boxed(callout, p, auto_wrap=auto_wrap)
    raise ValueError(f"render_callout supports SVG variants only, resolved {variant!r}")


def render_table(
    table: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render a Markdown-outwards SVG table (booktabs, spec, or matrix)."""
    return render_table_svg(
        table,
        p,
        sans=SANS,
        mono=MONO,
        measure_fn=measure_text_px,
        color_fn=color_of,
        esc_fn=esc,
        surface=surface,
    )


def render_diagram(
    diagram: dict[str, Any],
    p: dict[str, str],
    *,
    preference: str | None = None,
    surface: str | None = None,
) -> str:
    """Render an SVG diagram (schematic, layers, or boxed) via resolved variant."""
    effective = resolve_diagram_variant(diagram, preference=preference)
    effective_surface = resolve_surface(diagram, default_surface=surface, field="diagram.surface")
    if effective == "schematic":
        return render_diagram_schematic_svg(
            diagram,
            p,
            sans=SANS,
            mono=MONO,
            measure_fn=measure_text_px,
            color_fn=color_of,
            esc_fn=esc,
            surface=effective_surface,
        )
    if effective == "layers":
        return render_diagram_layers_svg(
            diagram,
            p,
            sans=SANS,
            mono=MONO,
            measure_fn=measure_text_px,
            color_fn=color_of,
            esc_fn=esc,
            surface=effective_surface,
        )
    if effective == "boxed":
        return render_diagram_boxed(diagram, p)
    raise ValueError(f"render_diagram supports SVG variants only, resolved {effective!r}")


def render_code(
    code: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render a Markdown-outwards SVG code block (listing, terminal, diff, or split)."""
    return render_code_svg(
        code,
        p,
        sans=SANS,
        mono=MONO,
        measure_fn=measure_text_px,
        color_fn=color_of,
        esc_fn=esc,
        surface=surface,
    )


def _light_svg_name(fname: str) -> str:
    stem, ext = fname.rsplit(".", 1)
    return f"{stem}-light.{ext}"


def _img_tag(
    prefix: str,
    fname: str,
    alt: str,
    width: str | None = None,
    has_light: bool = False,
) -> str:
    safe_prefix = esc(prefix)
    safe_fname = esc(fname)
    w_attr = f' width="{width}"' if width else ""
    img = f'<img src="{safe_prefix}/{safe_fname}"{w_attr} alt="{alt}"/>'
    if not has_light:
        return img
    light_fname = esc(_light_svg_name(fname))
    return (
        "<picture>"
        f'<source media="(prefers-color-scheme: dark)" srcset="{safe_prefix}/{safe_fname}"/>'
        f'<source media="(prefers-color-scheme: light)" srcset="{safe_prefix}/{light_fname}"/>'
        f"{img}"
        "</picture>"
    )


def _render_fullwidth_html(
    prefix: str,
    fname: str,
    alt: str,
    url: Any = None,
    has_light: bool = False,
) -> str:
    img = _img_tag(prefix, fname, esc(alt), width="100%", has_light=has_light)
    if url:
        return f'<p align="center">\n  <a href="{esc(str(url))}">\n    {img}\n  </a>\n</p>'
    return f'<p align="center">\n  {img}\n</p>'


def _render_cards_html(
    prefix: str,
    card_files: list[tuple[dict[str, Any], str]],
    has_light: bool = False,
) -> str:
    rows: list[str] = []
    for idx in range(0, len(card_files), 2):
        pair = card_files[idx : idx + 2]
        cells = []
        for card, fname in pair:
            alt = esc(card.get("alt") or card.get("title", "Card"))
            img = _img_tag(prefix, fname, alt, width="48.8%", has_light=has_light)
            if card.get("url"):
                cells.append(f'  <a href="{esc(card["url"])}">{img}</a>')
            else:
                cells.append(f"  {img}")
        rows.append("&nbsp;\n".join(cells))
    return '<p align="center">\n' + "\n  <br/>\n".join(rows) + "\n</p>"


def _render_table_html(
    prefix: str,
    fname: str,
    table: dict[str, Any],
    has_light: bool = False,
) -> str:
    if resolve_variant("table", table) == "native":
        return render_table_native(table)
    html = _render_fullwidth_html(prefix, fname, derive_table_alt(table), table.get("url"), has_light=has_light)
    if table.get("copy_fallback"):
        native_md = render_table_native(table)
        html += f"\n\n<details>\n<summary>Copy as Markdown</summary>\n\n{native_md}\n\n</details>"
    return html


def _render_code_html(
    prefix: str,
    fname: str,
    code: dict[str, Any],
    has_light: bool = False,
) -> str:
    variant = resolve_variant("code", code)
    if variant == "native":
        return render_code_native(code)
    html = _render_fullwidth_html(prefix, fname, derive_code_alt(code), code.get("url"), has_light=has_light)
    if code.get("copy_fallback"):
        if variant == "terminal":
            native_md = render_code_native(code, commands_only=True)
            summary = "Copy runnable commands"
        else:
            native_md = render_code_native(code)
            summary = "Copy code"
        html += f"\n\n<details>\n<summary>{summary}</summary>\n\n{native_md}\n\n</details>"
    return html


def _render_diagram_html(
    prefix: str,
    fname: str,
    diagram: dict[str, Any],
    has_light: bool = False,
    preference: str | None = None,
) -> str:
    effective = resolve_diagram_variant(diagram, preference=preference)
    if effective == "native":
        return render_diagram_native(diagram)
    html = _render_fullwidth_html(prefix, fname, derive_diagram_alt(diagram), diagram.get("url"), has_light=has_light)
    if diagram.get("interactive"):
        shape_hint = "layers" if effective == "layers" else "nodes"
        native_md = render_diagram_native(diagram, include_caption=False, shape_hint=shape_hint)
        html += f"\n\n<details>\n<summary>Interactive diagram (Mermaid)</summary>\n\n{native_md}\n\n</details>"
    return html


def _render_section_html(
    prefix: str,
    fname: str,
    sec: dict[str, Any],
    *,
    has_light: bool = False,
) -> str:
    img_html = _render_fullwidth_html(prefix, fname, derive_section_alt(sec), sec.get("url"), has_light=has_light)
    anchor = resolve_section_anchor(sec)
    if anchor:
        return f'<a id="{anchor}"></a>\n{img_html}'
    return img_html


def _render_single_block_html(
    block_id: str,
    block: dict[str, Any],
    prefix: str,
    has_light: bool = False,
    diagram_preference: str | None = None,
) -> str:
    btype = block.get("type")
    if btype == "stats":
        if resolve_variant("stats", block) == "native":
            return render_stats_native(block)
        return _render_fullwidth_html(
            prefix, f"stats-{block_id}.svg", derive_stats_alt(block), block.get("url"), has_light=has_light
        )
    if btype == "section":
        if resolve_variant("section", block) == "native":
            return render_section_native(block)
        return _render_section_html(prefix, f"section-{block_id}.svg", block, has_light=has_light)
    if btype == "diagram":
        return _render_diagram_html(
            prefix,
            f"diagram-{block_id}.svg",
            block,
            has_light=has_light,
            preference=diagram_preference,
        )
    if btype == "callout":
        if resolve_variant("callout", block) == "native":
            return render_callout_native(block)
        return _render_fullwidth_html(
            prefix, f"callout-{block_id}.svg", derive_callout_alt(block), block.get("url"), has_light=has_light
        )
    if btype == "table":
        return _render_table_html(prefix, f"table-{block_id}.svg", block, has_light=has_light)
    if btype == "code":
        return _render_code_html(prefix, f"code-{block_id}.svg", block, has_light=has_light)
    if btype == "feature":
        if resolve_variant("feature", block) == "native":
            return render_feature_native(block)
        alt = str(block.get("alt") or block.get("title", "Featured work"))
        return _render_fullwidth_html(
            prefix, f"feature-{block_id}.svg", alt, block.get("url"), has_light=has_light
        )
    if btype == "cards":
        b_cards = block.get("cards")
        if not isinstance(b_cards, list) or not b_cards:
            raise ValueError(f"blocks.{block_id}.cards must be a non-empty list")
        for ci, card in enumerate(b_cards):
            if not isinstance(card, dict) or not str(card.get("title", "")).strip():
                raise ValueError(f"blocks.{block_id}.cards[{ci}] requires a non-empty 'title'")
        if resolve_variant("cards", block) == "native":
            return render_cards_native(b_cards)
        card_files: list[tuple[dict[str, Any], str]] = [
            (card, f"card-{block_id}-{slugify(card.get('slug') or str(card['title']))}.svg")
            for card in b_cards
        ]
        return _render_cards_html(prefix, card_files, has_light=has_light)
    raise ValueError(f"unsupported block type {btype!r} for block {block_id!r}")


def render_block_snippets(
    spec: dict[str, Any],
    asset_prefix: str = "./assets",
) -> dict[str, str]:
    """Render HTML snippets for named mid-README blocks keyed by block ID."""
    if "blocks" not in spec or spec["blocks"] is None:
        return {}
    blocks = spec["blocks"]
    if not isinstance(blocks, dict):
        raise ValueError("blocks must be a JSON object mapping block IDs to module definitions")
    prefix = asset_prefix.rstrip("/")
    has_light = _has_light_mode(spec)
    diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))
    out: dict[str, str] = {}
    for bid, block in blocks.items():
        if not isinstance(bid, str) or not BLOCK_ID_RE.fullmatch(bid):
            raise ValueError(f"invalid block ID {bid!r}; must match ^[a-z0-9]+(?:-[a-z0-9]+)*$")
        if not isinstance(block, dict):
            raise ValueError(f"blocks.{bid} must be a JSON object")
        out[bid] = _render_single_block_html(
            bid, block, prefix, has_light=has_light, diagram_preference=diagram_pref
        )
    return out


def render_readme(
    spec: dict[str, Any],
    asset_prefix: str,
    nav_files: list[tuple[dict[str, Any], str]],
    card_files: list[tuple[dict[str, Any], str]],
    has_light: bool = False,
    section_files: list[tuple[dict[str, Any], str]] | None = None,
) -> str:
    sections: list[str] = []
    prefix = asset_prefix.rstrip("/")

    if "hero" in spec:
        hero = spec["hero"]
        if resolve_variant("hero", hero) == "native":
            sections.append(render_hero_native(hero))
        else:
            alt = esc(derive_hero_alt(hero))
            hero_url = hero.get("url")
            img = _img_tag(prefix, "hero.svg", alt, width="100%", has_light=has_light)
            if hero_url:
                img = f'<a href="{esc(hero_url)}">{img}</a>'
            sections.append(f'<p align="center">\n  {img}\n</p>')

    nav_variant = resolve_variant("nav", None, explicit=spec.get("nav_variant"))
    if nav_variant == "native" and spec.get("nav"):
        native_nav = render_nav_native(spec["nav"])
        if native_nav:
            sections.append(f'<div align="center">\n\n{native_nav}\n\n</div>')
    elif nav_files:
        pills = [
            f'  <a href="{esc(item["url"])}">'
            f'{_img_tag(prefix, fname, esc(item["label"]), has_light=has_light)}</a>'
            for item, fname in nav_files
        ]
        sections.append('<p align="center">\n' + "&nbsp;\n".join(pills) + "\n</p>")

    if "stats" in spec:
        stats = spec["stats"]
        if resolve_variant("stats", stats) == "native":
            sections.append(render_stats_native(stats))
        else:
            sections.append(
                _render_fullwidth_html(
                    prefix, "stats.svg", derive_stats_alt(stats), stats.get("url"), has_light=has_light
                )
            )

    if "feature" in spec:
        feat = spec["feature"]
        if resolve_variant("feature", feat) == "native":
            sections.append(render_feature_native(feat))
        else:
            alt = str(feat.get("alt") or feat.get("title", "Featured work"))
            sections.append(
                _render_fullwidth_html(
                    prefix, "feature.svg", alt, feat.get("url"), has_light=has_light
                )
            )

    if "diagram" in spec:
        diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))
        sections.append(
            _render_diagram_html(prefix, "diagram.svg", spec["diagram"], has_light=has_light, preference=diagram_pref)
        )

    if "callout" in spec:
        callout = spec["callout"]
        if resolve_variant("callout", callout) == "native":
            sections.append(render_callout_native(callout))
        else:
            sections.append(
                _render_fullwidth_html(
                    prefix, "callout.svg", derive_callout_alt(callout), callout.get("url"), has_light=has_light
                )
            )

    if "table" in spec:
        sections.append(_render_table_html(prefix, "table.svg", spec["table"], has_light=has_light))

    if "code" in spec:
        sections.append(_render_code_html(prefix, "code.svg", spec["code"], has_light=has_light))

    if section_files:
        for sec, fname in section_files:
            if fname == "":
                sections.append(render_section_native(sec))
            else:
                sections.append(_render_section_html(prefix, fname, sec, has_light=has_light))

    cards_variant = resolve_variant("cards", None, explicit=spec.get("cards_variant"))
    if cards_variant == "native" and spec.get("cards"):
        sections.append(render_cards_native(spec["cards"]))
    elif card_files:
        sections.append(_render_cards_html(prefix, card_files, has_light=has_light))

    footer_lines: list[str] = list(spec.get("footer_lines") or [])
    if spec.get("attribution", True):
        footer_lines.append("<sub>Built with [markframe](https://github.com/grassclaw/markframe)</sub>")

    if footer_lines:
        body = "\n\n".join(footer_lines)
        sections.append(f"---\n\n<div align=\"center\">\n\n{body}\n\n</div>")
    elif spec.get("divider", False):
        sections.append("---")

    if not sections:
        return ""
    return "\n\n".join(sections) + "\n"


def _find_markers_outside_code_spans(
    line: str,
    pattern: re.Pattern[str],
) -> list[tuple[int, int, str, str]]:
    """Find pattern matches on a line outside CommonMark §6.1 backtick code spans."""
    runs = [(m.start(), m.end() - m.start()) for m in re.finditer(r"`+", line)]
    code_spans: list[tuple[int, int]] = []
    idx = 0
    while idx < len(runs):
        start_pos, run_len = runs[idx]
        close_idx = idx + 1
        while close_idx < len(runs) and runs[close_idx][1] != run_len:
            close_idx += 1
        if close_idx < len(runs):
            end_pos = runs[close_idx][0] + runs[close_idx][1]
            code_spans.append((start_pos, end_pos))
            idx = close_idx + 1
        else:
            idx += 1

    found: list[tuple[int, int, str, str]] = []
    for match in pattern.finditer(line):
        ms, me = match.start(), match.end()
        if any(cs <= ms < ce or cs < me <= ce for cs, ce in code_spans):
            continue
        found.append((ms, me, match.group(1), match.group(0)))
    return found


def _scan_markdown_markers(
    text: str,
    pattern: re.Pattern[str],
) -> list[tuple[int, int, str, str]]:
    """Scan Markdown text for markers outside fenced/indented code blocks and code spans."""
    markers: list[tuple[int, int, str, str]] = []
    offset = 0
    fence_char = ""
    fence_len = 0
    prev_blank = True
    in_indented_code = False

    for line in text.splitlines(keepends=True):
        if fence_char:
            m_close = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if (
                m_close
                and m_close.group(1)[0] == fence_char
                and len(m_close.group(1)) >= fence_len
                and line[m_close.end() :].strip() == ""
            ):
                fence_char, fence_len = "", 0
                prev_blank = False
            offset += len(line)
            continue

        if line.strip() == "":
            prev_blank = True
            offset += len(line)
            continue

        # CommonMark §4.4: 4-space or tab indented code blocks cannot interrupt a paragraph.
        if (prev_blank or in_indented_code) and (line.startswith("    ") or line.startswith("\t")):
            in_indented_code = True
            prev_blank = False
            offset += len(line)
            continue
        in_indented_code = False

        m_fence = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if m_fence:
            marker = m_fence.group(1)
            tail = line[m_fence.end() :]
            # CommonMark §4.5: backtick code fence info strings cannot contain backticks.
            if marker[0] == "`" and "`" in tail:
                for ms, me, token, raw_tag in _find_markers_outside_code_spans(line, pattern):
                    markers.append((offset + ms, offset + me, token, raw_tag))
                prev_blank = False
            else:
                fence_char, fence_len = marker[0], len(marker)
                prev_blank = False
            offset += len(line)
            continue

        for ms, me, token, raw_tag in _find_markers_outside_code_spans(line, pattern):
            markers.append((offset + ms, offset + me, token, raw_tag))
        prev_blank = False
        offset += len(line)

    return markers


def splice_readme_markers(existing: str, rendered_block: str) -> str:
    """Replace the markframe-managed region in existing README text, or prepend it."""
    wrapped = f"{README_START_MARKER}\n{rendered_block.strip()}\n{README_END_MARKER}"
    markers = _scan_markdown_markers(existing, TOP_MARKER_RE)
    if markers:
        if len(markers) != 2 or markers[0][2] != "start" or markers[1][2] != "end":
            raise ValueError("unbalanced markframe README markers")
        start_idx = markers[0][0]
        after_end = markers[1][1]
        return existing[:start_idx] + wrapped + existing[after_end:]
    if not existing.strip():
        return wrapped + "\n"
    return wrapped + "\n\n" + existing.lstrip("\n")


def splice_named_blocks(existing: str, block_snippets: dict[str, str]) -> str:
    """Replace or expand <!-- markframe:block:<id> --> slots outside Markdown code spans/blocks."""
    markers = _scan_markdown_markers(existing, BLOCK_ANY_MARKER_RE)
    if not markers:
        return existing

    out: list[str] = []
    cursor = 0
    open_block: str | None = None
    open_start = 0

    for start, end, token, raw_tag in markers:
        if token.endswith(":start"):
            bid = token[:-6]
            if not BLOCK_ID_RE.fullmatch(bid):
                raise ValueError(f"invalid markframe block marker: {raw_tag!r}")
            if open_block is not None:
                raise ValueError(f"nested or unclosed markframe block marker: {open_block!r} before {bid!r}")
            if bid not in block_snippets:
                raise ValueError(f"unknown markframe block {bid!r} (not defined in spec.blocks)")
            out.append(existing[cursor:start])
            open_block = bid
            open_start = start
        elif token.endswith(":end"):
            bid = token[:-4]
            if not BLOCK_ID_RE.fullmatch(bid):
                raise ValueError(f"invalid markframe block marker: {raw_tag!r}")
            if open_block != bid:
                raise ValueError(f"unbalanced markframe block end marker for {bid!r}")
            snippet = block_snippets[bid].strip()
            out.append(
                f"<!-- markframe:block:{bid}:start -->\n{snippet}\n<!-- markframe:block:{bid}:end -->"
            )
            cursor = end
            open_block = None
        else:
            bid = token
            if not BLOCK_ID_RE.fullmatch(bid):
                raise ValueError(f"invalid markframe block marker: {raw_tag!r}")
            if open_block is not None:
                raise ValueError(f"shorthand block marker {bid!r} inside unclosed block {open_block!r}")
            if bid not in block_snippets:
                raise ValueError(f"unknown markframe block {bid!r} (not defined in spec.blocks)")
            out.append(existing[cursor:start])
            snippet = block_snippets[bid].strip()
            out.append(
                f"<!-- markframe:block:{bid}:start -->\n{snippet}\n<!-- markframe:block:{bid}:end -->"
            )
            cursor = end

    if open_block is not None:
        raise ValueError(f"unclosed markframe block marker: {open_block!r} at offset {open_start}")

    out.append(existing[cursor:])
    return "".join(out)


def _apply_readme_updates(
    existing: str,
    rendered_block: str,
    block_snippets: dict[str, str],
) -> str:
    has_top_markers = bool(_scan_markdown_markers(existing, TOP_MARKER_RE))
    if rendered_block.strip() or has_top_markers or not block_snippets:
        updated = splice_readme_markers(existing, rendered_block)
    else:
        updated = existing
    return splice_named_blocks(updated, block_snippets)


def _has_light_mode(spec: dict[str, Any]) -> bool:
    if "light_palette" in spec and spec["light_palette"] is None:
        return False
    return bool(spec.get("light_palette") or spec.get("light_palette_overrides"))


def _protected_mark_path(spec: dict[str, Any], base_dir: Path | None) -> Path | None:
    hero = spec.get("hero")
    if not isinstance(hero, dict):
        return None
    mark = hero.get("mark")
    if not isinstance(mark, dict) or not mark.get("svg_file"):
        return None
    src = Path(str(mark["svg_file"]))
    if not src.is_absolute() and base_dir is not None:
        src = base_dir / src
    try:
        return src.resolve()
    except OSError:
        return None


def _is_orphan_candidate(path: Path, svgs: dict[str, str], protected_mark: Path | None) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    if not is_managed_svg_name(path.name) or path.name in svgs:
        return False
    if protected_mark is not None:
        try:
            if path.resolve() == protected_mark:
                return False
        except OSError:
            pass
    return True


def _render_bundle_full(
    spec: dict[str, Any],
    asset_prefix: str = "./assets",
    check: bool = False,
    base_dir: Path | None = None,
) -> tuple[dict[str, str], str, dict[str, str]]:
    """Render all SVG modules, main README markdown block, and named block snippets in memory."""
    palette = resolve_palette(spec)
    has_light = _has_light_mode(spec)
    light_palette = (
        resolve_palette(
            spec,
            palette_key="light_palette",
            overrides_key="light_palette_overrides",
            default_palette="warm-paper",
        )
        if has_light
        else None
    )
    auto_wrap = bool(spec.get("auto_wrap", False))
    default_surface = validate_surface(spec.get("surface"), field="surface")
    svgs: dict[str, str] = {}

    if check:
        layout_errors = validate_layout(spec)
        if layout_errors:
            joined = "\n  - ".join(layout_errors)
            raise ValueError(f"layout check failed:\n  - {joined}")

    def emit(filename: str, svg_text: str) -> None:
        if filename in svgs:
            raise ValueError(
                f"duplicate SVG output filename {filename!r}; set an explicit 'slug' or distinct block ID to disambiguate"
            )
        if check:
            validate_svg(svg_text, filename)
        svgs[filename] = svg_text

    def emit_pair(filename: str, dark_svg: str, light_fn: Any) -> None:
        emit(filename, dark_svg)
        if light_palette is not None:
            emit(_light_svg_name(filename), light_fn(light_palette))

    if "hero" in spec:
        hero = spec["hero"]
        if not isinstance(hero, dict):
            raise ValueError("hero must be a JSON object")
        if resolve_variant("hero", hero) != "native":
            emit_pair(
                "hero.svg",
                render_hero(hero, palette, base_dir=base_dir, auto_wrap=auto_wrap),
                lambda lp: render_hero(hero, lp, base_dir=base_dir, auto_wrap=auto_wrap),
            )

    nav_files: list[tuple[dict[str, Any], str]] = []
    nav_variant = resolve_variant("nav", None, explicit=spec.get("nav_variant"))
    raw_nav = spec.get("nav", [])
    if not isinstance(raw_nav, list):
        raise ValueError("nav must be a list of link objects")
    for ni, item in enumerate(raw_nav):
        if not isinstance(item, dict) or not str(item.get("label", "")).strip():
            raise ValueError(f"nav[{ni}] requires a non-empty 'label'")
        if not str(item.get("url", "")).strip():
            raise ValueError(f"nav[{ni}] requires a non-empty 'url'")
        if nav_variant != "native":
            fname = f"nav-{slugify(item.get('slug') or str(item['label']))}.svg"
            emit_pair(fname, render_nav_pill(item, palette), lambda lp, it=item: render_nav_pill(it, lp))
            nav_files.append((item, fname))

    if "stats" in spec:
        stats = spec["stats"]
        if not isinstance(stats, dict):
            raise ValueError("stats must be a JSON object")
        resolve_surface(stats, default_surface=default_surface, field="stats.surface")
        if resolve_variant("stats", stats) != "native":
            emit_pair(
                "stats.svg",
                render_stats(stats, palette, surface=default_surface),
                lambda lp: render_stats(stats, lp, surface=default_surface),
            )

    if "feature" in spec:
        feat = spec["feature"]
        if not isinstance(feat, dict):
            raise ValueError("feature must be a JSON object")
        if resolve_variant("feature", feat) != "native":
            emit_pair(
                "feature.svg",
                render_feature(feat, palette, auto_wrap=auto_wrap),
                lambda lp: render_feature(feat, lp, auto_wrap=auto_wrap),
            )

    diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))

    if "diagram" in spec:
        diag = spec["diagram"]
        if not isinstance(diag, dict):
            raise ValueError("diagram must be a JSON object")
        resolve_surface(diag, default_surface=default_surface, field="diagram.surface")
        if resolve_diagram_variant(diag, preference=diagram_pref) != "native":
            emit_pair(
                "diagram.svg",
                render_diagram(diag, palette, preference=diagram_pref, surface=default_surface),
                lambda lp: render_diagram(diag, lp, preference=diagram_pref, surface=default_surface),
            )

    if "callout" in spec:
        callout = spec["callout"]
        if not isinstance(callout, dict):
            raise ValueError("callout must be a JSON object")
        resolve_surface(callout, default_surface=default_surface, field="callout.surface")
        if resolve_variant("callout", callout) != "native":
            emit_pair(
                "callout.svg",
                render_callout(callout, palette, auto_wrap=auto_wrap, surface=default_surface),
                lambda lp: render_callout(callout, lp, auto_wrap=auto_wrap, surface=default_surface),
            )

    if "table" in spec:
        table = spec["table"]
        if not isinstance(table, dict):
            raise ValueError("table must be a JSON object")
        resolve_surface(table, default_surface=default_surface, field="table.surface")
        if resolve_variant("table", table) != "native":
            emit_pair(
                "table.svg",
                render_table(table, palette, surface=default_surface),
                lambda lp: render_table(table, lp, surface=default_surface),
            )

    if "code" in spec:
        code = spec["code"]
        if not isinstance(code, dict):
            raise ValueError("code must be a JSON object")
        resolve_surface(code, default_surface=default_surface, field="code.surface")
        if resolve_variant("code", code) != "native":
            emit_pair(
                "code.svg",
                render_code(code, palette, surface=default_surface),
                lambda lp: render_code(code, lp, surface=default_surface),
            )

    section_files: list[tuple[dict[str, Any], str]] = []
    raw_sections = spec.get("sections", [])
    if not isinstance(raw_sections, list):
        raise ValueError("sections must be a list of section objects")
    for si, sec in enumerate(raw_sections):
        if not isinstance(sec, dict) or not _opt_str(sec.get("title")):
            raise ValueError(f"sections[{si}] requires a non-empty 'title'")
        slug_raw = sec.get("slug")
        if slug_raw is not None and not isinstance(slug_raw, str):
            raise ValueError(f"sections[{si}].slug must be a string")
        resolve_surface(sec, default_surface=default_surface, field=f"sections[{si}].surface")
        if resolve_variant("section", sec) == "native":
            section_files.append((sec, ""))
        else:
            slug_src = slug_raw if (isinstance(slug_raw, str) and slug_raw.strip()) else _opt_str(sec.get("title"))
            fname = f"section-{slugify(slug_src)}.svg"
            emit_pair(
                fname,
                render_section(sec, palette, surface=default_surface),
                lambda lp, s=sec: render_section(s, lp, surface=default_surface),
            )
            section_files.append((sec, fname))

    card_files: list[tuple[dict[str, Any], str]] = []
    cards_variant = resolve_variant("cards", None, explicit=spec.get("cards_variant"))
    raw_cards = spec.get("cards", [])
    if not isinstance(raw_cards, list):
        raise ValueError("cards must be a list of card objects")
    for ci, card in enumerate(raw_cards):
        if not isinstance(card, dict) or not str(card.get("title", "")).strip():
            raise ValueError(f"cards[{ci}] requires a non-empty 'title'")
        if cards_variant != "native":
            fname = f"card-{slugify(card.get('slug') or str(card['title']))}.svg"
            emit_pair(
                fname,
                render_card(card, palette, auto_wrap=auto_wrap),
                lambda lp, c=card: render_card(c, lp, auto_wrap=auto_wrap),
            )
            card_files.append((card, fname))

    block_snippets: dict[str, str] = {}
    prefix = asset_prefix.rstrip("/")
    if "blocks" in spec and spec["blocks"] is not None:
        blocks = spec["blocks"]
        if not isinstance(blocks, dict):
            raise ValueError("blocks must be a JSON object mapping block IDs to module definitions")
        for bid, block in blocks.items():
            if not isinstance(bid, str) or not BLOCK_ID_RE.fullmatch(bid):
                raise ValueError(f"invalid block ID {bid!r}; must match ^[a-z0-9]+(?:-[a-z0-9]+)*$")
            if not isinstance(block, dict):
                raise ValueError(f"blocks.{bid} must be a JSON object")
            btype = block.get("type")
            bwrap = block["auto_wrap"] if isinstance(block.get("auto_wrap"), bool) else auto_wrap
            if btype == "stats":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("stats", block) != "native":
                    fname = f"stats-{bid}.svg"
                    emit_pair(
                        fname,
                        render_stats(block, palette, surface=default_surface),
                        lambda lp, b=block: render_stats(b, lp, surface=default_surface),
                    )
            elif btype == "section":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("section", block) != "native":
                    fname = f"section-{bid}.svg"
                    emit_pair(
                        fname,
                        render_section(block, palette, surface=default_surface),
                        lambda lp, b=block: render_section(b, lp, surface=default_surface),
                    )
            elif btype == "diagram":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_diagram_variant(block, preference=diagram_pref) != "native":
                    fname = f"diagram-{bid}.svg"
                    emit_pair(
                        fname,
                        render_diagram(block, palette, preference=diagram_pref, surface=default_surface),
                        lambda lp, b=block: render_diagram(b, lp, preference=diagram_pref, surface=default_surface),
                    )
            elif btype == "callout":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("callout", block) != "native":
                    fname = f"callout-{bid}.svg"
                    emit_pair(
                        fname,
                        render_callout(block, palette, auto_wrap=bwrap, surface=default_surface),
                        lambda lp, b=block, bw=bwrap: render_callout(b, lp, auto_wrap=bw, surface=default_surface),
                    )
            elif btype == "table":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("table", block) != "native":
                    fname = f"table-{bid}.svg"
                    emit_pair(
                        fname,
                        render_table(block, palette, surface=default_surface),
                        lambda lp, b=block: render_table(b, lp, surface=default_surface),
                    )
            elif btype == "code":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("code", block) != "native":
                    fname = f"code-{bid}.svg"
                    emit_pair(
                        fname,
                        render_code(block, palette, surface=default_surface),
                        lambda lp, b=block: render_code(b, lp, surface=default_surface),
                    )
            elif btype == "feature":
                if resolve_variant("feature", block) != "native":
                    fname = f"feature-{bid}.svg"
                    emit_pair(
                        fname,
                        render_feature(block, palette, auto_wrap=bwrap),
                        lambda lp, b=block, bw=bwrap: render_feature(b, lp, auto_wrap=bw),
                    )
            elif btype == "cards":
                b_cards = block.get("cards") or []
                if not isinstance(b_cards, list) or not b_cards:
                    raise ValueError(f"blocks.{bid}.cards must be a non-empty list")
                bvar = resolve_variant("cards", block)
                for ci, card in enumerate(b_cards):
                    if not isinstance(card, dict) or not str(card.get("title", "")).strip():
                        raise ValueError(f"blocks.{bid}.cards[{ci}] requires a non-empty 'title'")
                    if bvar != "native":
                        cfname = f"card-{bid}-{slugify(card.get('slug') or str(card['title']))}.svg"
                        emit_pair(
                            cfname,
                            render_card(card, palette, auto_wrap=bwrap),
                            lambda lp, c=card, bw=bwrap: render_card(c, lp, auto_wrap=bw),
                        )
            else:
                valid = ", ".join(sorted(BLOCK_TYPES))
                raise ValueError(f"blocks.{bid}.type {btype!r} invalid; expected one of: {valid}")
            block_snippets[bid] = _render_single_block_html(
                bid, block, prefix, has_light=has_light, diagram_preference=diagram_pref
            )

    readme_block = render_readme(
        spec,
        asset_prefix,
        nav_files,
        card_files,
        has_light=has_light,
        section_files=section_files,
    )
    return svgs, readme_block, block_snippets


def render_bundle(
    spec: dict[str, Any],
    asset_prefix: str = "./assets",
    check: bool = False,
    base_dir: Path | None = None,
) -> tuple[dict[str, str], str]:
    """Render all SVG modules and README markdown block in memory."""
    svgs, readme_block, _ = _render_bundle_full(
        spec, asset_prefix=asset_prefix, check=check, base_dir=base_dir
    )
    return svgs, readme_block


def verify_from_spec(
    spec: dict[str, Any],
    out_dir: Path,
    readme_path: Path | None = None,
    update_readme_path: Path | None = None,
    asset_prefix: str = "./assets",
    check: bool = True,
    base_dir: Path | None = None,
    check_links: bool = False,
    repo_root: Path | None = None,
) -> list[str]:
    """Verify rendered SVGs and README match spec.json byte-for-byte without writing."""
    if readme_path is not None and update_readme_path is not None:
        raise ValueError("pass either readme_path or update_readme_path, not both")

    svgs, readme_block, block_snippets = _render_bundle_full(
        spec, asset_prefix=asset_prefix, check=check, base_dir=base_dir
    )
    protected_mark = _protected_mark_path(spec, base_dir)
    drifts: list[str] = []

    for fname, expected in svgs.items():
        dest = out_dir / fname
        if not dest.is_file():
            drifts.append(f"missing SVG: {dest}")
        elif dest.read_text(encoding="utf-8") != expected:
            drifts.append(f"drifted SVG: {dest}")

    if out_dir.is_dir():
        for existing in sorted(out_dir.iterdir()):
            if _is_orphan_candidate(existing, svgs, protected_mark):
                drifts.append(f"orphaned SVG: {existing}")

    readme_text: str | None = None
    if readme_path is not None:
        if not readme_path.is_file():
            drifts.append(f"missing README: {readme_path}")
        else:
            readme_text = readme_path.read_text(encoding="utf-8")
            if readme_text != readme_block:
                drifts.append(f"drifted README: {readme_path}")
    elif update_readme_path is not None:
        if not update_readme_path.is_file():
            drifts.append(f"missing README: {update_readme_path}")
        else:
            readme_text = update_readme_path.read_text(encoding="utf-8")
            expected_readme = _apply_readme_updates(readme_text, readme_block, block_snippets)
            if readme_text != expected_readme:
                drifts.append(f"drifted README block: {update_readme_path}")

    if check_links:
        link_root = repo_root
        if link_root is None:
            target_md = readme_path or update_readme_path
            link_root = target_md.resolve().parent if target_md is not None else (base_dir or Path.cwd())
        drifts.extend(validate_links(spec, link_root, readme_text=readme_text))

    return drifts


def build_from_spec(
    spec: dict[str, Any],
    out_dir: Path,
    readme_path: Path | None = None,
    update_readme_path: Path | None = None,
    asset_prefix: str = "./assets",
    check: bool = False,
    base_dir: Path | None = None,
    clean: bool = False,
    check_links: bool = False,
    repo_root: Path | None = None,
) -> list[Path]:
    if readme_path is not None and update_readme_path is not None:
        raise ValueError("pass either readme_path or update_readme_path, not both")

    svgs, rendered_block, block_snippets = _render_bundle_full(
        spec, asset_prefix=asset_prefix, check=check, base_dir=base_dir
    )

    final_readme: str | None = None
    if readme_path is not None:
        final_readme = rendered_block
    elif update_readme_path is not None:
        existing = update_readme_path.read_text(encoding="utf-8") if update_readme_path.is_file() else ""
        final_readme = _apply_readme_updates(existing, rendered_block, block_snippets)

    if check_links:
        link_root = repo_root
        if link_root is None:
            target_md = readme_path or update_readme_path
            link_root = target_md.resolve().parent if target_md is not None else (base_dir or Path.cwd())
        link_errors = validate_links(spec, link_root, readme_text=final_readme)
        if link_errors:
            joined = "\n  - ".join(link_errors)
            raise ValueError(f"link check failed:\n  - {joined}")

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for fname, svg_text in svgs.items():
        dest = out_dir / fname
        dest.write_text(svg_text, encoding="utf-8")
        written.append(dest)

    if clean:
        protected_mark = _protected_mark_path(spec, base_dir)
        for existing in sorted(out_dir.iterdir()):
            if _is_orphan_candidate(existing, svgs, protected_mark):
                existing.unlink()

    if readme_path is not None and final_readme is not None:
        readme_path.parent.mkdir(parents=True, exist_ok=True)
        readme_path.write_text(final_readme, encoding="utf-8")
    elif update_readme_path is not None and final_readme is not None:
        update_readme_path.parent.mkdir(parents=True, exist_ok=True)
        update_readme_path.write_text(final_readme, encoding="utf-8")

    return written


CSS_TOKEN_ALIASES: dict[str, tuple[str, ...]] = {
    "bg": ("bg", "background", "bg-primary", "canvas", "surface-0", "page-bg"),
    "card": ("card", "surface", "surface-1", "panel", "bg-card", "bg-elevated"),
    "subcard": ("subcard", "surface-2", "bg-subtle", "panel-alt", "bg-muted"),
    "chip": ("chip", "pill", "surface-3", "badge-bg", "tag-bg"),
    "border": ("border", "border-default", "line", "hairline", "stroke"),
    "border_light": ("border-light", "border-strong", "border-hover", "line-strong"),
    "fg": ("fg", "foreground", "text", "text-primary", "ink"),
    "muted": ("muted", "text-muted", "text-secondary", "fg-muted", "ink-muted"),
    "dim": ("dim", "text-dim", "text-tertiary", "fg-dim", "subtle"),
    "cyan": ("cyan", "accent", "accent-primary", "primary", "brand"),
    "blue": ("blue", "accent-secondary", "secondary", "link", "info"),
    "violet": ("violet", "purple", "accent-tertiary", "accent-alt"),
    "teal": ("teal", "emerald", "green", "success", "ok"),
    "amber": ("amber", "gold", "yellow", "warning", "warn"),
    "coral": ("coral", "red", "rose", "danger", "error"),
}


def normalize_css_color(raw: str) -> str | None:
    """Normalize opaque #rgb, #rrggbb, or rgb(r, g, b) CSS colors to #rrggbb."""
    val = re.sub(r"\s*!important\s*$", "", raw.strip(), flags=re.IGNORECASE).strip().lower()
    if re.fullmatch(r"#[0-9a-f]{6}", val):
        return val
    m3 = re.fullmatch(r"#([0-9a-f])([0-9a-f])([0-9a-f])", val)
    if m3:
        return "#" + "".join(ch * 2 for ch in m3.groups())
    m_rgb = re.fullmatch(
        r"rgba?\(\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})(?:\s*[,/]\s*([0-9.]+%?))?\s*\)",
        val,
    )
    if m_rgb:
        nums = [int(x) for x in m_rgb.groups()[:3]]
        alpha_raw = m_rgb.group(4)
        if alpha_raw is not None:
            try:
                alpha = float(alpha_raw[:-1]) / 100.0 if alpha_raw.endswith("%") else float(alpha_raw)
            except ValueError:
                return None
            # Reject translucent overlays so rgba(..., 0.08) never collapses into solid #ffffff.
            if alpha < 0.9:
                return None
        if all(0 <= n <= 255 for n in nums):
            return f"#{nums[0]:02x}{nums[1]:02x}{nums[2]:02x}"
    return None


def _parse_css_var_call(val: str) -> tuple[str, str | None] | None:
    """Parse var(--name) or var(--name, fallback) supporting nested parentheses."""
    s = re.sub(r"\s*!important\s*$", "", val.strip(), flags=re.IGNORECASE).strip()
    if not s.lower().startswith("var(") or not s.endswith(")"):
        return None
    inner = s[4:-1].strip()
    if not inner.startswith("--"):
        return None
    depth = 0
    comma_idx = -1
    for i, ch in enumerate(inner):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return None
        elif ch == "," and depth == 0:
            comma_idx = i
            break
    if depth != 0:
        return None
    if comma_idx == -1:
        name = inner[2:].strip()
        fallback = None
    else:
        name = inner[2:comma_idx].strip()
        fallback = inner[comma_idx + 1 :].strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        return None
    return name.lower(), fallback


_LIGHT_THEME_SEL_RE = re.compile(
    r"(?:prefers-color-scheme\s*:\s*light(?![A-Za-z0-9_-])"
    r"|data-theme\s*=\s*['\"]?light['\"]?"
    r"|\.(?:light|theme-light)(?![A-Za-z0-9_-]))",
    re.IGNORECASE,
)
_DARK_THEME_SEL_RE = re.compile(
    r"(?:prefers-color-scheme\s*:\s*dark(?![A-Za-z0-9_-])"
    r"|data-theme\s*=\s*['\"]?dark['\"]?"
    r"|\.(?:dark|theme-dark)(?![A-Za-z0-9_-]))",
    re.IGNORECASE,
)


def _partition_css_blocks(css_text: str) -> tuple[str, str, str]:
    """Partition comment-stripped CSS into (unscoped, dark_scoped, light_scoped) fragments."""
    unscoped: list[str] = []
    dark_parts: list[str] = []
    light_parts: list[str] = []
    i = 0
    n = len(css_text)
    while i < n:
        brace = css_text.find("{", i)
        if brace == -1:
            unscoped.append(css_text[i:])
            break
        prelude = css_text[i:brace]
        depth = 1
        j = brace + 1
        while j < n and depth > 0:
            if css_text[j] == "{":
                depth += 1
            elif css_text[j] == "}":
                depth -= 1
            j += 1
        body = css_text[brace + 1 : j - 1] if depth == 0 else css_text[brace + 1 : j]
        is_light = bool(_LIGHT_THEME_SEL_RE.search(prelude))
        is_dark = bool(_DARK_THEME_SEL_RE.search(prelude))
        if is_light and not is_dark:
            light_parts.append(body)
        elif is_dark and not is_light:
            dark_parts.append(body)
        else:
            if "{" in body:
                u_inner, d_inner, l_inner = _partition_css_blocks(body)
                if u_inner:
                    unscoped.append(u_inner)
                if d_inner:
                    dark_parts.append(d_inner)
                if l_inner:
                    light_parts.append(l_inner)
            else:
                unscoped.append(body)
        i = j
    return "\n".join(unscoped), "\n".join(dark_parts), "\n".join(light_parts)


def _parse_css_vars(css_fragment: str) -> dict[str, str]:
    raw_vars: dict[str, str] = {}
    for m in re.finditer(r"--([A-Za-z0-9_-]+)\s*:\s*([^;{}]+)(?:;|(?=\s*\}|$))", css_fragment):
        raw_vars[m.group(1).strip().lower()] = m.group(2).strip()
    return raw_vars


def _resolve_css_vars(
    raw_vars: dict[str, str],
    *,
    allowed_names: set[str] | None = None,
) -> dict[str, str]:
    resolved_colors: dict[str, str] = {}
    for name, val in raw_vars.items():
        if allowed_names is not None and name not in allowed_names:
            continue
        target_val = val
        for _ in range(6):
            parsed_var = _parse_css_var_call(target_val)
            if not parsed_var:
                break
            ref_name, fallback = parsed_var
            if ref_name in raw_vars:
                target_val = raw_vars[ref_name]
            elif fallback is not None:
                target_val = fallback
            else:
                break
        color = normalize_css_color(target_val)
        if color:
            resolved_colors[name] = color
    overrides: dict[str, str] = {}
    for token, aliases in CSS_TOKEN_ALIASES.items():
        for alias in aliases:
            if alias in resolved_colors:
                overrides[token] = resolved_colors[alias]
                break
    return overrides


def _hex_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance for a 6-digit hex color."""
    r = int(hex_color[1:3], 16) / 255.0
    g = int(hex_color[3:5], 16) / 255.0
    b = int(hex_color[5:7], 16) / 255.0

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _is_light_preset(palette_name: str) -> bool:
    return _hex_luminance(PALETTES[palette_name]["bg"]) > 0.45


def _looks_light_palette(overrides: dict[str, str]) -> bool:
    surf = overrides.get("bg") or overrides.get("card")
    if surf:
        return _hex_luminance(surf) > 0.45
    fg = overrides.get("fg")
    if fg:
        return _hex_luminance(fg) < 0.35
    return False


def _looks_dark_palette(overrides: dict[str, str]) -> bool:
    surf = overrides.get("bg") or overrides.get("card")
    if surf:
        return _hex_luminance(surf) <= 0.45
    fg = overrides.get("fg")
    if fg:
        return _hex_luminance(fg) >= 0.55
    return False


def extract_palette_from_css(
    css_text: str,
    base_palette: str = "spectral-navy",
) -> dict[str, Any]:
    """Deterministically extract a Markframe theme JSON from CSS custom properties."""
    if base_palette not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        raise ValueError(f"unknown base palette {base_palette!r}; expected one of: {valid}")
    cleaned = re.sub(r"/\*.*?\*/", "", css_text, flags=re.DOTALL)
    unscoped_css, dark_css, light_css = _partition_css_blocks(cleaned)
    raw_vars = _parse_css_vars(unscoped_css)
    if _is_light_preset(base_palette):
        raw_vars.update(_parse_css_vars(light_css))
    else:
        raw_vars.update(_parse_css_vars(dark_css))
    overrides = _resolve_css_vars(raw_vars)
    theme: dict[str, Any] = {"palette": base_palette}
    if overrides:
        theme["palette_overrides"] = overrides
    return theme


def extract_dual_palette_from_css(
    css_text: str,
    base_palette: str = "spectral-navy",
    light_palette: str = "warm-paper",
) -> dict[str, Any]:
    """Extract dark and/or light Markframe theme overrides safely from CSS custom properties."""
    if base_palette not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        raise ValueError(f"unknown base palette {base_palette!r}; expected one of: {valid}")
    if light_palette not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        raise ValueError(f"unknown light palette {light_palette!r}; expected one of: {valid}")
    if _is_light_preset(base_palette):
        raise ValueError(f"dual CSS extraction requires a dark base palette, got light palette {base_palette!r}")
    if not _is_light_preset(light_palette):
        raise ValueError(f"dual CSS extraction requires a light palette for --light-base, got dark palette {light_palette!r}")

    cleaned = re.sub(r"/\*.*?\*/", "", css_text, flags=re.DOTALL)
    unscoped_css, dark_css, light_css = _partition_css_blocks(cleaned)
    base_vars = _parse_css_vars(unscoped_css)
    dark_only_vars = _parse_css_vars(dark_css)
    light_only_vars = _parse_css_vars(light_css)

    base_ov = _resolve_css_vars(base_vars)
    base_is_light = bool(base_ov) and _looks_light_palette(base_ov)

    dark_ov: dict[str, str] = {}
    if dark_only_vars:
        merged_dark = {**base_vars, **dark_only_vars}
        if base_is_light:
            cand_dark = _resolve_css_vars(merged_dark, allowed_names=set(dark_only_vars.keys()))
        else:
            cand_dark = _resolve_css_vars(merged_dark)
        if cand_dark and not _looks_light_palette(cand_dark):
            dark_ov = cand_dark
    elif base_ov and not base_is_light:
        dark_ov = base_ov

    light_ov: dict[str, str] = {}
    if light_only_vars:
        merged_light = {**base_vars, **light_only_vars}
        if base_is_light:
            cand_light = _resolve_css_vars(merged_light)
        else:
            cand_light = _resolve_css_vars(merged_light, allowed_names=set(light_only_vars.keys()))
        if cand_light and not _looks_dark_palette(cand_light):
            light_ov = cand_light
    elif base_ov and base_is_light:
        light_ov = base_ov

    out: dict[str, Any] = {"palette": base_palette}
    if dark_ov:
        out["palette_overrides"] = dark_ov
    if light_ov:
        out["light_palette"] = light_palette
        out["light_palette_overrides"] = light_ov
    return out


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="markframe",
        description="Render webpage-grade, GitHub-safe SVG modules and README layouts.",
        epilog=(
            "subcommands:\n"
            "  render <spec.json>   Render SVGs and README (default when a spec path is passed)\n"
            "  init [repo]          Deterministically scaffold a starter spec.json from repo files\n"
            "  theme --from-css F   Extract a reusable theme JSON from CSS custom properties\n"
            "  preview <spec.json>  Serve a live-reloading GitHub-styled local preview"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("spec", nargs="?", help="Path to markframe JSON spec file.")
    parser.add_argument("-o", "--out", default="./assets", help="Directory for generated SVG files.")
    parser.add_argument("--readme", default=None, help="Optional path to overwrite with generated README.md.")
    parser.add_argument(
        "--update-readme",
        default=None,
        help="Optional path to update non-destructively between markframe start/end HTML comment markers.",
    )
    parser.add_argument(
        "--asset-prefix",
        default="./assets",
        help="Relative path prefix used inside generated README.md (default: ./assets).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate every generated SVG for XML, GitHub safety, and deterministic layout bounds.",
    )
    parser.add_argument(
        "--check-links",
        action="store_true",
        help="Verify local relative URLs and README heading anchors exist.",
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="Optional root directory for --check-links (defaults to README parent or spec directory).",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Check committed SVGs and README match spec.json byte-for-byte without writing files.",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove stale markframe-generated SVGs in --out no longer referenced by spec.json.",
    )
    parser.add_argument(
        "--list-palettes",
        action="store_true",
        help="Print built-in palette names and exit.",
    )
    parser.add_argument(
        "--list-components",
        action="store_true",
        help="Print registered components with their default and supported variants and exit.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser.parse_args(argv)


def _strip_markdown_inline(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[*_~]+", "", text)
    return " ".join(text.split()).strip()


def _fit_single_line(
    text: str,
    max_px: float,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
    letter_spacing: float = 0.0,
) -> str:
    clean = " ".join(text.split()).strip()
    if not clean:
        return ""
    if measure_text_px(clean, font_size, family=family, bold=bold, letter_spacing=letter_spacing) <= max_px:
        return clean
    words = clean.split()
    kept: list[str] = []
    for word in words:
        cand = " ".join([*kept, word])
        if measure_text_px(cand, font_size, family=family, bold=bold, letter_spacing=letter_spacing) <= max_px:
            kept.append(word)
        else:
            break
    if kept:
        return " ".join(kept)
    out = clean
    while len(out) > 1 and measure_text_px(out, font_size, family=family, bold=bold, letter_spacing=letter_spacing) > max_px:
        out = out[:-1]
    return out.strip()


def _fit_wrapped_lines(
    text: str,
    max_px: float,
    max_lines: int,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
) -> list[str]:
    clean = " ".join(text.split()).strip()
    if not clean or max_lines <= 0:
        return []
    # Clamp any single unbreakable token (e.g. long URL or package name) before wrapping.
    safe_words = [
        _fit_single_line(word, max_px, font_size, family=family, bold=bold)
        if measure_text_px(word, font_size, family=family, bold=bold) > max_px
        else word
        for word in clean.split()
    ]
    lines = wrap_text_lines(" ".join(safe_words), max_px, max_lines, font_size, family=family, bold=bold)
    clamped: list[str] = []
    for idx, line in enumerate(lines):
        if measure_text_px(line, font_size, family=family, bold=bold) > max_px:
            fitted = _fit_single_line(line, max_px - 12, font_size, family=family, bold=bold)
            if idx == len(lines) - 1 and fitted and not fitted.endswith((".", "!", "?", "...")):
                candidate = fitted.rstrip(",;:- ") + "..."
                if measure_text_px(candidate, font_size, family=family, bold=bold) <= max_px:
                    fitted = candidate
            line = fitted
        if line:
            clamped.append(line)
    return clamped


def _parse_readme_summary(readme_path: Path) -> tuple[str, str, list[tuple[str, str]]]:
    """Extract (h1_title, first_paragraph, [(h2_title, slug), ...]) from README.md."""
    if not readme_path.is_file():
        return "", "", []
    text = readme_path.read_text(encoding="utf-8", errors="ignore")
    start_idx = text.find(README_START_MARKER)
    end_idx = text.find(README_END_MARKER)
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        text = text[:start_idx] + text[end_idx + len(README_END_MARKER) :]

    h1 = ""
    h2s: list[tuple[str, str]] = []
    heading_counts: dict[str, int] = {}
    para_lines: list[str] = []
    fence_char = ""
    fence_len = 0
    found_para = False

    for raw_line in text.splitlines():
        m_fence = re.match(r"^ {0,3}(`{3,}|~{3,})", raw_line)
        if m_fence:
            marker = m_fence.group(1)
            if not fence_char:
                fence_char, fence_len = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and raw_line[m_fence.end() :].strip() == "":
                fence_char, fence_len = "", 0
            if para_lines:
                found_para = True
            continue
        if fence_char:
            continue
        m_any_h = re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", raw_line)
        if m_any_h:
            hashes, raw_heading = m_any_h.group(1), m_any_h.group(2)
            base_slug = github_heading_slug(raw_heading)
            unique_slug = ""
            if base_slug:
                seen = heading_counts.get(base_slug, 0)
                heading_counts[base_slug] = seen + 1
                unique_slug = base_slug if seen == 0 else f"{base_slug}-{seen}"
            if len(hashes) == 1 and not h1:
                h1 = _strip_markdown_inline(raw_heading)
                continue
            if len(hashes) == 2:
                if para_lines:
                    found_para = True
                heading = _strip_markdown_inline(raw_heading)
                if heading and unique_slug:
                    h2s.append((heading, unique_slug))
                continue
        stripped = raw_line.strip()
        if not found_para:
            if not stripped:
                if para_lines:
                    found_para = True
                continue
            if stripped.startswith(("#", "<", "![", "[![", "---", "***", "|", ">", "- ", "* ")):
                continue
            cleaned = _strip_markdown_inline(stripped)
            if cleaned:
                para_lines.append(cleaned)

    return h1, " ".join(para_lines).strip(), h2s


def _detect_repo_metadata(repo_dir: Path) -> dict[str, Any]:
    """Deterministically inspect repo manifests, docs, gate, and brand marks."""
    stacks: list[str] = []
    pkg_name = ""
    pkg_desc = ""

    cargo = repo_dir / "Cargo.toml"
    if cargo.is_file():
        stacks.append("Rust")
        txt = cargo.read_text(encoding="utf-8", errors="ignore")
        m_n = re.search(r'(?m)^name\s*=\s*"([^"]+)"', txt)
        m_d = re.search(r'(?m)^description\s*=\s*"([^"]+)"', txt)
        if m_n and not pkg_name:
            pkg_name = m_n.group(1).strip()
        if m_d and not pkg_desc:
            pkg_desc = m_d.group(1).strip()

    gomod = repo_dir / "go.mod"
    if gomod.is_file():
        stacks.append("Go")
        txt = gomod.read_text(encoding="utf-8", errors="ignore")
        m_mod = re.search(r"(?m)^module\s+(\S+)", txt)
        if m_mod and not pkg_name:
            pkg_name = m_mod.group(1).rstrip("/").rsplit("/", 1)[-1]

    if (repo_dir / "Package.swift").is_file() or (repo_dir / "app" / "Package.swift").is_file():
        stacks.append("Swift")

    pyproj = repo_dir / "pyproject.toml"
    if pyproj.is_file():
        stacks.append("Python")
        txt = pyproj.read_text(encoding="utf-8", errors="ignore")
        m_n = re.search(r'(?m)^name\s*=\s*"([^"]+)"', txt)
        m_d = re.search(r'(?m)^description\s*=\s*"([^"]+)"', txt)
        if m_n and not pkg_name:
            pkg_name = m_n.group(1).strip()
        if m_d and not pkg_desc:
            pkg_desc = m_d.group(1).strip()

    pkgjson = repo_dir / "package.json"
    if pkgjson.is_file():
        try:
            pj = json.loads(pkgjson.read_text(encoding="utf-8", errors="ignore"))
        except json.JSONDecodeError:
            pj = {}
        if isinstance(pj, dict):
            has_ts = (repo_dir / "tsconfig.json").is_file() or "typescript" in str(pj.get("devDependencies", {}))
            stacks.append("TypeScript" if has_ts else "Node.js")
            if pj.get("name") and not pkg_name:
                pkg_name = str(pj["name"]).rsplit("/", 1)[-1]
            if pj.get("description") and not pkg_desc:
                pkg_desc = str(pj["description"]).strip()

    if not stacks and any(repo_dir.glob("scripts/*.py")):
        stacks.append("Python 3")

    gate_cmd = ""
    if (repo_dir / "hack" / "ci.sh").is_file():
        gate_cmd = "sh hack/ci.sh"
    elif (repo_dir / "Makefile").is_file():
        mk = (repo_dir / "Makefile").read_text(encoding="utf-8", errors="ignore")
        if re.search(r"(?m)^check\s*:", mk):
            gate_cmd = "make check"
        elif re.search(r"(?m)^test\s*:", mk):
            gate_cmd = "make test"

    license_name = ""
    lic_file = repo_dir / "LICENSE"
    if lic_file.is_file():
        lic_txt = lic_file.read_text(encoding="utf-8", errors="ignore")[:400]
        if "Apache License" in lic_txt:
            license_name = "Apache-2.0"
        elif "MIT License" in lic_txt:
            license_name = "MIT"

    return {
        "stacks": stacks,
        "pkg_name": pkg_name,
        "pkg_desc": pkg_desc,
        "gate_cmd": gate_cmd,
        "license": license_name,
    }


def _is_within_dir(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root.resolve())
    except OSError:
        return False


def _discover_brand_mark(repo_dir: Path) -> tuple[Path, bool] | None:
    """Find a valid non-generated brand mark SVG in brand/ or assets/ within repo_dir."""
    resolved_repo = repo_dir.resolve()
    candidates: list[Path] = []
    for folder in (resolved_repo / "brand", resolved_repo / "assets"):
        if folder.is_dir() and _is_within_dir(folder, resolved_repo):
            for svg in sorted(folder.glob("*.svg")):
                if not is_managed_svg_name(svg.name) and _is_within_dir(svg, resolved_repo):
                    candidates.append(svg)
    for svg in candidates:
        try:
            raw = svg.read_text(encoding="utf-8")
            validate_svg(raw, str(svg))
            root = ET.fromstring(raw)
            if not SAFE_VIEWBOX_RE.fullmatch(str(root.attrib.get("viewBox", ""))):
                continue
            fills = {
                (el.attrib.get("fill") or "").strip().lower()
                for el in root.iter()
                if el.attrib.get("fill") and el.attrib.get("fill").strip().lower() not in ("none", "currentcolor")
            }
            has_grad = any(_local_tag(el.tag) in ("linearGradient", "radialGradient") for el in root.iter())
            preserve = has_grad or len(fills) > 1
            if preserve:
                load_mark_artwork({"svg_file": str(svg), "preserve_colors": True})
            else:
                load_mark_geometry({"svg_file": str(svg)})
            return svg, preserve
        except (ValueError, ET.ParseError, OSError):
            continue
    return None


_BRAND_CSS_CANDIDATES: tuple[str, ...] = (
    "brand/tokens.css",
    "brand/theme.css",
    "brand/brand.css",
    "tokens.css",
    "theme.css",
    "brand.css",
    "globals.css",
    "styles/tokens.css",
    "styles/theme.css",
    "styles/globals.css",
    "app/globals.css",
    "src/styles/tokens.css",
    "src/styles/theme.css",
    "src/styles/globals.css",
    "src/index.css",
    "src/app/globals.css",
    "assets/tokens.css",
    "assets/theme.css",
    "docs/tokens.css",
    "docs/theme.css",
)

_MARKFRAME_THEME_REQUIRED_ANY = frozenset(
    {"palette", "palette_overrides", "light_palette", "light_palette_overrides", "extends"}
)
_MARKFRAME_THEME_ALLOWED_KEYS = frozenset(
    {
        "$schema",
        "extends",
        "palette",
        "palette_overrides",
        "light_palette",
        "light_palette_overrides",
        "surface",
        "diagram_preference",
        "auto_wrap",
        "hero",
    }
)


def _extract_css_for_palette(css_text: str, base_palette: str) -> dict[str, Any]:
    if _is_light_preset(base_palette):
        return extract_palette_from_css(css_text, base_palette=base_palette)
    return extract_dual_palette_from_css(css_text, base_palette=base_palette)


def _discover_brand_css(repo_dir: Path, base_palette: str = "spectral-navy") -> tuple[Path, dict[str, Any]] | None:
    """Find the first canonical CSS token stylesheet inside repo_dir yielding Markframe palette overrides."""
    resolved_repo = repo_dir.resolve()
    for rel in _BRAND_CSS_CANDIDATES:
        candidate = resolved_repo / rel
        if not candidate.is_file() or not _is_within_dir(candidate, resolved_repo):
            continue
        try:
            if candidate.stat().st_size > 262_144:
                continue
            css_text = candidate.read_text(encoding="utf-8", errors="ignore")
            extracted = _extract_css_for_palette(css_text, base_palette=base_palette)
        except (OSError, ValueError):
            continue
        if extracted.get("palette_overrides") or extracted.get("light_palette_overrides"):
            return candidate, extracted
    return None


def _discover_brand_theme(repo_dir: Path, spec_out: Path | None) -> str | None:
    """Find a valid Markframe brand/theme.json inside repo_dir and return its relative path from spec_out."""
    resolved_repo = repo_dir.resolve()
    candidate = resolved_repo / "brand" / "theme.json"
    if not candidate.is_file() or not _is_within_dir(candidate, resolved_repo):
        return None
    resolved_cand = candidate.resolve()
    if spec_out is not None:
        resolved_out = spec_out.resolve()
        if resolved_out == resolved_cand:
            return None
        if not _is_within_dir(resolved_out.parent, resolved_repo):
            return None
    try:
        raw_data = json.loads(resolved_cand.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(raw_data, dict):
        return None
    keys = set(raw_data.keys())
    if not (keys & _MARKFRAME_THEME_REQUIRED_ANY) or not keys.issubset(_MARKFRAME_THEME_ALLOWED_KEYS):
        return None
    try:
        loaded = load_spec(resolved_cand)
        resolve_palette(loaded)
        if loaded.get("light_palette") is not None:
            resolve_palette(loaded, palette_key="light_palette", overrides_key="light_palette_overrides")
        if validate_layout(loaded):
            return None
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    spec_dir = spec_out.resolve().parent if spec_out is not None else resolved_repo
    try:
        return Path(os.path.relpath(resolved_cand, spec_dir)).as_posix()
    except ValueError:
        return None


def scaffold_spec_from_repo(
    repo_dir: Path,
    palette: str = "spectral-navy",
    extends: str | None = None,
    spec_out: Path | None = None,
    from_css: Path | None = None,
) -> dict[str, Any]:
    """Deterministically build a layout- and link-valid starter spec.json from a repo."""
    resolved_repo = repo_dir.resolve()
    meta = _detect_repo_metadata(resolved_repo)
    h1, first_para, h2s = _parse_readme_summary(resolved_repo / "README.md")

    project_name = h1 or meta["pkg_name"] or resolved_repo.name
    stacks: list[str] = meta["stacks"]
    gate_cmd: str = meta["gate_cmd"]
    license_name: str = meta["license"]

    mark_info = _discover_brand_mark(resolved_repo)
    has_lockup = mark_info is not None
    left_max_w = 480
    header_max_w = (516 - 86) if has_lockup else 480

    eyebrow_parts = [s.upper() for s in stacks[:2]] or ["REPOSITORY"]
    if license_name:
        eyebrow_parts.append(license_name.upper())
    eyebrow = _fit_single_line(
        "  ·  ".join(eyebrow_parts),
        header_max_w,
        10.5 if has_lockup else 11.0,
        family="mono",
        bold=True,
        letter_spacing=1.4 if has_lockup else 1.5,
    )

    hl_size = 29 if has_lockup else 30
    headline = _fit_wrapped_lines(project_name, left_max_w, 2, hl_size, family="serif", bold=True)
    if not headline:
        headline = [_fit_single_line(resolved_repo.name, left_max_w, hl_size, family="serif", bold=True)]

    raw_desc = first_para or meta["pkg_desc"] or f"Self-contained documentation and tooling for {project_name}."
    subtitle = _fit_wrapped_lines(raw_desc, left_max_w, 2, 13.5, family="sans")

    chip_candidates: list[tuple[str, str]] = []
    accents = ("cyan", "blue", "violet", "teal")
    for idx, st in enumerate(stacks[:2]):
        chip_candidates.append((st, accents[idx]))
    if gate_cmd:
        chip_candidates.append((gate_cmd, "teal"))
    elif license_name:
        chip_candidates.append((license_name, "violet"))
    if not chip_candidates:
        chip_candidates.append(("Local First", "cyan"))

    chips: list[dict[str, str]] = []
    used_w = 0
    for label, acc in chip_candidates[:3]:
        cw = chip_width({"label": label})
        next_w = used_w + (10 if chips else 0) + cw
        if 36 + next_w <= 516:
            chips.append({"label": label, "accent": acc})
            used_w = next_w

    status_text = _fit_single_line(
        f"gate: {gate_cmd}" if gate_cmd else "layout: verified  ·  svg: safe",
        231,
        10.0,
        family="mono",
    )
    center_title = _fit_single_line(project_name.upper(), 72, 10.5, family="mono", bold=True)
    hero: dict[str, Any] = {
        "eyebrow": eyebrow,
        "headline": headline,
        "subtitle": subtitle,
        "alt": f"{project_name} -- {' '.join(headline)}",
        "chips": chips,
        "schematic": {
            "title": "PROJECT OVERVIEW",
            "left": {"title": "SRC", "sub": (stacks[0].lower() if stacks else "code")[:10]},
            "center": {"title": center_title or "CORE", "sub1": "verified", "sub2": "local"},
            "right": {"title": "OUT", "sub": "ready"},
            "status": status_text,
            "status_accent": "teal",
        },
    }

    if mark_info is not None:
        mark_svg, preserve_colors = mark_info
        spec_dir = spec_out.resolve().parent if spec_out is not None else resolved_repo
        try:
            rel_mark = Path(os.path.relpath(mark_svg.resolve(), spec_dir)).as_posix()
        except ValueError:
            rel_mark = str(mark_svg.resolve())
        hero["wordmark"] = _fit_single_line(project_name, header_max_w, 16, family="mono", bold=True, letter_spacing=0.4)
        mark_obj: dict[str, Any] = {"svg_file": rel_mark}
        if preserve_colors:
            mark_obj["preserve_colors"] = True
        else:
            mark_obj["fill"] = "#ffffff"
        hero["mark"] = mark_obj

    nav: list[dict[str, str]] = []
    nav_accents = ("cyan", "teal", "blue", "violet", "amber")
    canonical_docs = [
        ("Design", "docs/DESIGN.md"),
        ("Phases", "docs/PHASES.md"),
        ("Roadmap", "ROADMAP.md"),
        ("Docs", "docs/README.md"),
        ("Contributing", "CONTRIBUTING.md"),
        ("Skill", "SKILL.md"),
    ]
    used_nav_urls: set[str] = set()
    used_nav_slugs: set[str] = set()
    for label, rel_path in canonical_docs:
        if len(nav) >= 4:
            break
        item_slug = slugify(label)
        if (resolved_repo / rel_path).exists() and item_slug not in used_nav_slugs:
            nav.append({"label": label, "url": f"./{rel_path}", "accent": nav_accents[len(nav) % len(nav_accents)]})
            used_nav_urls.add(f"./{rel_path}")
            used_nav_slugs.add(item_slug)
    for heading, slug in h2s:
        if len(nav) >= 4:
            break
        url = f"#{slug}"
        if url in used_nav_urls:
            continue
        short_label = _fit_single_line(heading, 140, 12.0, family="sans")
        if not short_label:
            continue
        item_slug = slugify(short_label)
        if item_slug in used_nav_slugs or item_slug.endswith("-light"):
            continue
        nav.append({"label": short_label, "url": url, "accent": nav_accents[len(nav) % len(nav_accents)]})
        used_nav_urls.add(url)
        used_nav_slugs.add(item_slug)

    while nav and (sum(nav_pill_width(item) for item in nav) + 6 * max(0, len(nav) - 1)) > 860:
        nav.pop()

    dir_catalog = [
        ("src", "CORE SOURCE", "Source Implementation", "Core modules, entrypoints, and domain logic."),
        ("cmd", "CLI ENTRYPOINTS", "Command Binaries", "Executable commands and CLI argument wiring."),
        ("pkg", "PACKAGES", "Reusable Packages", "Shared internal libraries and exported interfaces."),
        ("scripts", "TOOLING", "Automation & Scripts", "Zero-dependency build, render, and helper scripts."),
        ("docs", "DOCUMENTATION", "Guides & Architecture", "Design notes, quickstart guides, and references."),
        ("tests", "VERIFICATION", "Automated Test Suite", "Unit and integration tests pinning core behavior."),
        ("examples", "EXAMPLES", "Runnable Examples", "Sample configurations and reference walkthroughs."),
        ("app", "APPLICATION", "Desktop / App Shell", "User-facing application workspace and views."),
        ("rules", "RULE PACKS", "Declarative Rules", "Structured rule definitions and data tables."),
        ("crates", "RUST CRATES", "Workspace Crates", "Modular Rust crates and native library targets."),
    ]
    cards: list[dict[str, Any]] = []
    used_card_slugs: set[str] = set()
    for dname, eyebrow_txt, title_txt, desc_txt in dir_catalog:
        if len(cards) >= 4:
            break
        dpath = resolved_repo / dname
        if not dpath.is_dir():
            continue
        c_slug = slugify(dname)
        if c_slug in used_card_slugs:
            continue
        entries = [p for p in dpath.iterdir() if not p.name.startswith(".")]
        footer = _fit_single_line(
            f"{dname.upper()}/  ·  {len(entries)} item{'s' if len(entries) != 1 else ''}",
            378,
            10.5,
            family="mono",
        )
        cards.append(
            {
                "slug": c_slug,
                "eyebrow": eyebrow_txt,
                "title": _fit_single_line(title_txt, 378, 19, family="serif", bold=True),
                "url": f"./{dname}/",
                "accent": nav_accents[len(cards) % len(nav_accents)],
                "lines": _fit_wrapped_lines(desc_txt, 378, 2, 12.5, family="sans"),
                "footer": footer,
            }
        )
        used_card_slugs.add(c_slug)

    if len(cards) < 2:
        for heading, slug in h2s:
            if len(cards) >= 2:
                break
            c_slug = slugify(slug)
            if c_slug in used_card_slugs or c_slug.endswith("-light"):
                continue
            cards.append(
                {
                    "slug": c_slug,
                    "eyebrow": "SECTION",
                    "title": _fit_single_line(heading, 378, 19, family="serif", bold=True),
                    "url": f"#{slug}",
                    "accent": nav_accents[len(cards) % len(nav_accents)],
                    "lines": _fit_wrapped_lines(f"Jump directly to the {heading} section in README.md.", 378, 2, 12.5, family="sans"),
                    "footer": _fit_single_line(f"README  ·  #{slug}", 378, 10.5, family="mono"),
                }
            )
            used_card_slugs.add(c_slug)

    if len(cards) == 3:
        cards = cards[:2]

    spec: dict[str, Any] = {
        "$schema": "https://raw.githubusercontent.com/grassclaw/markframe/main/spec.schema.json",
    }
    if extends and from_css is not None:
        raise ValueError("--extends and --from-css are mutually exclusive")
    if extends:
        spec["extends"] = extends
    elif from_css is not None:
        css_text = from_css.read_text(encoding="utf-8")
        extracted = _extract_css_for_palette(css_text, base_palette=palette)
        spec.update(extracted)
    else:
        auto_theme = _discover_brand_theme(resolved_repo, spec_out)
        if auto_theme:
            spec["extends"] = auto_theme
        else:
            auto_css = _discover_brand_css(resolved_repo, base_palette=palette)
            if auto_css is not None:
                _, extracted = auto_css
                spec.update(extracted)
            else:
                spec["palette"] = palette
    spec["hero"] = hero
    if nav:
        spec["nav"] = nav
    if cards:
        spec["cards"] = cards
    spec["attribution"] = False
    spec["divider"] = True
    return spec


def _spec_watch_paths(spec_path: Path) -> list[Path]:
    paths: list[Path] = [spec_path.resolve()]
    try:
        spec, deps = load_spec_with_deps(spec_path)
        paths = list(deps)
        hero = spec.get("hero")
        if isinstance(hero, dict) and isinstance(hero.get("mark"), dict):
            svg_file = hero["mark"].get("svg_file")
            if svg_file:
                p = Path(str(svg_file))
                if not p.is_absolute():
                    p = (spec_path.resolve().parent / p).resolve()
                paths.append(p)
    except (ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError, OSError):
        pass
    return paths


def _watch_fingerprint(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted({str(x) for x in paths}):
        path = Path(p)
        try:
            st = path.stat()
            h.update(f"{p}:{st.st_mtime_ns}:{st.st_size}\n".encode("utf-8"))
        except OSError:
            h.update(f"{p}:missing\n".encode("utf-8"))
    return h.hexdigest()[:16]


def _render_preview_footer_line(line: str) -> str:
    """Safely render a single Markdown footer line to escaped HTML for preview."""
    stripped = line.strip()
    is_sub = False
    m_sub = re.fullmatch(r"<sub>(.*)</sub>", stripped, flags=re.IGNORECASE | re.DOTALL)
    if m_sub:
        is_sub = True
        stripped = m_sub.group(1)

    escaped = esc(stripped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)

    def _safe_md_link(match: re.Match[str]) -> str:
        label_html = match.group(1)
        raw_url = match.group(2).replace("&amp;", "&").replace("&quot;", '"')
        if not is_safe_url(raw_url):
            return label_html
        return f'<a href="{esc(raw_url)}">{label_html}</a>'

    escaped = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _safe_md_link, escaped)
    if is_sub:
        return f"<sub>{escaped}</sub>"
    return escaped


def _render_preview_bold_and_links(text: str) -> str:
    """Safely render Markdown links and **bold** without corrupting href attributes."""
    link_re = re.compile(r"\[((?:\\.|[^\]\\])+)\]\(([^)\s]+)\)")
    sentinel = "\x00MFLINK"
    while sentinel in text:
        sentinel += "_"
    links: list[str] = []

    def _decode_cell_entities(seg: str) -> str:
        return (
            seg.replace("&#92;", "\\")
            .replace("&#124;", "|")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
        )

    def _stash_link(match: re.Match[str]) -> str:
        raw_label = _decode_cell_entities(re.sub(r"\\([\\\[\]])", r"\1", match.group(1)))
        label_html = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", esc(raw_label))
        raw_url = match.group(2)
        idx = len(links)
        if is_safe_url(raw_url):
            links.append(f'<a href="{esc(raw_url)}">{label_html}</a>')
        else:
            links.append(label_html)
        return f"{sentinel}{idx}\x00"

    work = link_re.sub(_stash_link, text)
    escaped = esc(_decode_cell_entities(work))
    bolded = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    if not links:
        return bolded
    token_re = re.compile(re.escape(sentinel) + r"(\d+)\x00")
    return token_re.sub(lambda m: links[int(m.group(1))], bolded)


def _render_preview_inline_md(text: str) -> str:
    """Safely render inline Markdown (CommonMark code spans, **bold**, [label](url)) to HTML."""
    runs = [(m.start(), m.end() - m.start()) for m in re.finditer(r"`+", text)]
    spans: list[tuple[int, int, int]] = []
    idx = 0
    while idx < len(runs):
        start_pos, run_len = runs[idx]
        close_idx = idx + 1
        while close_idx < len(runs) and runs[close_idx][1] != run_len:
            close_idx += 1
        if close_idx < len(runs):
            end_pos = runs[close_idx][0] + runs[close_idx][1]
            spans.append((start_pos, end_pos, run_len))
            idx = close_idx + 1
        else:
            idx += 1

    out: list[str] = []
    cursor = 0
    for start_pos, end_pos, run_len in spans:
        if start_pos > cursor:
            out.append(_render_preview_bold_and_links(text[cursor:start_pos]))
        inner = text[start_pos + run_len : end_pos - run_len]
        if len(inner) >= 2 and inner.startswith(" ") and inner.endswith(" ") and inner.strip():
            inner = inner[1:-1]
        out.append(f"<code>{esc(inner)}</code>")
        cursor = end_pos
    if cursor < len(text):
        out.append(_render_preview_bold_and_links(text[cursor:]))
    return "".join(out)


def _split_gfm_row(line: str) -> list[str]:
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    cells: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(inner)
    while i < n:
        if inner[i] == "\\" and i + 1 < n and inner[i + 1] == "|":
            buf.append("|")
            i += 2
        elif inner[i] == "|":
            cells.append("".join(buf).strip())
            buf = []
            i += 1
        else:
            buf.append(inner[i])
            i += 1
    cells.append("".join(buf).strip())
    return cells


def _render_preview_native_md(md_text: str) -> str:
    """Safely render native GFM component output into GitHub-styled preview HTML."""
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if not stripped:
            i += 1
            continue
        m_fence = re.match(r"^ {0,3}(`{3,})(.*)$", raw)
        if m_fence and "`" not in m_fence.group(2):
            fence_len = len(m_fence.group(1))
            lang = m_fence.group(2).strip()
            code_lines: list[str] = []
            i += 1
            close_re = re.compile(r"^ {0,3}`{" + str(fence_len) + r",}[ \t]*$")
            while i < len(lines) and not close_re.fullmatch(lines[i]):
                code_lines.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1
            lang_badge = f'<div class="mf-code-lang">{esc(lang)}</div>' if lang else ""
            out.append(f'<div class="mf-code-wrap">{lang_badge}<pre><code>{esc(chr(10).join(code_lines))}</code></pre></div>')
            continue
        m_anchor = re.fullmatch(r'<a id="([a-z0-9][a-z0-9_-]*)"></a>', stripped)
        if m_anchor:
            out.append(f'<a id="{m_anchor.group(1)}"></a>')
            i += 1
            continue
        m_sub = re.fullmatch(r"<sub>(.*)</sub>", stripped, flags=re.IGNORECASE)
        if m_sub:
            sub_inner = m_sub.group(1).replace("&lt;", "<").replace("&gt;", ">")
            out.append(f"<p><sub>{_render_preview_inline_md(sub_inner)}</sub></p>")
            i += 1
            continue
        m_hdr = re.match(r"^(#{1,3})\s+(.+)$", stripped)
        if m_hdr:
            lvl = len(m_hdr.group(1))
            out.append(f"<h{lvl}>{_render_preview_inline_md(m_hdr.group(2))}</h{lvl}>")
            i += 1
            continue
        if stripped.startswith(">"):
            q_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip()[1:].lstrip())
                i += 1
            alert_kind = ""
            if q_lines:
                m_alert = re.fullmatch(r"\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]", q_lines[0], flags=re.IGNORECASE)
                if m_alert:
                    alert_kind = m_alert.group(1).lower()
                    q_lines = q_lines[1:]
            body_html = "".join(f"<p>{_render_preview_inline_md(ql)}</p>" for ql in q_lines if ql)
            if alert_kind:
                out.append(
                    f'<div class="mf-alert mf-alert-{alert_kind}">'
                    f'<div class="mf-alert-title">{esc(alert_kind.upper())}</div>{body_html}</div>'
                )
            else:
                out.append(f"<blockquote>{body_html}</blockquote>")
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.fullmatch(r"\|?[\s:\-|]+\|?", lines[i + 1].strip()):
            hdr_cells = _split_gfm_row(lines[i])
            sep_cells = _split_gfm_row(lines[i + 1])
            aligns: list[str] = []
            for sc in sep_cells:
                s = sc.strip()
                if s.startswith(":") and s.endswith(":"):
                    aligns.append("center")
                elif s.endswith(":"):
                    aligns.append("right")
                else:
                    aligns.append("left")
            i += 2
            body_rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                body_rows.append(_split_gfm_row(lines[i]))
                i += 1
            th_html = "".join(
                f'<th style="text-align:{aligns[ci] if ci < len(aligns) else "left"}">{_render_preview_inline_md(hc)}</th>'
                for ci, hc in enumerate(hdr_cells)
            )
            tr_html_list: list[str] = []
            for rcells in body_rows:
                tds = "".join(
                    f'<td style="text-align:{aligns[ci] if ci < len(aligns) else "left"}">{_render_preview_inline_md(c)}</td>'
                    for ci, c in enumerate(rcells)
                )
                tr_html_list.append(f"<tr>{tds}</tr>")
            out.append(f'<table><thead><tr>{th_html}</tr></thead><tbody>{"".join(tr_html_list)}</tbody></table>')
            continue
        if stripped.startswith("- "):
            items: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(f"<li>{_render_preview_inline_md(lines[i].strip()[2:])}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue
        out.append(f"<p>{_render_preview_inline_md(stripped)}</p>")
        i += 1
    return "\n".join(out)


def _render_preview_body(
    spec: dict[str, Any],
    svgs: dict[str, str],
    standalone: bool,
    version_token: str,
) -> str:
    """Build sanitized HTML preview sections directly from validated SVGs and spec."""
    has_light = _has_light_mode(spec)

    def asset_uri(fname: str) -> str | None:
        if fname not in svgs:
            return None
        if standalone:
            b64 = base64.b64encode(svgs[fname].encode("utf-8")).decode("ascii")
            return f"data:image/svg+xml;base64,{b64}"
        return f"/assets/{esc(fname)}?v={esc(version_token)}"

    def preview_img(fname: str, alt: str, width: str | None = None) -> str:
        dark_uri = asset_uri(fname)
        if dark_uri is None:
            return f'<span class="mf-missing">[blocked invalid SVG: {esc(fname)}]</span>'
        w_attr = f' width="{width}"' if width else ""
        img = f'<img src="{dark_uri}"{w_attr} alt="{esc(alt)}"/>'
        if not has_light:
            return img
        light_uri = asset_uri(_light_svg_name(fname))
        if light_uri is None:
            return img
        return (
            "<picture>"
            f'<source data-mf-theme="dark" media="(prefers-color-scheme: dark)" srcset="{dark_uri}"/>'
            f'<source data-mf-theme="light" media="(prefers-color-scheme: light)" srcset="{light_uri}"/>'
            f"{img}"
            "</picture>"
        )

    def wrap_link(html_inner: str, url: Any) -> str:
        if url and is_safe_url(str(url)):
            return f'<a href="{esc(str(url))}">{html_inner}</a>'
        return html_inner

    def preview_table(table: dict[str, Any], fname: str) -> str:
        if resolve_variant("table", table) == "native":
            return _render_preview_native_md(render_table_native(table))
        img = preview_img(fname, derive_table_alt(table), width="100%")
        html = f'<p align="center">\n  {wrap_link(img, table.get("url"))}\n</p>'
        if table.get("copy_fallback"):
            fallback_html = _render_preview_native_md(render_table_native(table))
            html += f"\n<details><summary>Copy as Markdown</summary>{fallback_html}</details>"
        return html

    try:
        diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))
    except ValueError:
        diagram_pref = None

    def preview_diagram(diag: dict[str, Any], fname: str) -> str:
        effective = resolve_diagram_variant(diag, preference=diagram_pref)
        if effective == "native":
            return _render_preview_native_md(render_diagram_native(diag))
        img = preview_img(fname, derive_diagram_alt(diag), width="100%")
        html = f'<p align="center">\n  {wrap_link(img, diag.get("url"))}\n</p>'
        if diag.get("interactive"):
            shape_hint = "layers" if effective == "layers" else "nodes"
            fallback_html = _render_preview_native_md(
                render_diagram_native(diag, include_caption=False, shape_hint=shape_hint)
            )
            html += f"\n<details><summary>Interactive diagram (Mermaid)</summary>{fallback_html}</details>"
        return html

    def preview_code(code: dict[str, Any], fname: str) -> str:
        variant = resolve_variant("code", code)
        if variant == "native":
            return _render_preview_native_md(render_code_native(code))
        img = preview_img(fname, derive_code_alt(code), width="100%")
        html = f'<p align="center">\n  {wrap_link(img, code.get("url"))}\n</p>'
        if code.get("copy_fallback"):
            if variant == "terminal":
                fallback_html = _render_preview_native_md(render_code_native(code, commands_only=True))
                summary = "Copy runnable commands"
            else:
                fallback_html = _render_preview_native_md(render_code_native(code))
                summary = "Copy code"
            html += f"\n<details><summary>{summary}</summary>{fallback_html}</details>"
        return html

    def preview_cards(cards_list: list[Any], block_prefix: str = "", variant: str = "boxed") -> str:
        valid_cards = [c for c in cards_list if isinstance(c, dict)]
        if variant == "native":
            return _render_preview_native_md(render_cards_native(valid_cards))
        rows: list[str] = []
        for idx in range(0, len(valid_cards), 2):
            pair = valid_cards[idx : idx + 2]
            cells = []
            for card in pair:
                slug = slugify(card.get("slug") or str(card.get("title", "card")))
                fname = f"card-{block_prefix}{slug}.svg"
                alt = str(card.get("alt") or card.get("title", "Card"))
                cells.append("  " + wrap_link(preview_img(fname, alt, width="48.8%"), card.get("url")))
            rows.append("&nbsp;\n".join(cells))
        return '<p align="center">\n' + "\n  <br/>\n".join(rows) + "\n</p>"

    sections: list[str] = []
    if "hero" in spec and isinstance(spec["hero"], dict):
        hero = spec["hero"]
        if resolve_variant("hero", hero) == "native":
            sections.append(_render_preview_native_md(render_hero_native(hero)))
        else:
            img = preview_img("hero.svg", derive_hero_alt(hero), width="100%")
            sections.append(f'<p align="center">\n  {wrap_link(img, hero.get("url"))}\n</p>')

    nav_items = spec.get("nav", [])
    nav_variant = resolve_variant("nav", None, explicit=spec.get("nav_variant"))
    if isinstance(nav_items, list) and nav_items:
        if nav_variant == "native":
            sections.append(f'<p align="center">{_render_preview_inline_md(render_nav_native(nav_items))}</p>')
        else:
            pills = []
            for item in nav_items:
                if not isinstance(item, dict) or not str(item.get("label", "")).strip():
                    continue
                fname = f"nav-{slugify(item.get('slug') or str(item['label']))}.svg"
                pills.append("  " + wrap_link(preview_img(fname, str(item["label"])), item.get("url")))
            if pills:
                sections.append('<p align="center">\n' + "&nbsp;\n".join(pills) + "\n</p>")

    if "stats" in spec and isinstance(spec["stats"], dict):
        stats = spec["stats"]
        if resolve_variant("stats", stats) == "native":
            sections.append(_render_preview_native_md(render_stats_native(stats)))
        else:
            img = preview_img("stats.svg", derive_stats_alt(stats), width="100%")
            sections.append(f'<p align="center">\n  {wrap_link(img, stats.get("url"))}\n</p>')

    if "feature" in spec and isinstance(spec["feature"], dict):
        feat = spec["feature"]
        if resolve_variant("feature", feat) == "native":
            sections.append(_render_preview_native_md(render_feature_native(feat)))
        else:
            alt = str(feat.get("alt") or feat.get("title", "Featured work"))
            img = preview_img("feature.svg", alt, width="100%")
            sections.append(f'<p align="center">\n  {wrap_link(img, feat.get("url"))}\n</p>')

    if "diagram" in spec and isinstance(spec["diagram"], dict):
        sections.append(preview_diagram(spec["diagram"], "diagram.svg"))

    if "callout" in spec and isinstance(spec["callout"], dict):
        callout = spec["callout"]
        if resolve_variant("callout", callout) == "native":
            sections.append(_render_preview_native_md(render_callout_native(callout)))
        else:
            img = preview_img("callout.svg", derive_callout_alt(callout), width="100%")
            sections.append(f'<p align="center">\n  {wrap_link(img, callout.get("url"))}\n</p>')

    if "table" in spec and isinstance(spec["table"], dict):
        sections.append(preview_table(spec["table"], "table.svg"))

    if "code" in spec and isinstance(spec["code"], dict):
        sections.append(preview_code(spec["code"], "code.svg"))

    sec_items = spec.get("sections", [])
    if isinstance(sec_items, list):
        for sec in sec_items:
            if not isinstance(sec, dict):
                continue
            if resolve_variant("section", sec) == "native":
                sections.append(_render_preview_native_md(render_section_native(sec)))
            else:
                slug_raw = sec.get("slug")
                slug_src = slug_raw if (isinstance(slug_raw, str) and slug_raw.strip()) else (_opt_str(sec.get("title")) or "section")
                fname = f"section-{slugify(slug_src)}.svg"
                img = preview_img(fname, derive_section_alt(sec), width="100%")
                sec_anchor = resolve_section_anchor(sec)
                prefix_anchor = f'<a id="{sec_anchor}"></a>\n' if sec_anchor else ""
                sections.append(f'{prefix_anchor}<p align="center">\n  {wrap_link(img, sec.get("url"))}\n</p>')

    cards = spec.get("cards", [])
    cards_variant = resolve_variant("cards", None, explicit=spec.get("cards_variant"))
    if isinstance(cards, list) and cards:
        sections.append(preview_cards(cards, variant=cards_variant))

    blocks = spec.get("blocks")
    if isinstance(blocks, dict) and blocks:
        sections.append('<div class="mf-blocks-hdr">Named mid-README blocks</div>')
        for bid, block in blocks.items():
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            sections.append(f'<div class="mf-slot-tag">&lt;!-- markframe:block:{esc(str(bid))} --&gt;</div>')
            if btype == "stats":
                if resolve_variant("stats", block) == "native":
                    sections.append(_render_preview_native_md(render_stats_native(block)))
                else:
                    img = preview_img(f"stats-{bid}.svg", derive_stats_alt(block), width="100%")
                    sections.append(f'<p align="center">\n  {wrap_link(img, block.get("url"))}\n</p>')
            elif btype == "section":
                if resolve_variant("section", block) == "native":
                    sections.append(_render_preview_native_md(render_section_native(block)))
                else:
                    img = preview_img(f"section-{bid}.svg", derive_section_alt(block), width="100%")
                    sec_anchor = resolve_section_anchor(block)
                    prefix_anchor = f'<a id="{sec_anchor}"></a>\n' if sec_anchor else ""
                    sections.append(f'{prefix_anchor}<p align="center">\n  {wrap_link(img, block.get("url"))}\n</p>')
            elif btype == "diagram":
                sections.append(preview_diagram(block, f"diagram-{bid}.svg"))
            elif btype == "callout":
                if resolve_variant("callout", block) == "native":
                    sections.append(_render_preview_native_md(render_callout_native(block)))
                else:
                    img = preview_img(f"callout-{bid}.svg", derive_callout_alt(block), width="100%")
                    sections.append(f'<p align="center">\n  {wrap_link(img, block.get("url"))}\n</p>')
            elif btype == "table":
                sections.append(preview_table(block, f"table-{bid}.svg"))
            elif btype == "code":
                sections.append(preview_code(block, f"code-{bid}.svg"))
            elif btype == "feature":
                if resolve_variant("feature", block) == "native":
                    sections.append(_render_preview_native_md(render_feature_native(block)))
                else:
                    alt = str(block.get("alt") or block.get("title", "Featured work"))
                    img = preview_img(f"feature-{bid}.svg", alt, width="100%")
                    sections.append(f'<p align="center">\n  {wrap_link(img, block.get("url"))}\n</p>')
            elif btype == "cards" and isinstance(block.get("cards"), list):
                bvar = resolve_variant("cards", block)
                sections.append(preview_cards(block["cards"], block_prefix=f"{bid}-", variant=bvar))

    footer_lines: list[str] = [str(line) for line in (spec.get("footer_lines") or [])]
    if spec.get("attribution", True):
        footer_lines.append("<sub>Built with [markframe](https://github.com/grassclaw/markframe)</sub>")

    if footer_lines:
        rendered_footer = "\n".join(f"<p>{_render_preview_footer_line(line)}</p>" for line in footer_lines)
        sections.append(f'<hr/>\n<div align="center">\n{rendered_footer}\n</div>')
    elif spec.get("divider", False):
        sections.append("<hr/>")

    return "\n\n".join(sections)


def build_preview_html(
    spec_path: Path,
    standalone: bool = False,
    version_token: str = "0",
) -> tuple[str, dict[str, str]]:
    """Build a GitHub-styled HTML preview page and validated in-memory SVG map."""
    safe_svgs: dict[str, str] = {}
    diagnostics: list[str] = []
    body_html = ""
    title_label = spec_path.name
    has_light = False

    try:
        spec = load_spec(spec_path)
        diagnostics = validate_layout(spec)
        raw_svgs, _ = render_bundle(
            spec,
            asset_prefix="/assets",
            check=False,
            base_dir=spec_path.resolve().parent,
        )
        has_light = _has_light_mode(spec)
        for fname, svg_text in raw_svgs.items():
            try:
                validate_svg(svg_text, fname)
                safe_svgs[fname] = svg_text
            except ValueError as exc:
                diagnostics.append(str(exc))

        body_html = _render_preview_body(spec, safe_svgs, standalone=standalone, version_token=version_token)
    except (ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError, OSError) as exc:
        diagnostics.append(f"{type(exc).__name__}: {exc}")

    if diagnostics:
        items = "".join(f"<li>{esc(err)}</li>" for err in diagnostics)
        diag_html = f'<div class="mf-diag mf-diag-err"><strong>Layout / Validation Issues ({len(diagnostics)})</strong><ul>{items}</ul></div>'
    else:
        diag_html = f'<div class="mf-diag mf-diag-ok"><strong>All checks passing</strong> &middot; {len(safe_svgs)} SVG module(s) &middot; GitHub-safe XML &amp; pixel bounds verified</div>'

    poll_script = (
        ""
        if standalone
        else f"""<script>
let currentVersion = {json.dumps(version_token)};
setInterval(async () => {{
  try {{
    const res = await fetch('/api/version', {{ cache: 'no-store' }});
    if (!res.ok) return;
    const data = await res.json();
    if (data.version && data.version !== currentVersion) location.reload();
  }} catch (_) {{}}
}}, 600);
</script>"""
    )

    light_badge = ' <span style="color:var(--muted)">(dark + light)</span>' if has_light else ""
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>markframe preview -- {esc(title_label)}</title>
<style>
  :root {{ --canvas: #0d1117; --chrome: #161b22; --line: #30363d; --ink: #e6edf3; --muted: #8b949e; }}
  body[data-theme="dimmed"] {{ --canvas: #22272e; --chrome: #2d333b; --line: #444c56; --ink: #adbac7; --muted: #768390; }}
  body[data-theme="light"] {{ --canvas: #ffffff; --chrome: #f6f8fa; --line: #d0d7de; --ink: #1f2328; --muted: #656d76; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--canvas); color: var(--ink); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
  .mf-bar {{ position: sticky; top: 0; z-index: 10; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; padding: 10px 16px; background: var(--chrome); border-bottom: 1px solid var(--line); font-size: 12px; }}
  .mf-group {{ display: flex; gap: 6px; align-items: center; }}
  .mf-bar button {{ background: transparent; color: var(--ink); border: 1px solid var(--line); border-radius: 6px; padding: 4px 10px; cursor: pointer; font-size: 12px; }}
  .mf-bar button.active {{ border-color: #58a6ff; color: #58a6ff; }}
  .mf-wrap {{ margin: 24px auto; padding: 0 16px 48px; max-width: 928px; transition: max-width 0.15s ease; }}
  .mf-wrap[data-width="640"] {{ max-width: 672px; }}
  .mf-wrap[data-width="390"] {{ max-width: 422px; }}
  .markdown-body {{ border: 1px solid var(--line); border-radius: 8px; padding: 24px 32px; background: var(--canvas); }}
  .markdown-body p {{ margin: 0 0 16px; }}
  .markdown-body img {{ max-width: 100%; height: auto; vertical-align: middle; }}
  .markdown-body hr {{ border: 0; border-top: 1px solid var(--line); margin: 20px 0; }}
  .markdown-body a {{ color: #58a6ff; text-decoration: none; }}
  .markdown-body h1, .markdown-body h2, .markdown-body h3 {{ margin: 18px 0 10px; line-height: 1.3; }}
  .markdown-body h1 {{ font-size: 1.75em; padding-bottom: 6px; border-bottom: 1px solid var(--line); }}
  .markdown-body h2 {{ font-size: 1.35em; padding-bottom: 5px; border-bottom: 1px solid var(--line); }}
  .markdown-body table {{ width: 100%; border-collapse: collapse; margin: 12px 0 16px; font-size: 13.5px; }}
  .markdown-body th, .markdown-body td {{ border: 1px solid var(--line); padding: 6px 12px; }}
  .markdown-body tbody tr:nth-child(2n) {{ background: var(--chrome); }}
  .markdown-body code {{ background: var(--chrome); padding: 2px 5px; border-radius: 4px; font-size: 86%; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
  .markdown-body pre {{ background: var(--chrome); border: 1px solid var(--line); border-radius: 6px; padding: 12px 14px; overflow-x: auto; margin: 0 0 14px; }}
  .markdown-body pre code {{ background: transparent; padding: 0; font-size: 12.5px; }}
  .mf-code-lang {{ font-size: 10.5px; color: var(--muted); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; margin-bottom: 4px; text-transform: uppercase; }}
  .mf-alert {{ border-left: 3.5px solid #58a6ff; padding: 8px 14px; margin: 12px 0 16px; background: var(--chrome); border-radius: 0 6px 6px 0; }}
  .mf-alert-tip {{ border-left-color: #3fb950; }}
  .mf-alert-important {{ border-left-color: #a371f7; }}
  .mf-alert-warning {{ border-left-color: #d29922; }}
  .mf-alert-caution {{ border-left-color: #f85149; }}
  .mf-alert-title {{ font-size: 11.5px; font-weight: 700; letter-spacing: 0.06em; margin-bottom: 4px; }}
  .markdown-body details {{ margin: 8px 0 16px; border: 1px solid var(--line); border-radius: 6px; padding: 8px 12px; overflow-x: auto; }}
  .markdown-body summary {{ cursor: pointer; font-size: 12.5px; color: var(--muted); }}
  .mf-missing {{ display: inline-block; padding: 8px 12px; border: 1px dashed #f85149; border-radius: 6px; color: #f85149; font-size: 12px; }}
  .mf-blocks-hdr {{ margin: 24px 0 10px; padding-top: 16px; border-top: 1px dashed var(--line); color: var(--muted); font-size: 11px; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; }}
  .mf-slot-tag {{ margin: 12px 0 6px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11px; color: var(--muted); }}
  .mf-diag {{ margin-bottom: 16px; padding: 10px 14px; border-radius: 8px; font-size: 12.5px; line-height: 1.45; }}
  .mf-diag-ok {{ background: rgba(63, 185, 80, 0.12); border: 1px solid rgba(63, 185, 80, 0.45); }}
  .mf-diag-err {{ background: rgba(248, 81, 73, 0.14); border: 1px solid rgba(248, 81, 73, 0.55); }}
  .mf-diag ul {{ margin: 6px 0 0; padding-left: 18px; }}
</style>
</head>
<body data-theme="dark">
  <div class="mf-bar">
    <div class="mf-group"><strong>markframe</strong> <span style="color:var(--muted)">{esc(title_label)}</span>{light_badge}</div>
    <div class="mf-group">
      <button class="active" data-set-width="896">Desktop 896px</button>
      <button data-set-width="640">Split 640px</button>
      <button data-set-width="390">Mobile 390px</button>
    </div>
    <div class="mf-group">
      <button class="active" data-set-theme="dark">GitHub Dark</button>
      <button data-set-theme="dimmed">Dimmed</button>
      <button data-set-theme="light">Light</button>
    </div>
  </div>
  <div class="mf-wrap" id="mfWrap" data-width="896">
    {diag_html}
    <article class="markdown-body">
{body_html}
    </article>
  </div>
<script>
function applyWidth(w) {{
  document.querySelectorAll('[data-set-width]').forEach((b) => {{
    b.classList.toggle('active', b.dataset.setWidth === w);
  }});
  document.getElementById('mfWrap').setAttribute('data-width', w);
  try {{ sessionStorage.setItem('mfWidth', w); }} catch (_) {{}}
}}
function applyTheme(mode) {{
  document.querySelectorAll('[data-set-theme]').forEach((b) => {{
    b.classList.toggle('active', b.dataset.setTheme === mode);
  }});
  document.body.setAttribute('data-theme', mode);
  document.querySelectorAll('picture').forEach((pic) => {{
    pic.querySelectorAll('source').forEach((src) => {{
      const theme = src.dataset.mfTheme;
      if (theme === 'light') src.setAttribute('media', mode === 'light' ? 'all' : 'not all');
      else if (theme === 'dark') src.setAttribute('media', mode === 'light' ? 'not all' : 'all');
    }});
  }});
  try {{ sessionStorage.setItem('mfTheme', mode); }} catch (_) {{}}
}}
document.querySelectorAll('[data-set-width]').forEach((btn) => {{
  btn.addEventListener('click', () => applyWidth(btn.dataset.setWidth));
}});
document.querySelectorAll('[data-set-theme]').forEach((btn) => {{
  btn.addEventListener('click', () => applyTheme(btn.dataset.setTheme));
}});
let initialWidth = '896';
let initialTheme = 'dark';
try {{
  initialWidth = sessionStorage.getItem('mfWidth') || initialWidth;
  initialTheme = sessionStorage.getItem('mfTheme') || initialTheme;
}} catch (_) {{}}
applyWidth(initialWidth);
applyTheme(initialTheme);
</script>
{poll_script}
</body>
</html>
"""
    return page, safe_svgs


def handle_preview_request(
    spec_path: Path,
    raw_path: str,
    cache: dict[str, Any],
    cache_lock: threading.Lock,
) -> tuple[int, dict[str, str], bytes]:
    """Handle a preview HTTP GET request cleanly (testable without sockets)."""
    parsed = urlparse(raw_path)
    version = _watch_fingerprint(_spec_watch_paths(spec_path))
    if parsed.path == "/api/version":
        payload = json.dumps({"version": version}).encode("utf-8")
        return 200, {"Content-Type": "application/json", "Cache-Control": "no-store"}, payload

    with cache_lock:
        if cache.get("version") != version:
            html_doc, svgs = build_preview_html(spec_path, standalone=False, version_token=version)
            cache["version"] = version
            cache["html"] = html_doc
            cache["svgs"] = svgs
        html_doc = cache["html"]
        svgs = cache["svgs"]

    if parsed.path == "/":
        return (
            200,
            {
                "Content-Type": "text/html; charset=utf-8",
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
            html_doc.encode("utf-8"),
        )

    if parsed.path.startswith("/assets/"):
        fname = parsed.path[len("/assets/") :]
        if fname in svgs:
            return (
                200,
                {
                    "Content-Type": "image/svg+xml; charset=utf-8",
                    "Content-Security-Policy": "sandbox",
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "no-store",
                },
                svgs[fname].encode("utf-8"),
            )

    return 404, {"Content-Type": "text/plain; charset=utf-8"}, b"not found"


def create_preview_server(spec_path: Path, host: str = "127.0.0.1", port: int = 4173) -> ThreadingHTTPServer:
    """Create a cached, sandboxed loopback HTTP preview server for a spec."""
    cache: dict[str, Any] = {"version": None, "html": "", "svgs": {}}
    cache_lock = threading.Lock()

    class PreviewServer(ThreadingHTTPServer):
        allow_reuse_address = True

    class PreviewHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *log_args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            status, headers, payload = handle_preview_request(spec_path, self.path, cache, cache_lock)
            self.send_response(status)
            for key, val in headers.items():
                self.send_header(key, val)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return PreviewServer((host, port), PreviewHandler)


def cmd_preview(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="markframe preview",
        description="Serve a live-reloading GitHub-styled local preview or export a standalone HTML snapshot.",
    )
    parser.add_argument("spec", help="Path to markframe JSON spec file.")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=4173, help="TCP port to listen on (default: 4173).")
    parser.add_argument(
        "--export-html",
        default=None,
        help="Write a self-contained HTML preview snapshot to this path and exit instead of serving.",
    )
    args = parser.parse_args(argv)

    spec_path = Path(args.spec)
    if not spec_path.is_file():
        print(f"error: spec file not found: {spec_path}", file=sys.stderr)
        return 2

    if args.export_html:
        html_doc, _ = build_preview_html(spec_path, standalone=True)
        dest = Path(args.export_html)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(html_doc, encoding="utf-8")
        print(f"wrote preview snapshot to {dest}")
        return 0

    server = create_preview_server(spec_path, host=args.host, port=args.port)
    print(f"markframe preview listening on http://{args.host}:{args.port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def cmd_init(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="markframe init",
        description="Deterministically scaffold a starter spec.json from repository files.",
    )
    parser.add_argument("repo", nargs="?", default=".", help="Repository directory to inspect (default: .).")
    parser.add_argument(
        "-o",
        "--out",
        default=None,
        help="Path for generated spec.json (default: <repo>/brand/readme/spec.json).",
    )
    parser.add_argument("--palette", default="spectral-navy", help="Built-in palette name (default: spectral-navy).")
    parser.add_argument("--extends", default=None, help="Optional relative path to a shared theme JSON.")
    parser.add_argument(
        "--from-css",
        default=None,
        help="Optional CSS file containing :root custom properties to extract project brand colors from.",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing spec.json if present.")
    parser.add_argument("--render", action="store_true", help="Immediately render SVGs with --check after scaffolding.")
    parser.add_argument(
        "--update-readme",
        default=None,
        help="Optional README.md path to update non-destructively when --render is set.",
    )
    args = parser.parse_args(argv)

    repo_dir = Path(args.repo).resolve()
    if not repo_dir.is_dir():
        print(f"error: repository directory not found: {repo_dir}", file=sys.stderr)
        return 2
    if args.extends and args.from_css:
        print("error: --extends and --from-css cannot be combined", file=sys.stderr)
        return 2
    if args.palette not in PALETTES and not args.extends:
        valid = ", ".join(sorted(PALETTES))
        print(f"error: unknown palette {args.palette!r}; expected one of: {valid}", file=sys.stderr)
        return 2
    from_css_path: Path | None = None
    if args.from_css:
        from_css_path = Path(args.from_css)
        if not from_css_path.is_file():
            print(f"error: CSS file not found: {from_css_path}", file=sys.stderr)
            return 2

    spec_out = Path(args.out) if args.out else (repo_dir / "brand" / "readme" / "spec.json")
    if spec_out.exists() and not args.force:
        print(f"error: {spec_out} already exists (pass --force to overwrite)", file=sys.stderr)
        return 1

    try:
        spec = scaffold_spec_from_repo(
            repo_dir,
            palette=args.palette,
            extends=args.extends,
            spec_out=spec_out,
            from_css=from_css_path,
        )
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    spec_out.parent.mkdir(parents=True, exist_ok=True)
    spec_out.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    print(f"scaffolded {spec_out}")
    if from_css_path is not None:
        dark_n = len(spec.get("palette_overrides") or {})
        light_n = len(spec.get("light_palette_overrides") or {})
        if dark_n or light_n:
            print(f"extracted brand CSS from {from_css_path} ({dark_n} dark, {light_n} light token override(s))")
        else:
            print(f"warning: no recognized Markframe CSS tokens found in {from_css_path}", file=sys.stderr)
    elif not args.extends:
        if "extends" in spec:
            print(f"detected shared brand theme: {spec['extends']}")
        elif spec.get("palette_overrides") or spec.get("light_palette_overrides"):
            dark_n = len(spec.get("palette_overrides") or {})
            light_n = len(spec.get("light_palette_overrides") or {})
            print(f"detected repo brand CSS ({dark_n} dark, {light_n} light token override(s))")

    if args.render:
        try:
            loaded = load_spec(spec_out)
            out_dir = spec_out.resolve().parent
            update_md = Path(args.update_readme) if args.update_readme else None
            prefix_anchor = update_md.resolve().parent if update_md is not None else repo_dir
            rel_raw = Path(os.path.relpath(out_dir, prefix_anchor)).as_posix()
            if rel_raw == ".":
                rel_prefix = "."
            elif rel_raw.startswith(("./", "../")):
                rel_prefix = rel_raw
            else:
                rel_prefix = f"./{rel_raw}"
            written = build_from_spec(
                loaded,
                out_dir,
                update_readme_path=update_md,
                asset_prefix=rel_prefix,
                check=True,
                check_links=True,
                base_dir=out_dir,
                repo_root=repo_dir,
            )
            print(f"rendered {len(written)} SVG module(s) into {out_dir}")
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    return 0


def cmd_theme(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="markframe theme",
        description="Extract a reusable Markframe theme JSON from CSS custom properties.",
    )
    parser.add_argument("--from-css", required=True, help="Path to a CSS file containing :root custom properties.")
    parser.add_argument(
        "--base",
        default="spectral-navy",
        help="Built-in base palette to inherit unmatched tokens from (default: spectral-navy).",
    )
    parser.add_argument(
        "--dual",
        action="store_true",
        help="Extract both dark and light overrides (protecting dark SVGs from light-only stylesheets).",
    )
    parser.add_argument(
        "--light-base",
        default=None,
        help="Built-in light palette used with --dual (default: warm-paper).",
    )
    parser.add_argument("-o", "--out", default=None, help="Optional output path for theme JSON (prints to stdout if omitted).")
    args = parser.parse_args(argv)

    if args.light_base is not None and not args.dual:
        print("error: --light-base requires --dual", file=sys.stderr)
        return 2
    if args.base not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        print(f"error: unknown base palette {args.base!r}; expected one of: {valid}", file=sys.stderr)
        return 2
    light_base = args.light_base if args.light_base is not None else "warm-paper"
    if args.dual and light_base not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        print(f"error: unknown light palette {light_base!r}; expected one of: {valid}", file=sys.stderr)
        return 2

    css_path = Path(args.from_css)
    if not css_path.is_file():
        print(f"error: CSS file not found: {css_path}", file=sys.stderr)
        return 2
    try:
        css_text = css_path.read_text(encoding="utf-8")
        if args.dual:
            theme = extract_dual_palette_from_css(
                css_text,
                base_palette=args.base,
                light_palette=light_base,
            )
        else:
            theme = extract_palette_from_css(css_text, base_palette=args.base)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    rendered_json = json.dumps(theme, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered_json, encoding="utf-8")
        dark_n = len(theme.get("palette_overrides") or {})
        light_n = len(theme.get("light_palette_overrides") or {})
        if args.dual:
            print(f"wrote {out_path} ({dark_n} dark, {light_n} light token override(s))")
        else:
            print(f"wrote {out_path} ({dark_n} token override(s))")
    else:
        sys.stdout.write(rendered_json)
    return 0


def cmd_render(argv: list[str]) -> int:
    args = parse_args(argv)
    if args.list_palettes:
        for name in sorted(PALETTES):
            print(name)
        return 0
    if args.list_components:
        for comp in list_components():
            variants = ", ".join(comp.variants)
            print(f"{comp.name} (default: {comp.default_variant}) -- variants: {variants}")
        return 0
    if not args.spec:
        print("error: spec path is required (or pass --list-palettes / --list-components)", file=sys.stderr)
        return 2

    spec_path = Path(args.spec)
    if not spec_path.is_file():
        print(f"error: spec file not found: {spec_path}", file=sys.stderr)
        return 2

    try:
        spec = load_spec(spec_path)
        out_dir = Path(args.out)
        readme_path = Path(args.readme) if args.readme else None
        update_readme_path = Path(args.update_readme) if args.update_readme else None
        repo_root = Path(args.repo_root) if args.repo_root else None
        base_dir = spec_path.resolve().parent

        if args.verify:
            drifts = verify_from_spec(
                spec,
                out_dir,
                readme_path=readme_path,
                update_readme_path=update_readme_path,
                asset_prefix=args.asset_prefix,
                check=True,
                base_dir=base_dir,
                check_links=args.check_links,
                repo_root=repo_root,
            )
            if drifts:
                for item in drifts:
                    print(f"drift: {item}", file=sys.stderr)
                return 1
            print(f"verified {out_dir} matches {spec_path}")
            return 0

        written = build_from_spec(
            spec,
            out_dir,
            readme_path=readme_path,
            update_readme_path=update_readme_path,
            asset_prefix=args.asset_prefix,
            check=args.check,
            base_dir=base_dir,
            clean=args.clean,
            check_links=args.check_links,
            repo_root=repo_root,
        )
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"rendered {len(written)} SVG module(s) into {args.out}")
    if args.readme:
        print(f"wrote {args.readme}")
    if args.update_readme:
        print(f"updated {args.update_readme}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list and args_list[0] == "preview":
        return cmd_preview(args_list[1:])
    if args_list and args_list[0] == "init":
        return cmd_init(args_list[1:])
    if args_list and args_list[0] == "theme":
        return cmd_theme(args_list[1:])
    if args_list and args_list[0] == "render":
        return cmd_render(args_list[1:])
    return cmd_render(args_list)


if __name__ == "__main__":
    raise SystemExit(main())
