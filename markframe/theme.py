"""Brand palette extraction from CSS custom properties and SVG artwork."""

from __future__ import annotations

import re
from typing import Any

from markframe.palettes import (
    PALETTES,
    _hex_luminance,
    _is_light_preset,
    _looks_dark_palette,
    _looks_light_palette,
)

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

