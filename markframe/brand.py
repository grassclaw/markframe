"""Shared brand file: one description of a brand that markframe and its sibling tools can read.

A brand file names four colors, a mark, fonts, and a voice (brand.schema.json). markframe takes
the colors and the SVG mark and derives its own dark and light palette overrides from them.
The spec's own palette_overrides, light_palette_overrides, and hero.mark win over the brand.
Fonts, voice, and flat mark shapes are checked and not used.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from markframe.palettes import (
    CONTRAST_SURFACE_TOKENS,
    CONTRAST_TEXT_TOKENS,
    PALETTES,
    _hex_luminance,
    adjust_color_for_contrast,
)

BRAND_VERSION = 1
BRAND_REQUIRED_COLORS: tuple[str, ...] = ("primary", "ink", "paper")
BRAND_COLORS: tuple[str, ...] = (*BRAND_REQUIRED_COLORS, "secondary")
BRAND_KEYS: tuple[str, ...] = ("$schema", "brand", "name", "colors", "mark", "fonts", "voice")
BRAND_MARK_KEYS: tuple[str, ...] = ("svg", "svg_light", "shapes")
BRAND_FONT_ROLES: tuple[str, ...] = ("display", "body", "mono")
BRAND_FONT_KEYS: tuple[str, ...] = ("family", "file")
BRAND_SHAPE_KEYS: tuple[str, ...] = ("points", "fill", "alpha")
BRAND_MIN_CONTRAST = 4.5
BRAND_MAX_BYTES = 1024 * 1024  # a brand file is small; anything larger is not one


def mix_colors(hex_a: str, hex_b: str, t: float) -> str:
    """Return the 6-digit hex color t of the way from hex_a to hex_b."""
    a = [int(hex_a[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(round(x + (y - x) * t)):02x}" for x, y in zip(a, b))


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _brand_part(doc: dict[str, Any], key: str, known: tuple[str, ...] | None, prefix: str = "") -> dict[str, Any]:
    """Return the object under key (empty when absent), refusing non-objects and unknown keys."""
    if key not in doc:
        return {}
    val = doc[key]
    if not isinstance(val, dict):
        raise ValueError(f"brand {prefix}{key} must be an object, got {val!r}")
    if known is not None:
        unknown = set(val) - set(known)
        if unknown:
            raise ValueError(f"unknown brand {prefix}{key} keys: {', '.join(sorted(unknown))}")
    return val


def _validate_brand_shapes(shapes: Any) -> None:
    if not isinstance(shapes, list) or not shapes:
        raise ValueError("brand mark.shapes must be a non-empty list of shapes")
    for shape in shapes:
        if not isinstance(shape, dict):
            raise ValueError(f"brand mark.shapes: a shape is an object, got {shape!r}")
        unknown = set(shape) - set(BRAND_SHAPE_KEYS)
        if unknown:
            raise ValueError(f"unknown brand shape keys: {', '.join(sorted(unknown))}")
        points = shape.get("points")
        if not isinstance(points, list) or len(points) < 3:
            raise ValueError("brand mark.shapes: a shape has at least three points")
        for point in points:
            if not isinstance(point, list) or len(point) != 2 or not all(_is_number(n) for n in point):
                raise ValueError(f"brand mark.shapes: a point is two numbers, got {point!r}")
        if "fill" in shape:
            fill = shape["fill"]
            if not isinstance(fill, str) or not re.fullmatch(r"accent|light|dark|#[0-9a-fA-F]{6}", fill):
                raise ValueError(
                    f"brand mark.shapes: fill must be accent, light, dark, or a color like #1a2b3c, got {fill!r}"
                )
        if "alpha" in shape:
            alpha = shape["alpha"]
            if not _is_number(alpha) or not 0 <= alpha <= 1:
                raise ValueError(f"brand mark.shapes: alpha must be a number from 0 to 1, got {alpha!r}")


def validate_brand(doc: Any) -> None:
    """Refuse a brand file that brand.schema.json refuses. Raises ValueError naming the fault.

    One rule goes beyond the schema: ink must have a lower WCAG 2 relative luminance than paper.
    """
    if not isinstance(doc, dict):
        raise ValueError("a brand file is a JSON object")
    unknown = set(doc) - set(BRAND_KEYS)
    if unknown:
        raise ValueError(f"unknown brand keys: {', '.join(sorted(unknown))}")
    if doc.get("brand") != BRAND_VERSION or isinstance(doc.get("brand"), bool):
        raise ValueError(f"brand must be {BRAND_VERSION}, the version of the format, got {doc.get('brand')!r}")
    if not isinstance(doc.get("name"), str) or not doc["name"].strip():
        raise ValueError("brand name is missing")
    colors = doc.get("colors")
    if not isinstance(colors, dict):
        raise ValueError("brand colors is missing")
    unknown = set(colors) - set(BRAND_COLORS)
    if unknown:
        raise ValueError(f"unknown brand colors: {', '.join(sorted(unknown))}")
    for key in BRAND_REQUIRED_COLORS:
        if key not in colors:
            raise ValueError(f"brand colors.{key} is missing")
    for key, val in colors.items():
        if not isinstance(val, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", val):
            raise ValueError(f"brand colors.{key} must be a color like #1a2b3c, got {val!r}")
    if _hex_luminance(colors["ink"]) >= _hex_luminance(colors["paper"]):
        raise ValueError("brand colors.ink must be darker than colors.paper")
    if "$schema" in doc and not isinstance(doc["$schema"], str):
        raise ValueError("brand $schema must be a string")
    mark = _brand_part(doc, "mark", BRAND_MARK_KEYS)
    for key in ("svg", "svg_light"):
        if key in mark and (not isinstance(mark[key], str) or not mark[key].strip()):
            raise ValueError(f"brand mark.{key} must be a non-empty path string, got {mark[key]!r}")
    if "shapes" in mark:
        _validate_brand_shapes(mark["shapes"])
    fonts = _brand_part(doc, "fonts", BRAND_FONT_ROLES)
    for role in fonts:
        for key, val in _brand_part(fonts, role, BRAND_FONT_KEYS, "fonts.").items():
            if not isinstance(val, str):
                raise ValueError(f"brand fonts.{role}.{key} must be a string, got {val!r}")
    for key, val in _brand_part(doc, "voice", None).items():
        if not isinstance(val, str):
            raise ValueError(f"brand voice.{key} must be a string, got {val!r}")


def _brand_palette(
    ground: str,
    text: str,
    primary: str,
    secondary: str,
    base: dict[str, str],
    lift: float,
) -> dict[str, str]:
    """Derive one full palette: surfaces step from ground toward text, accents clear WCAG AA on all of them."""
    card = mix_colors(ground, "#ffffff", 0.5) if lift else mix_colors(ground, text, 0.05)
    pal = {
        "bg": ground,
        "card": card,
        "subcard": mix_colors(ground, text, 0.04 if lift else 0.09),
        "chip": mix_colors(ground, text, 0.07 if lift else 0.12),
        "border": mix_colors(ground, text, 0.16 if lift else 0.2),
        "border_light": mix_colors(ground, text, 0.26 if lift else 0.3),
        "fg": text,
        "muted": mix_colors(text, ground, 0.3),
        "dim": mix_colors(text, ground, 0.42),
        "cyan": primary,
        "blue": secondary,
    }
    for tok in ("violet", "teal", "amber", "coral"):
        pal[tok] = base[tok]
    surfaces = [pal[s] for s in CONTRAST_SURFACE_TOKENS]
    for tok in CONTRAST_TEXT_TOKENS:
        pal[tok] = adjust_color_for_contrast(
            pal[tok], surfaces, min_ratio=BRAND_MIN_CONTRAST, prefer_lighter=not lift
        )
    return pal


def brand_theme(
    doc: dict[str, Any],
    base_palette: str = "spectral-navy",
    light_palette: str = "warm-paper",
) -> dict[str, Any]:
    """Derive markframe dark and light palette overrides from the brand's four colors.

    Ink is the dark ground and paper the light ground; primary feeds the default accent
    (`cyan`) and secondary the second accent (`blue`). Remaining accents keep the base
    palette's hue. Every text and accent token is hue-preserve adjusted toward WCAG AA
    on the four derived surfaces; when ink or paper is a mid-tone that neither light
    nor dark text clears on all four, the result still fails --check-contrast.
    """
    colors = doc["colors"]
    primary, ink, paper = (colors[k].lower() for k in BRAND_REQUIRED_COLORS)
    secondary = str(colors.get("secondary", primary)).lower()
    dark_base = PALETTES.get(base_palette, PALETTES["spectral-navy"])
    light_base = PALETTES.get(light_palette, PALETTES["warm-paper"])
    return {
        "palette_overrides": _brand_palette(ink, paper, primary, secondary, dark_base, 0.0),
        "light_palette_overrides": _brand_palette(paper, ink, primary, secondary, light_base, 1.0),
    }


def apply_brand(spec: dict[str, Any], doc: Any, brand_dir: Path | None = None) -> dict[str, Any]:
    """Return the spec laid over the brand: the brand supplies the palette tokens and mark the spec leaves out.

    The spec's palette_overrides, light_palette_overrides, and hero.mark win over the brand.
    A named palette or light_palette only supplies the hue of violet, teal, amber, and coral.
    The brand turns light mode on unless the spec sets "light_palette" to null.
    """
    validate_brand(doc)
    for key in ("palette_overrides", "light_palette_overrides"):
        if spec.get(key) is not None and not isinstance(spec[key], dict):
            raise ValueError(f"{key} must be an object, got {spec[key]!r}")
    out = dict(spec)
    out.pop("brand", None)
    raw_dark = spec.get("palette")
    raw_light = spec.get("light_palette")
    theme = brand_theme(
        doc,
        base_palette=raw_dark if isinstance(raw_dark, str) else "spectral-navy",
        light_palette=raw_light if isinstance(raw_light, str) else "warm-paper",
    )
    out["palette_overrides"] = {**theme["palette_overrides"], **(spec.get("palette_overrides") or {})}
    if not ("light_palette" in spec and spec["light_palette"] is None):
        out["light_palette_overrides"] = {
            **theme["light_palette_overrides"],
            **(spec.get("light_palette_overrides") or {}),
        }
    mark = doc.get("mark") or {}
    hero = spec.get("hero")
    if mark.get("svg") and isinstance(hero, dict) and "mark" not in hero:
        folder = brand_dir if brand_dir is not None else Path(".")
        hero_mark = {"svg_file": os.path.normpath(folder / mark["svg"])}
        if mark.get("svg_light"):
            hero_mark["light_svg_file"] = os.path.normpath(folder / mark["svg_light"])
        out["hero"] = {**hero, "mark": hero_mark}
    return out


def pin_spec_brand(raw: Any, source_dir: Path) -> str:
    """Check a spec's own "brand" value and pin it to the directory of the file that declares it.

    The value must be a non-blank relative path. It may climb out of the directory with "..",
    since one brand file serves several projects.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"brand must be a path to a brand file, got {raw!r}")
    if Path(raw).is_absolute():
        raise ValueError("brand in a spec is a path from the spec's directory, not an absolute one")
    try:
        return str((source_dir / raw).resolve())
    except (OSError, RuntimeError):  # a symlink loop
        raise ValueError(f"brand file {source_dir / raw} is not a file") from None


def load_brand(spec: dict[str, Any], brand_path: Path | None = None) -> tuple[dict[str, Any], Path | None]:
    """Read the brand file a spec asks for and lay the spec over it.

    A path passed on the command line wins over the spec's own "brand" key, which load_spec
    has already checked and pinned with pin_spec_brand. The file must be a regular file of at
    most 1 MB. A spec with neither comes back unchanged. Returns the effective spec and the
    brand file path read.
    """
    raw = spec.get("brand")
    if "brand" in spec and (not isinstance(raw, str) or not raw.strip()):
        raise ValueError(f"brand must be a path to a brand file, got {raw!r}")
    path = brand_path if brand_path is not None else (Path(raw) if raw is not None else None)
    if path is None:
        return spec, None
    try:
        resolved = Path(path).resolve()
        size = resolved.stat().st_size if resolved.is_file() else None
    except (OSError, RuntimeError):  # a symlink loop, or a path the system cannot follow
        raise ValueError(f"brand file {path} is not a file") from None
    if size is None:
        raise ValueError(f"brand file {resolved} is not a file")
    if size > BRAND_MAX_BYTES:
        raise ValueError(f"brand file {resolved} is larger than 1 MB")
    try:
        with resolved.open("rb") as handle:
            doc = json.loads(handle.read(BRAND_MAX_BYTES + 1).decode("utf-8-sig"))
    except OSError as exc:
        raise ValueError(f"brand file {resolved} cannot be read: {exc.strerror or exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"brand file {resolved} is not UTF-8 text") from exc
    except RecursionError:
        raise ValueError(f"brand file {resolved} is not JSON: it nests too deep") from None
    except ValueError as exc:  # malformed JSON, or an integer too long to read
        raise ValueError(f"brand file {resolved} is not JSON: {exc}") from exc
    try:
        validate_brand(doc)
    except ValueError as exc:
        raise ValueError(f"brand file {resolved}: {exc}") from exc
    return apply_brand(spec, doc, resolved.parent), resolved
