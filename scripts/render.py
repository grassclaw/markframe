#!/usr/bin/env python3
"""markframe -- Render webpage-grade, GitHub-safe SVG modules and README layouts.

Zero third-party dependencies (Python 3.9+ standard library only).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
SERIF = "Georgia, 'Times New Roman', serif"
MONO = "'SFMono-Regular', ui-monospace, Menlo, Consolas, monospace"

README_START_MARKER = "<!-- markframe:start -->"
README_END_MARKER = "<!-- markframe:end -->"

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
    ("inline event handler", re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)),
    ("external @import", re.compile(r"@import\b", re.IGNORECASE)),
]


def resolve_palette(spec: dict[str, Any]) -> dict[str, str]:
    name = spec.get("palette", "spectral-navy")
    if name not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        raise ValueError(f"unknown palette {name!r}; expected one of: {valid}")
    palette = dict(PALETTES[name])
    overrides = spec.get("palette_overrides") or {}
    for key, val in overrides.items():
        if not isinstance(val, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", val):
            raise ValueError(f"palette override {key!r} must be a 6-digit hex color, got {val!r}")
        palette[key] = val
    return palette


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


def render_hero(hero: dict[str, Any], p: dict[str, str], base_dir: Path | None = None) -> str:
    eyebrow = esc(hero.get("eyebrow", ""))
    wordmark = esc(hero.get("wordmark", ""))
    mark = hero.get("mark")
    headlines: list[str] = hero.get("headline", [])
    if isinstance(headlines, str):
        headlines = [headlines]
    subtitles: list[str] = hero.get("subtitle", [])
    if isinstance(subtitles, str):
        subtitles = [subtitles]
    chips: list[dict[str, Any]] = hero.get("chips", [])
    schematic = hero.get("schematic")
    headline_accent = hero.get("headline_second_accent")

    has_lockup = bool(mark)
    height = 238 if has_lockup else 220

    mark_defs = ""
    header_svg = ""
    if has_lockup:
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
        w = int(chip.get("width") or max(86, int(len(label) * 6.8) + 38))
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
    w = int(item.get("width") or max(86, int(len(label) * 7.0) + 40))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="28" viewBox="0 0 {w} 28" fill="none">
  <rect x="0.5" y="0.5" width="{w - 1}" height="27" rx="8" fill="{p['card']}" stroke="{p['border']}"/>
  <circle cx="15" cy="14" r="3.5" fill="{dot}"/>
  <text x="26" y="18" fill="{p['fg']}" font-family="{SANS}" font-size="12" font-weight="500">{esc(label)}</text>
</svg>
"""


def render_feature(feature: dict[str, Any], p: dict[str, str]) -> str:
    eyebrow = esc(feature.get("eyebrow", ""))
    cta = esc(feature.get("cta", "OPEN ↗"))
    title = esc(feature.get("title", ""))
    lead = esc(feature.get("lead", ""))
    lead_emphasis = esc(feature.get("lead_emphasis", ""))
    pillars: list[dict[str, Any]] = feature.get("pillars", [])[:4]
    if not pillars:
        raise ValueError("feature block requires 1 to 4 pillars")

    n = len(pillars)
    gap = 12
    total_w = 804
    card_w = (total_w - gap * (n - 1)) // n
    default_accents = ["cyan", "coral", "blue", "violet"]

    pillar_blocks: list[str] = []
    for idx, pillar in enumerate(pillars):
        x = 28 + idx * (card_w + gap)
        accent = color_of(p, pillar.get("accent"), default_accents[idx % len(default_accents)])
        p_label = esc(pillar.get("label", f"0{idx + 1}"))
        p_lines = pillar.get("lines", [])[:3]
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

    cta_w = max(96, int(len(feature.get("cta", "OPEN ↗")) * 7.2) + 28)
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


def render_card(card: dict[str, Any], p: dict[str, str]) -> str:
    accent = color_of(p, card.get("accent"), "cyan")
    eyebrow = esc(card.get("eyebrow", ""))
    title = esc(card.get("title", ""))
    lines = card.get("lines", [])[:2]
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


def render_readme(
    spec: dict[str, Any],
    asset_prefix: str,
    nav_files: list[tuple[dict[str, Any], str]],
    card_files: list[tuple[dict[str, Any], str]],
) -> str:
    sections: list[str] = []
    prefix = asset_prefix.rstrip("/")

    if "hero" in spec:
        alt = esc(spec["hero"].get("alt", "Header"))
        hero_url = spec["hero"].get("url")
        img = f'<img src="{prefix}/hero.svg" width="100%" alt="{alt}"/>'
        if hero_url:
            img = f'<a href="{esc(hero_url)}">{img}</a>'
        sections.append(f'<p align="center">\n  {img}\n</p>')

    if nav_files:
        pills = [
            f'  <a href="{esc(item["url"])}"><img src="{prefix}/{fname}" alt="{esc(item["label"])}"/></a>'
            for item, fname in nav_files
        ]
        sections.append('<p align="center">\n' + "&nbsp;\n".join(pills) + "\n</p>")

    if "feature" in spec:
        feat = spec["feature"]
        alt = esc(feat.get("alt") or feat.get("title", "Featured work"))
        img = f'<img src="{prefix}/feature.svg" width="100%" alt="{alt}"/>'
        if feat.get("url"):
            sections.append(
                f'<p align="center">\n  <a href="{esc(feat["url"])}">\n    {img}\n  </a>\n</p>'
            )
        else:
            sections.append(f'<p align="center">\n  {img}\n</p>')

    if card_files:
        rows: list[str] = []
        for idx in range(0, len(card_files), 2):
            pair = card_files[idx : idx + 2]
            width = "48.8%" if len(pair) == 2 else "48.8%"
            cells = []
            for card, fname in pair:
                alt = esc(card.get("alt") or card.get("title", "Card"))
                img = f'<img src="{prefix}/{fname}" width="{width}" alt="{alt}"/>'
                if card.get("url"):
                    cells.append(f'  <a href="{esc(card["url"])}">{img}</a>')
                else:
                    cells.append(f"  {img}")
            rows.append("&nbsp;\n".join(cells))
        sections.append('<p align="center">\n' + "\n  <br/>\n".join(rows) + "\n</p>")

    footer_lines: list[str] = list(spec.get("footer_lines") or [])
    if spec.get("attribution", True):
        footer_lines.append("<sub>Built with [markframe](https://github.com/grassclaw/markframe)</sub>")

    if footer_lines:
        body = "\n\n".join(footer_lines)
        sections.append(f"---\n\n<div align=\"center\">\n\n{body}\n\n</div>")
    elif spec.get("divider", False):
        sections.append("---")

    return "\n\n".join(sections) + "\n"


def splice_readme_markers(existing: str, rendered_block: str) -> str:
    """Replace the markframe-managed region in existing README text, or prepend it."""
    wrapped = f"{README_START_MARKER}\n{rendered_block.strip()}\n{README_END_MARKER}"
    start_idx = existing.find(README_START_MARKER)
    end_idx = existing.find(README_END_MARKER)
    if start_idx != -1 or end_idx != -1:
        if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
            raise ValueError("unbalanced markframe README markers")
        after_end = end_idx + len(README_END_MARKER)
        return existing[:start_idx] + wrapped + existing[after_end:]
    if not existing.strip():
        return wrapped + "\n"
    return wrapped + "\n\n" + existing.lstrip("\n")


def build_from_spec(
    spec: dict[str, Any],
    out_dir: Path,
    readme_path: Path | None = None,
    update_readme_path: Path | None = None,
    asset_prefix: str = "./assets",
    check: bool = False,
    base_dir: Path | None = None,
) -> list[Path]:
    if readme_path is not None and update_readme_path is not None:
        raise ValueError("pass either readme_path or update_readme_path, not both")

    palette = resolve_palette(spec)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    def emit(filename: str, svg_text: str) -> Path:
        if check:
            validate_svg(svg_text, filename)
        dest = out_dir / filename
        dest.write_text(svg_text, encoding="utf-8")
        written.append(dest)
        return dest

    if "hero" in spec:
        emit("hero.svg", render_hero(spec["hero"], palette, base_dir=base_dir))

    nav_files: list[tuple[dict[str, Any], str]] = []
    for item in spec.get("nav", []):
        fname = f"nav-{slugify(item.get('slug') or item['label'])}.svg"
        emit(fname, render_nav_pill(item, palette))
        nav_files.append((item, fname))

    if "feature" in spec:
        emit("feature.svg", render_feature(spec["feature"], palette))

    card_files: list[tuple[dict[str, Any], str]] = []
    for card in spec.get("cards", []):
        fname = f"card-{slugify(card.get('slug') or card['title'])}.svg"
        emit(fname, render_card(card, palette))
        card_files.append((card, fname))

    if readme_path is not None:
        readme_path.parent.mkdir(parents=True, exist_ok=True)
        readme_path.write_text(
            render_readme(spec, asset_prefix, nav_files, card_files),
            encoding="utf-8",
        )
    elif update_readme_path is not None:
        update_readme_path.parent.mkdir(parents=True, exist_ok=True)
        existing = update_readme_path.read_text(encoding="utf-8") if update_readme_path.is_file() else ""
        rendered_block = render_readme(spec, asset_prefix, nav_files, card_files)
        update_readme_path.write_text(
            splice_readme_markers(existing, rendered_block),
            encoding="utf-8",
        )

    return written


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="markframe",
        description="Render webpage-grade, GitHub-safe SVG modules and README layouts.",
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
        help="Validate every generated SVG for well-formed XML and GitHub safety rules.",
    )
    parser.add_argument(
        "--list-palettes",
        action="store_true",
        help="Print built-in palette names and exit.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.list_palettes:
        for name in sorted(PALETTES):
            print(name)
        return 0
    if not args.spec:
        print("error: spec path is required (or pass --list-palettes)", file=sys.stderr)
        return 2

    spec_path = Path(args.spec)
    if not spec_path.is_file():
        print(f"error: spec file not found: {spec_path}", file=sys.stderr)
        return 2

    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        written = build_from_spec(
            spec,
            Path(args.out),
            readme_path=Path(args.readme) if args.readme else None,
            update_readme_path=Path(args.update_readme) if args.update_readme else None,
            asset_prefix=args.asset_prefix,
            check=args.check,
            base_dir=spec_path.resolve().parent,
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


if __name__ == "__main__":
    raise SystemExit(main())
