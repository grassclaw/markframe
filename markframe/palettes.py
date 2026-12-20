"""Built-in color palettes, spec inheritance ('extends'), and WCAG luminance helpers."""

from __future__ import annotations

import colorsys
import json
import re
from pathlib import Path
from typing import Any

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
                    if "light_svg_file" not in val:
                        sub_merged.pop("light_svg_file", None)
                elif child_has_file and not child_has_inline:
                    sub_merged.pop("path", None)
                    sub_merged.pop("paths", None)
                    if "light_svg_file" not in val:
                        sub_merged.pop("light_svg_file", None)
            merged[key] = sub_merged
        else:
            merged[key] = val
    return merged


def _resolve_relative_mark_paths(spec: dict[str, Any], source_dir: Path) -> dict[str, Any]:
    """Pin relative hero.mark.svg_file and light_svg_file paths to their declaring file's directory."""
    hero = spec.get("hero")
    if not isinstance(hero, dict):
        return spec
    mark = hero.get("mark")
    if not isinstance(mark, dict):
        return spec
    changed = False
    updated_mark = dict(mark)
    for key in ("svg_file", "light_svg_file"):
        raw = mark.get(key)
        if not isinstance(raw, str) or not raw.strip():
            continue
        svg_file = Path(raw)
        if not svg_file.is_absolute():
            updated_mark[key] = str((source_dir / svg_file).resolve())
            changed = True
    if not changed:
        return spec
    updated = dict(spec)
    updated_hero = dict(hero)
    updated_hero["mark"] = updated_mark
    updated["hero"] = updated_hero
    return updated


def _with_brand(
    spec: dict[str, Any],
    deps: list[Path],
    brand_path: Path | None,
) -> tuple[dict[str, Any], list[Path]]:
    """Lay a fully merged spec over the shared brand file it names (or the one passed in)."""
    from markframe.brand import load_brand

    branded, brand_file = load_brand(spec, brand_path)
    if brand_file is not None:
        deps.append(brand_file)
    return branded, deps


def load_spec_with_deps(
    spec_path: Path,
    _seen: tuple[Path, ...] = (),
    brand_path: Path | None = None,
) -> tuple[dict[str, Any], list[Path]]:
    """Load a spec.json file, resolving any 'extends' base theme files and shared 'brand' file."""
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
    if "brand" in raw:
        from markframe.brand import pin_spec_brand

        raw = dict(raw)
        raw["brand"] = pin_spec_brand(raw["brand"], resolved.parent)
    deps: list[Path] = [resolved]
    extends = raw.get("extends")
    if extends is None:
        return (raw, deps) if _seen else _with_brand(raw, deps, brand_path)
    if isinstance(extends, str):
        parents = [extends]
    elif isinstance(extends, list):
        parents = extends
    else:
        raise ValueError(f"'extends' must be a path string or list of paths in {resolved}")
    if not parents:
        return (raw, deps) if _seen else _with_brand(raw, deps, brand_path)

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
    return (merged, deps) if _seen else _with_brand(merged, deps, brand_path)


def load_spec(spec_path: Path, brand_path: Path | None = None) -> dict[str, Any]:
    spec, _ = load_spec_with_deps(spec_path, brand_path=brand_path)
    return spec


def color_of(palette: dict[str, str], token: str | None, default: str = "cyan") -> str:
    if not token:
        return palette[default]
    if token.startswith("#") and re.fullmatch(r"#[0-9a-fA-F]{6}", token):
        return token
    if token in palette:
        return palette[token]
    raise ValueError(f"unknown color token {token!r}")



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


CONTRAST_SURFACE_TOKENS: tuple[str, ...] = ("bg", "card", "subcard", "chip")
CONTRAST_TEXT_TOKENS: tuple[str, ...] = (
    "fg",
    "muted",
    "dim",
    "cyan",
    "blue",
    "violet",
    "teal",
    "amber",
    "coral",
)


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    """Compute WCAG 2.1 contrast ratio between two 6-digit hex colors (1.0 to 21.0)."""
    la = _hex_luminance(hex_a)
    lb = _hex_luminance(hex_b)
    lighter, darker = (la, lb) if la >= lb else (lb, la)
    return (lighter + 0.05) / (darker + 0.05)


def _hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    return (
        int(hex_color[1:3], 16) / 255.0,
        int(hex_color[3:5], 16) / 255.0,
        int(hex_color[5:7], 16) / 255.0,
    )


def _rgb01_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r * 255.0))))
    gi = max(0, min(255, int(round(g * 255.0))))
    bi = max(0, min(255, int(round(b * 255.0))))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def adjust_color_for_contrast(
    hex_color: str,
    bg_hexes: list[str] | tuple[str, ...],
    min_ratio: float = 4.5,
    prefer_lighter: bool | None = None,
) -> str:
    """Shift a 6-digit hex color in HLS lightness to meet min_ratio against every bg_hexes surface.

    Preserves the original hue and saturation as closely as possible so brand colors stay
    inside their real hue family across dark and light modes.
    """
    if not bg_hexes:
        return hex_color.lower()
    hex_norm = hex_color.lower()
    if all(contrast_ratio(hex_norm, bg) >= min_ratio for bg in bg_hexes):
        return hex_norm

    r, g, b = _hex_to_rgb01(hex_norm)
    h, l_orig, s = colorsys.rgb_to_hls(r, g, b)

    if prefer_lighter is None:
        avg_lum = sum(_hex_luminance(bg) for bg in bg_hexes) / len(bg_hexes)
        prefer_lighter = avg_lum <= 0.45

    def _search(go_lighter: bool) -> str | None:
        lo = l_orig if go_lighter else 0.0
        hi = 1.0 if go_lighter else l_orig
        best: str | None = None
        for _ in range(28):
            mid = (lo + hi) / 2.0
            cand = _rgb01_to_hex(*colorsys.hls_to_rgb(h, mid, s))
            ok = all(contrast_ratio(cand, bg) >= min_ratio for bg in bg_hexes)
            if ok:
                best = cand
                if go_lighter:
                    hi = mid
                else:
                    lo = mid
            else:
                if go_lighter:
                    lo = mid
                else:
                    hi = mid
        if best is not None:
            return best
        extreme = _rgb01_to_hex(*colorsys.hls_to_rgb(h, 1.0 if go_lighter else 0.0, s))
        if all(contrast_ratio(extreme, bg) >= min_ratio for bg in bg_hexes):
            return extreme
        return None

    res = _search(prefer_lighter)
    if res is not None:
        return res
    alt = _search(not prefer_lighter)
    if alt is not None:
        return alt
    return "#ffffff" if prefer_lighter else "#000000"


def validate_palette_contrast(
    palette: dict[str, str],
    label: str = "palette",
    min_ratio: float = 4.5,
    surfaces: tuple[str, ...] = CONTRAST_SURFACE_TOKENS,
    text_tokens: tuple[str, ...] = CONTRAST_TEXT_TOKENS,
) -> list[str]:
    """Return WCAG contrast errors for any (text_token, surface) pair below min_ratio."""
    errors: list[str] = []
    for surf in surfaces:
        bg_hex = palette.get(surf)
        if not bg_hex:
            continue
        for tok in text_tokens:
            fg_hex = palette.get(tok)
            if not fg_hex:
                continue
            ratio = contrast_ratio(fg_hex, bg_hex)
            if ratio < min_ratio:
                errors.append(
                    f"{label}.{tok} ({fg_hex}) on {surf} ({bg_hex}) contrast {ratio:.2f}:1 < {min_ratio:.2f}:1"
                )
    return errors


def has_light_mode(spec: dict[str, Any]) -> bool:
    """Return True when spec emits light-mode SVG pairs."""
    if "light_palette" in spec and spec["light_palette"] is None:
        return False
    return bool(spec.get("light_palette") or spec.get("light_palette_overrides"))


def validate_spec_contrast(spec: dict[str, Any], min_ratio: float = 4.5) -> list[str]:
    """Validate WCAG contrast across dark and (optional) light palettes resolved from spec."""
    errors: list[str] = []
    dark_pal = resolve_palette(spec)
    errors.extend(validate_palette_contrast(dark_pal, label="palette", min_ratio=min_ratio))
    if has_light_mode(spec):
        light_pal = resolve_palette(
            spec,
            palette_key="light_palette",
            overrides_key="light_palette_overrides",
            default_palette="warm-paper",
        )
        errors.extend(validate_palette_contrast(light_pal, label="light_palette", min_ratio=min_ratio))
    return errors


def enforce_palette_contrast(
    palette: dict[str, str],
    min_ratio: float = 4.5,
    surfaces: tuple[str, ...] = CONTRAST_SURFACE_TOKENS,
    text_tokens: tuple[str, ...] = CONTRAST_TEXT_TOKENS,
) -> dict[str, str]:
    """Return a copy of palette with text/accent tokens hue-adjusted to clear min_ratio."""
    out = dict(palette)
    bg_hexes = [out[s] for s in surfaces if s in out]
    if not bg_hexes:
        return out
    prefer_lighter = _hex_luminance(out.get("bg", bg_hexes[0])) <= 0.45
    for tok in text_tokens:
        if tok in out:
            out[tok] = adjust_color_for_contrast(out[tok], bg_hexes, min_ratio=min_ratio, prefer_lighter=prefer_lighter)
    return out


def fix_theme_contrast(
    theme: dict[str, Any],
    min_ratio: float = 4.5,
    parent_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a copy of a theme/spec dict with dark & light overrides adjusted for WCAG contrast."""
    out = dict(theme)
    resolved_dark = resolve_palette(out)
    base_dark = (
        resolve_palette(parent_spec)
        if parent_spec is not None
        else PALETTES[str(out.get("palette") or "spectral-navy")]
    )
    fixed_dark = enforce_palette_contrast(resolved_dark, min_ratio=min_ratio)
    dark_ov = {k: v for k, v in fixed_dark.items() if v.lower() != base_dark[k].lower()}
    if dark_ov:
        out["palette_overrides"] = dark_ov
    elif "palette_overrides" in out:
        out.pop("palette_overrides", None)

    if has_light_mode(out):
        resolved_light = resolve_palette(
            out,
            palette_key="light_palette",
            overrides_key="light_palette_overrides",
            default_palette="warm-paper",
        )
        base_light = (
            resolve_palette(
                parent_spec,
                palette_key="light_palette",
                overrides_key="light_palette_overrides",
                default_palette="warm-paper",
            )
            if (parent_spec is not None and has_light_mode(parent_spec))
            else PALETTES[str(out.get("light_palette") or "warm-paper")]
        )
        fixed_light = enforce_palette_contrast(resolved_light, min_ratio=min_ratio)
        light_ov = {k: v for k, v in fixed_light.items() if v.lower() != base_light[k].lower()}
        if light_ov:
            out["light_palette_overrides"] = light_ov
        elif "light_palette_overrides" in out:
            out.pop("light_palette_overrides", None)
    return out

