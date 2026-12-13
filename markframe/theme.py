"""Brand palette extraction from CSS custom properties and SVG artwork."""

from __future__ import annotations

import colorsys
import re
import xml.etree.ElementTree as ET
from collections import Counter
from typing import Any

from markframe.palettes import (
    PALETTES,
    _hex_luminance,
    _is_light_preset,
    _looks_dark_palette,
    _looks_light_palette,
    adjust_color_for_contrast,
    fix_theme_contrast,
    resolve_palette,
)
from markframe.validate import validate_svg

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


_SVG_NAMED_COLORS: dict[str, str] = {
    "crimson": "#dc143c",
    "maroon": "#800000",
    "darkred": "#8b0000",
    "firebrick": "#b22222",
    "red": "#ff0000",
    "tomato": "#ff6347",
    "coral": "#ff7f50",
    "orange": "#ffa500",
    "darkorange": "#ff8c00",
    "gold": "#ffd700",
    "amber": "#ffbf00",
    "olive": "#808000",
    "green": "#008000",
    "forestgreen": "#228b22",
    "seagreen": "#2e8b57",
    "teal": "#008080",
    "darkcyan": "#008b8b",
    "cyan": "#00ffff",
    "aqua": "#00ffff",
    "steelblue": "#4682b4",
    "royalblue": "#4169e1",
    "blue": "#0000ff",
    "mediumblue": "#0000cd",
    "darkblue": "#00008b",
    "navy": "#000080",
    "midnightblue": "#191970",
    "indigo": "#4b0082",
    "purple": "#800080",
    "blueviolet": "#8a2be2",
    "violet": "#ee82ee",
    "magenta": "#ff00ff",
    "deeppink": "#ff1493",
}

_SVG_COLOR_ATTRS = ("fill", "stroke", "stop-color")
_SVG_STYLE_COLOR_RE = re.compile(r"(?:^|;)\s*(fill|stroke|stop-color)\s*:\s*([^;]+)", re.IGNORECASE)
_SVG_ACCENT_SLOTS = ("cyan", "blue", "teal", "violet", "amber")


def _normalize_svg_color(raw: str) -> str | None:
    s = re.sub(r"\s*!important\s*$", "", raw.strip(), flags=re.IGNORECASE).strip().lower()
    if not s or s in ("none", "transparent", "currentcolor", "inherit") or s.startswith("url("):
        return None
    if s in _SVG_NAMED_COLORS:
        return _SVG_NAMED_COLORS[s]
    return normalize_css_color(s)


def _extract_svg_brand_colors(svg_text: str) -> tuple[list[str], list[str]]:
    """Extract ranked distinct chromatic brand hex colors and neutral colors from an SVG."""
    validate_svg(svg_text, "<svg-theme>")
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        raise ValueError(f"invalid SVG XML: {exc}") from exc

    counts: Counter[str] = Counter()
    for elem in root.iter():
        if elem.tag.rsplit("}", 1)[-1].lower() == "style" and elem.text:
            css_clean = re.sub(r"/\*.*?\*/", "", elem.text, flags=re.DOTALL)
            for _, val in re.findall(r"(?<![A-Za-z0-9_-])(fill|stroke|stop-color)\s*:\s*([^;}\n]+)", css_clean, flags=re.IGNORECASE):
                norm = _normalize_svg_color(val)
                if norm:
                    counts[norm] += 1
        for attr in _SVG_COLOR_ATTRS:
            val = elem.attrib.get(attr)
            if val:
                norm = _normalize_svg_color(val)
                if norm:
                    counts[norm] += 2 if attr in ("fill", "stop-color") else 1
        style = elem.attrib.get("style")
        if style:
            for _, val in _SVG_STYLE_COLOR_RE.findall(style):
                norm = _normalize_svg_color(val)
                if norm:
                    counts[norm] += 1

    chromatic_scored: list[tuple[float, float, str]] = []
    neutrals: list[tuple[int, str]] = []
    for hex_c, cnt in counts.items():
        r = int(hex_c[1:3], 16) / 255.0
        g = int(hex_c[3:5], 16) / 255.0
        b = int(hex_c[5:7], 16) / 255.0
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        if s >= 0.18 and 0.06 <= l <= 0.94:
            chromatic_scored.append((cnt * (0.5 + s), h, hex_c))
        else:
            neutrals.append((cnt, hex_c))

    chromatic_scored.sort(key=lambda item: (-item[0], item[2]))
    selected_chromatic: list[str] = []
    selected_hues: list[float] = []
    for _, h, hex_c in chromatic_scored:
        too_close = any(min(abs(h - sh), 1.0 - abs(h - sh)) < (24.0 / 360.0) for sh in selected_hues)
        if not too_close:
            selected_chromatic.append(hex_c)
            selected_hues.append(h)
        if len(selected_chromatic) >= len(_SVG_ACCENT_SLOTS):
            break

    neutrals.sort(key=lambda item: (-item[0], item[1]))
    return selected_chromatic, [c for _, c in neutrals]


def extract_palette_from_svg(
    svg_text: str,
    base_palette: str = "github-slate",
    *,
    fix_contrast: bool = True,
    min_ratio: float = 4.5,
) -> dict[str, Any]:
    """Deterministically extract a single-mode Markframe theme JSON from an SVG logo/icon."""
    if base_palette not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        raise ValueError(f"unknown base palette {base_palette!r}; expected one of: {valid}")
    chromatic, _ = _extract_svg_brand_colors(svg_text)
    theme: dict[str, Any] = {"palette": base_palette}
    if chromatic:
        base_pal = PALETTES[base_palette]
        surfaces = [base_pal[k] for k in ("bg", "card", "subcard", "chip")]
        prefer_lighter = not _is_light_preset(base_palette)
        ov: dict[str, str] = {}
        for slot, hex_c in zip(_SVG_ACCENT_SLOTS, chromatic):
            ov[slot] = (
                adjust_color_for_contrast(hex_c, surfaces, min_ratio=min_ratio, prefer_lighter=prefer_lighter)
                if fix_contrast
                else hex_c
            )
        if ov:
            theme["palette_overrides"] = ov
    if fix_contrast:
        theme = fix_theme_contrast(theme, min_ratio=min_ratio)
    return theme


def extract_dual_palette_from_svg(
    svg_text: str,
    base_palette: str = "github-slate",
    light_palette: str = "warm-paper",
    *,
    fix_contrast: bool = True,
    min_ratio: float = 4.5,
) -> dict[str, Any]:
    """Extract hue-matched dark and light WCAG AA Markframe theme tokens from an SVG logo/icon."""
    if base_palette not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        raise ValueError(f"unknown base palette {base_palette!r}; expected one of: {valid}")
    if light_palette not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        raise ValueError(f"unknown light palette {light_palette!r}; expected one of: {valid}")
    if _is_light_preset(base_palette):
        raise ValueError(f"dual SVG extraction requires a dark base palette, got light palette {base_palette!r}")
    if not _is_light_preset(light_palette):
        raise ValueError(f"dual SVG extraction requires a light palette for --light-base, got dark palette {light_palette!r}")

    chromatic, _ = _extract_svg_brand_colors(svg_text)
    dark_base = PALETTES[base_palette]
    light_base = PALETTES[light_palette]
    dark_surfaces = [dark_base[k] for k in ("bg", "card", "subcard", "chip")]
    light_surfaces = [light_base[k] for k in ("bg", "card", "subcard", "chip")]

    dark_ov: dict[str, str] = {}
    light_ov: dict[str, str] = {}
    for slot, hex_c in zip(_SVG_ACCENT_SLOTS, chromatic):
        dark_ov[slot] = (
            adjust_color_for_contrast(hex_c, dark_surfaces, min_ratio=min_ratio, prefer_lighter=True)
            if fix_contrast
            else hex_c
        )
        light_ov[slot] = (
            adjust_color_for_contrast(hex_c, light_surfaces, min_ratio=min_ratio, prefer_lighter=False)
            if fix_contrast
            else hex_c
        )

    out: dict[str, Any] = {
        "palette": base_palette,
        "light_palette": light_palette,
    }
    if dark_ov:
        out["palette_overrides"] = dark_ov
    if light_ov:
        out["light_palette_overrides"] = light_ov
    if fix_contrast:
        out = fix_theme_contrast(out, min_ratio=min_ratio)
    return out

