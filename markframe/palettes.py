"""Built-in color palettes, spec inheritance ('extends'), and WCAG luminance helpers."""

from __future__ import annotations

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

