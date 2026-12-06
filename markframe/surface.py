"""Fail-safe SVG surface wrapper for Markdown-outwards markframe components.

GitHub's `<picture>` / `<themed-picture>` element can select the opposite theme
when OS `prefers-color-scheme` disagrees with a manual GitHub Single Theme
setting (or in editor Markdown previews and third-party mirrors). Wrapping
820px components in a palette-matched `canvas` surface (`860px` outer width,
aligned with hero/feature/cards) preserves full ink legibility on any host
background, while `surface="transparent"` keeps borderless 820px output as an
explicit opt-in.
"""

from __future__ import annotations

from typing import Any, Optional

SURFACES = ("canvas", "transparent")
DEFAULT_SURFACE = "canvas"
CANVAS_PAD_X = 20
CANVAS_PAD_Y = 16
CANVAS_RADIUS = 10


def validate_surface(raw: Any, field: str = "surface") -> Optional[str]:
    """Validate an optional surface setting ('canvas' or 'transparent')."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        valid = ", ".join(SURFACES)
        raise ValueError(f"{field} must be a string ({valid}), got {type(raw).__name__}")
    val = raw.strip().lower()
    if val not in SURFACES:
        valid = ", ".join(SURFACES)
        raise ValueError(f"{field} {val!r} invalid; expected one of: {valid}")
    return val


def resolve_surface(
    data: Optional[dict[str, Any]],
    *,
    default_surface: Optional[str] = None,
    field: str = "surface",
) -> str:
    """Resolve effective surface ('canvas' or 'transparent').

    Precedence: component `surface` > top-level `default_surface` > 'canvas'.
    """
    fallback = validate_surface(default_surface, field="surface") or DEFAULT_SURFACE
    if not isinstance(data, dict):
        return fallback
    explicit = validate_surface(data.get("surface"), field=field)
    return explicit if explicit is not None else fallback


def wrap_svg_surface(
    inner: str,
    inner_w: int,
    inner_h: int,
    p: dict[str, str],
    *,
    surface: str = DEFAULT_SURFACE,
    pad_x: int = CANVAS_PAD_X,
    pad_y: int = CANVAS_PAD_Y,
    radius: int = CANVAS_RADIUS,
) -> str:
    """Wrap component SVG primitives in a fail-safe canvas surface or transparent root."""
    mode = validate_surface(surface) or DEFAULT_SURFACE
    if mode == "transparent":
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{inner_w}" height="{inner_h}" '
            f'viewBox="0 0 {inner_w} {inner_h}" fill="none">\n{inner}\n</svg>\n'
        )
    outer_w = inner_w + 2 * pad_x
    outer_h = inner_h + 2 * pad_y
    indented = "\n".join(f"  {line}" if line else "" for line in inner.splitlines())
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{outer_w}" height="{outer_h}" '
        f'viewBox="0 0 {outer_w} {outer_h}" fill="none">\n'
        f'  <rect x="0.5" y="0.5" width="{outer_w - 1}" height="{outer_h - 1}" rx="{radius}" '
        f'fill="{p["bg"]}" stroke="{p["border"]}" stroke-opacity="0.55"/>\n'
        f'  <g transform="translate({pad_x}, {pad_y})">\n'
        f"{indented}\n"
        f"  </g>\n"
        f"</svg>\n"
    )
