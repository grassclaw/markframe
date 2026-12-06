"""Markdown-outwards callout component for markframe.

Variants:
- rule      : Quiet 820px-inner left semantic bar, dot + uppercase badge, optional inline right CTA, sans title + body.
- monograph : Booktabs 820px-inner top/bottom rules with left semantic margin rail (booktabs/listing/schematic sibling).
- notice    : Recessed 820px-inner calm bar with inset left accent tick and hairline right CTA pill (spec/terminal/layers sibling).
- boxed     : Existing 860px framed callout card (preserved as default for backwards compatibility).
- native    : Pure GitHub-Flavored Markdown alert blockquote (> [!NOTE|TIP|IMPORTANT|WARNING|CAUTION], zero SVGs emitted).
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from markframe.native import (
    _escape_md_label,
    _escape_sub_text,
    _flatten_lines,
    _flatten_single_line,
    _safe_md_url,
)
from markframe.registry import get_component, resolve_variant
from markframe.surface import resolve_surface, validate_surface, wrap_svg_surface

CALLOUT_WIDTH = 820
CALLOUT_PRESETS: dict[str, tuple[str, str]] = {
    "note": ("blue", "NOTE"),
    "tip": ("teal", "TIP"),
    "important": ("violet", "IMPORTANT"),
    "warning": ("amber", "WARNING"),
    "caution": ("coral", "CAUTION"),
}
CALLOUT_VARIANTS = get_component("callout").variants

MeasureFn = Callable[..., float]
ResolveLinesFn = Callable[..., list[str]]
ColorFn = Callable[[dict[str, str], Optional[str], str], str]
EscFn = Callable[[str], str]
SafeUrlFn = Callable[[str], bool]

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")
_VALID_COLOR_NAMES = frozenset(
    {
        "bg", "card", "subcard", "chip", "border", "border_light", "fg",
        "muted", "dim", "cyan", "blue", "violet", "teal", "amber", "coral",
    }
)


def _has_xml_illegal_char(val: Any) -> bool:
    return isinstance(val, str) and bool(_CONTROL_CHAR_RE.search(val))


def _check_optional_color(val: Any, name: str, errors: list[str]) -> None:
    if val is None or val == "":
        return
    if not isinstance(val, str):
        errors.append(f"{name} must be a color token string")
        return
    if val not in _VALID_COLOR_NAMES and not re.fullmatch(r"#[0-9a-fA-F]{6}", val):
        errors.append(f"{name} uses unknown color token {val!r}")


def _check_no_xml_illegal(val: Any, name: str, errors: list[str]) -> None:
    if _has_xml_illegal_char(val):
        errors.append(f"{name} contains XML-illegal control characters")


def _normalize_kind(raw_kind: Any) -> str:
    if raw_kind is None:
        return "note"
    if not isinstance(raw_kind, str):
        valid = ", ".join(sorted(CALLOUT_PRESETS))
        raise ValueError(f"kind {raw_kind!r} invalid; expected one of: {valid}")
    kind = raw_kind.strip().lower()
    if kind not in CALLOUT_PRESETS:
        valid = ", ".join(sorted(CALLOUT_PRESETS))
        raise ValueError(f"kind {kind!r} invalid; expected one of: {valid}")
    return kind


def _validate_raw_lines(raw_lines: Any, prefix: str, errors: list[str]) -> bool:
    """Validate callout.lines structure and control chars; returns True when structurally valid."""
    if raw_lines is None:
        return True
    if isinstance(raw_lines, str):
        _check_no_xml_illegal(raw_lines, f"{prefix}.lines", errors)
        return True
    if isinstance(raw_lines, list):
        ok = True
        for idx, item in enumerate(raw_lines):
            if not isinstance(item, str):
                errors.append(f"{prefix}.lines[{idx}] must be a string")
                ok = False
            else:
                _check_no_xml_illegal(item, f"{prefix}.lines[{idx}]", errors)
        return ok
    errors.append(f"{prefix}.lines must be a string or list of strings")
    return False


def _monograph_rail_width(badge: str, measure_fn: MeasureFn) -> int:
    bw = measure_fn(badge, 10.0, family="mono", bold=True, letter_spacing=1.1)
    return min(168, max(124, round(15 + bw + 16)))


def _notice_cta_width(cta: str, measure_fn: MeasureFn) -> int:
    return max(84, round(measure_fn(cta, 9.5, family="mono", bold=True) + 22))


def derive_callout_alt(callout: dict[str, Any]) -> str:
    raw_alt = callout.get("alt")
    if isinstance(raw_alt, str):
        clean_alt = _flatten_single_line(raw_alt)
        if clean_alt:
            return clean_alt
    raw_kind = callout.get("kind")
    kind = raw_kind.strip().lower() if isinstance(raw_kind, str) else "note"
    _, default_badge = CALLOUT_PRESETS.get(kind, ("blue", "NOTE"))
    badge = _flatten_single_line(callout.get("badge")) or default_badge
    title = _flatten_single_line(callout.get("title"))
    if badge and title:
        return f"{badge}: {title}"
    return title or badge or "Notice"


def collect_callout_urls(callout: dict[str, Any], prefix: str = "callout") -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if isinstance(callout, dict) and isinstance(callout.get("url"), str) and callout["url"].strip():
        urls.append((f"{prefix}.url", callout["url"].strip()))
    return urls


def validate_callout_layout(
    callout: Any,
    *,
    measure_fn: MeasureFn,
    resolve_lines_fn: ResolveLinesFn,
    safe_url_fn: SafeUrlFn,
    boxed_validate_fn: Callable[[dict[str, Any], str, bool, list[str]], None],
    auto_wrap: bool = False,
    prefix: str = "callout",
) -> list[str]:
    errors: list[str] = []
    if not isinstance(callout, dict):
        return [f"{prefix} must be an object"]

    try:
        variant = resolve_variant("callout", callout)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("callout."):
            msg = msg[len("callout.") :]
        return [f"{prefix}.{msg}"]

    if "url" in callout and callout["url"] is not None:
        if not isinstance(callout["url"], str) or not safe_url_fn(callout["url"]):
            errors.append(f"{prefix}.url uses disallowed or invalid URL scheme: {callout['url']!r}")
    if "alt" in callout and callout["alt"] is not None and not isinstance(callout["alt"], str):
        errors.append(f"{prefix}.alt must be a string")
    if "auto_wrap" in callout and callout["auto_wrap"] is not None and not isinstance(callout["auto_wrap"], bool):
        errors.append(f"{prefix}.auto_wrap must be a boolean")
    try:
        validate_surface(callout.get("surface"), field=f"{prefix}.surface")
    except ValueError as exc:
        errors.append(str(exc))

    _check_optional_color(callout.get("accent"), f"{prefix}.accent", errors)
    for field in ("title", "badge", "cta", "alt", "url"):
        _check_no_xml_illegal(callout.get(field), f"{prefix}.{field}", errors)

    try:
        kind = _normalize_kind(callout.get("kind"))
    except ValueError as exc:
        errors.append(f"{prefix}.{exc}")
        kind = "note"

    title = _flatten_single_line(callout.get("title"))
    if not title:
        errors.append(f"{prefix}.title is required")

    raw_lines = callout.get("lines")
    lines_valid = _validate_raw_lines(raw_lines, prefix, errors)
    if variant == "native":
        return errors

    callout_wrap = callout["auto_wrap"] if isinstance(callout.get("auto_wrap"), bool) else auto_wrap
    if variant == "boxed":
        if lines_valid:
            boxed_validate_fn(callout, prefix, callout_wrap, errors)
        return errors

    # Markdown-outwards 820px-inner variants: rule, monograph, notice
    _, preset_badge = CALLOUT_PRESETS[kind]
    badge = _flatten_single_line(callout.get("badge")) or preset_badge
    cta = _flatten_single_line(callout.get("cta"))
    max_lines = 3

    if variant == "rule":
        badge_right = 31.0 + measure_fn(badge, 10.0, family="mono", bold=True, letter_spacing=1.2)
        if cta:
            cta_w = measure_fn(cta, 10.0, family="mono", bold=True, letter_spacing=0.6)
            cta_x = CALLOUT_WIDTH - cta_w
            if cta_w > CALLOUT_WIDTH - 40:
                errors.append(f"{prefix}.cta overflows ({cta_w:.0f}px > {CALLOUT_WIDTH - 40}px)")
            elif badge_right + 16 > cta_x:
                errors.append(f"{prefix}.badge collides with cta ({badge_right:.0f}px > {cta_x - 16:.0f}px)")
        elif badge_right > CALLOUT_WIDTH:
            errors.append(f"{prefix}.badge overflows {CALLOUT_WIDTH}px ({badge_right:.0f}px > {CALLOUT_WIDTH}px)")

        text_max_w = CALLOUT_WIDTH - 18
        if title:
            tw = measure_fn(title, 14.5, family="sans", bold=True)
            if tw > text_max_w:
                errors.append(f"{prefix}.title overflows {text_max_w}px ({tw:.0f}px > {text_max_w}px): {title!r}")
        if lines_valid:
            if isinstance(raw_lines, list) and not callout_wrap and len(raw_lines) > max_lines:
                errors.append(f"{prefix}.lines has {len(raw_lines)} lines (max {max_lines})")
            c_lines = resolve_lines_fn(raw_lines, text_max_w, max_lines, 13.0, family="sans", auto_wrap=callout_wrap)
            for li, line in enumerate(c_lines):
                lw = measure_fn(line, 13.0, family="sans")
                if lw > text_max_w:
                    errors.append(f"{prefix}.lines[{li}] overflows {text_max_w}px ({lw:.0f}px > {text_max_w}px): {line!r}")
        return errors

    if variant == "monograph":
        rail_w = _monograph_rail_width(badge, measure_fn)
        bw = measure_fn(badge, 10.0, family="mono", bold=True, letter_spacing=1.1)
        if 15.0 + bw > rail_w - 12:
            errors.append(f"{prefix}.badge overflows left rail ({15.0 + bw:.0f}px > {rail_w - 12}px): {badge!r}")
        text_x = rail_w + 18
        body_max_w = CALLOUT_WIDTH - text_x
        if cta:
            cta_w = measure_fn(cta, 10.0, family="mono", bold=True, letter_spacing=0.6)
            title_max_w = body_max_w - cta_w - 16
            if title_max_w < 80:
                errors.append(f"{prefix}.cta overflows available title width ({cta_w:.0f}px)")
            elif title:
                tw = measure_fn(title, 14.0, family="sans", bold=True)
                if tw > title_max_w:
                    errors.append(
                        f"{prefix}.title collides with cta ({tw:.0f}px > {title_max_w:.0f}px): {title!r}"
                    )
        elif title:
            tw = measure_fn(title, 14.0, family="sans", bold=True)
            if tw > body_max_w:
                errors.append(f"{prefix}.title overflows {body_max_w}px ({tw:.0f}px > {body_max_w}px): {title!r}")
        if lines_valid:
            if isinstance(raw_lines, list) and not callout_wrap and len(raw_lines) > max_lines:
                errors.append(f"{prefix}.lines has {len(raw_lines)} lines (max {max_lines})")
            c_lines = resolve_lines_fn(raw_lines, body_max_w, max_lines, 13.0, family="sans", auto_wrap=callout_wrap)
            for li, line in enumerate(c_lines):
                lw = measure_fn(line, 13.0, family="sans")
                if lw > body_max_w:
                    errors.append(f"{prefix}.lines[{li}] overflows {body_max_w}px ({lw:.0f}px > {body_max_w}px): {line!r}")
        return errors

    # variant == "notice"
    badge_right = 31.0 + measure_fn(badge, 10.0, family="mono", bold=True, letter_spacing=1.1)
    if cta:
        pw = _notice_cta_width(cta, measure_fn)
        if pw > 240:
            errors.append(f"{prefix}.cta pill overflows 240px ({pw}px > 240px): {cta!r}")
        px = CALLOUT_WIDTH - 14 - pw
        if badge_right + 14 > px:
            errors.append(f"{prefix}.badge collides with CTA pill ({badge_right:.0f}px > {px - 14}px)")
    elif badge_right > CALLOUT_WIDTH - 14:
        errors.append(f"{prefix}.badge overflows {CALLOUT_WIDTH - 14}px ({badge_right:.0f}px > {CALLOUT_WIDTH - 14}px)")

    text_max_w = CALLOUT_WIDTH - 36
    if title:
        tw = measure_fn(title, 14.0, family="sans", bold=True)
        if tw > text_max_w:
            errors.append(f"{prefix}.title overflows {text_max_w}px ({tw:.0f}px > {text_max_w}px): {title!r}")
    if lines_valid:
        if isinstance(raw_lines, list) and not callout_wrap and len(raw_lines) > max_lines:
            errors.append(f"{prefix}.lines has {len(raw_lines)} lines (max {max_lines})")
        c_lines = resolve_lines_fn(raw_lines, text_max_w, max_lines, 13.0, family="sans", auto_wrap=callout_wrap)
        for li, line in enumerate(c_lines):
            lw = measure_fn(line, 13.0, family="sans")
            if lw > text_max_w:
                errors.append(f"{prefix}.lines[{li}] overflows {text_max_w}px ({lw:.0f}px > {text_max_w}px): {line!r}")
    return errors


def render_callout_native(callout: dict[str, Any]) -> str:
    """Render any callout spec as a pure GitHub-Flavored Markdown alert blockquote."""
    if not isinstance(callout, dict):
        raise ValueError("callout must be an object")
    kind = _normalize_kind(callout.get("kind")).upper()
    for field in ("title", "badge", "cta", "url"):
        if _has_xml_illegal_char(callout.get(field)):
            raise ValueError(f"callout.{field} contains XML-illegal control characters")
    raw_url = callout.get("url")
    safe_url = ""
    if raw_url is not None:
        if not isinstance(raw_url, str):
            raise ValueError(f"callout.url uses disallowed or invalid URL scheme: {raw_url!r}")
        if raw_url.strip():
            safe_url = _safe_md_url(raw_url)
            if not safe_url:
                raise ValueError(f"callout.url uses disallowed or invalid URL scheme: {raw_url!r}")
    raw_lines = callout.get("lines")
    line_errors: list[str] = []
    if not _validate_raw_lines(raw_lines, "callout", line_errors) or line_errors:
        raise ValueError(line_errors[0])

    title = _escape_sub_text(callout.get("title"))
    if not title:
        raise ValueError("callout module requires a non-empty 'title'")
    body = _escape_sub_text(_flatten_lines(raw_lines))
    cta = _escape_sub_text(callout.get("cta"))

    out = [f"> [!{kind}]"]
    if safe_url and not cta:
        out.append(f"> **[{_escape_md_label(title)}]({safe_url})**")
    else:
        out.append(f"> **{title}**")
    if body:
        out.append(f"> {body}")
    if cta and safe_url:
        out.append(f"> [{_escape_md_label(cta)}]({safe_url})")
    return "\n".join(out)


def render_callout_svg(
    callout: dict[str, Any],
    p: dict[str, str],
    *,
    sans: str,
    mono: str,
    measure_fn: MeasureFn,
    resolve_lines_fn: ResolveLinesFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
    auto_wrap: bool = False,
    surface: Optional[str] = None,
) -> str:
    """Render an 820px/860px Markdown-outwards callout SVG (rule, monograph, or notice)."""
    if not isinstance(callout, dict):
        raise ValueError("callout must be an object")
    variant = resolve_variant("callout", callout)
    if variant not in ("rule", "monograph", "notice"):
        raise ValueError(f"render_callout_svg supports rule, monograph, or notice, got {variant!r}")
    effective_surface = resolve_surface(callout, default_surface=surface, field="callout.surface")

    kind = _normalize_kind(callout.get("kind"))
    for field in ("title", "badge", "cta"):
        if _has_xml_illegal_char(callout.get(field)):
            raise ValueError(f"callout.{field} contains XML-illegal control characters")
    raw_lines = callout.get("lines")
    line_errors: list[str] = []
    if not _validate_raw_lines(raw_lines, "callout", line_errors) or line_errors:
        raise ValueError(line_errors[0])

    preset_accent, preset_badge = CALLOUT_PRESETS[kind]
    accent = color_fn(p, callout.get("accent"), preset_accent)
    badge = _flatten_single_line(callout.get("badge")) or preset_badge
    title = _flatten_single_line(callout.get("title"))
    if not title:
        raise ValueError("callout module requires a non-empty 'title'")
    cta = _flatten_single_line(callout.get("cta"))
    callout_wrap = callout["auto_wrap"] if isinstance(callout.get("auto_wrap"), bool) else auto_wrap

    if variant == "rule":
        lines = resolve_lines_fn(raw_lines, CALLOUT_WIDTH - 18, 3, 13.0, family="sans", auto_wrap=callout_wrap)
        y_title = 42
        y_body0 = 64
        line_h = 20
        total_h = (y_body0 + (len(lines) - 1) * line_h + 14) if lines else 54
        parts: list[str] = [
            f'  <rect x="0" y="2" width="2.5" height="{total_h - 4}" rx="1.25" fill="{accent}"/>',
            f'  <circle cx="21" cy="14" r="3" fill="{accent}"/>',
            f'  <text x="31" y="18" fill="{accent}" font-family="{mono}" font-size="10" '
            f'font-weight="700" letter-spacing="1.2">{esc_fn(badge)}</text>',
        ]
        if cta:
            parts.append(
                f'  <text x="{CALLOUT_WIDTH}" y="18" text-anchor="end" fill="{accent}" font-family="{mono}" '
                f'font-size="10" font-weight="600" letter-spacing="0.6">{esc_fn(cta)}</text>'
            )
        parts.append(
            f'  <text x="18" y="{y_title}" fill="{p["fg"]}" font-family="{sans}" '
            f'font-size="14.5" font-weight="600">{esc_fn(title)}</text>'
        )
        for idx, ln in enumerate(lines):
            parts.append(
                f'  <text x="18" y="{y_body0 + idx * line_h}" fill="{p["muted"]}" '
                f'font-family="{sans}" font-size="13">{esc_fn(ln)}</text>'
            )
    elif variant == "monograph":
        rail_w = _monograph_rail_width(badge, measure_fn)
        text_x = rail_w + 18
        lines = resolve_lines_fn(raw_lines, CALLOUT_WIDTH - text_x, 3, 13.0, family="sans", auto_wrap=callout_wrap)
        y_title = 27
        y_body0 = 49
        line_h = 19
        content_bottom = (y_body0 + (len(lines) - 1) * line_h + 16) if lines else 44
        total_h = max(56, content_bottom)
        parts = [
            f'  <line x1="0" y1="0.75" x2="{CALLOUT_WIDTH}" y2="0.75" stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>',
            f'  <rect x="0" y="0" width="32" height="2" fill="{accent}"/>',
            f'  <circle cx="5" cy="23" r="3" fill="{accent}"/>',
            f'  <text x="15" y="27" fill="{accent}" font-family="{mono}" font-size="10" '
            f'font-weight="700" letter-spacing="1.1">{esc_fn(badge)}</text>',
            f'  <line x1="{rail_w}" y1="12" x2="{rail_w}" y2="{total_h - 12}" stroke="{p["border"]}" stroke-width="1"/>',
            f'  <text x="{text_x}" y="{y_title}" fill="{p["fg"]}" font-family="{sans}" '
            f'font-size="14" font-weight="600">{esc_fn(title)}</text>',
        ]
        if cta:
            parts.append(
                f'  <text x="{CALLOUT_WIDTH}" y="{y_title}" text-anchor="end" fill="{accent}" font-family="{mono}" '
                f'font-size="10" font-weight="600" letter-spacing="0.6">{esc_fn(cta)}</text>'
            )
        for idx, ln in enumerate(lines):
            parts.append(
                f'  <text x="{text_x}" y="{y_body0 + idx * line_h}" fill="{p["muted"]}" '
                f'font-family="{sans}" font-size="13">{esc_fn(ln)}</text>'
            )
        parts.append(
            f'  <line x1="0" y1="{total_h - 0.5}" x2="{CALLOUT_WIDTH}" y2="{total_h - 0.5}" stroke="{p["border"]}" stroke-width="1"/>'
        )
    else:  # variant == "notice"
        lines = resolve_lines_fn(raw_lines, CALLOUT_WIDTH - 36, 3, 13.0, family="sans", auto_wrap=callout_wrap)
        y_title = 44
        y_body0 = 65
        line_h = 19
        total_h = (y_body0 + (len(lines) - 1) * line_h + 18) if lines else 60
        parts = [
            f'  <rect x="0.5" y="0.5" width="{CALLOUT_WIDTH - 1}" height="{total_h - 1}" rx="6" '
            f'fill="{p["subcard"]}" fill-opacity="0.55" stroke="{p["border"]}"/>',
            f'  <rect x="0.5" y="10" width="2.5" height="{total_h - 20}" rx="1" fill="{accent}"/>',
            f'  <circle cx="21" cy="20" r="3" fill="{accent}"/>',
            f'  <text x="31" y="23.5" fill="{accent}" font-family="{mono}" font-size="10" '
            f'font-weight="700" letter-spacing="1.1">{esc_fn(badge)}</text>',
        ]
        if cta:
            pw = _notice_cta_width(cta, measure_fn)
            px = CALLOUT_WIDTH - 14 - pw
            parts.append(
                f'  <rect x="{px + 0.5}" y="10.5" width="{pw - 1}" height="21" rx="10.5" '
                f'fill="{p["card"]}" stroke="{p["border"]}"/>'
            )
            parts.append(
                f'  <text x="{px + pw / 2.0:.1f}" y="24.5" text-anchor="middle" fill="{accent}" '
                f'font-family="{mono}" font-size="9.5" font-weight="600">{esc_fn(cta)}</text>'
            )
        parts.append(
            f'  <text x="18" y="{y_title}" fill="{p["fg"]}" font-family="{sans}" '
            f'font-size="14" font-weight="600">{esc_fn(title)}</text>'
        )
        for idx, ln in enumerate(lines):
            parts.append(
                f'  <text x="18" y="{y_body0 + idx * line_h}" fill="{p["muted"]}" '
                f'font-family="{sans}" font-size="13">{esc_fn(ln)}</text>'
            )

    inner = "\n".join(parts)
    return wrap_svg_surface(inner, CALLOUT_WIDTH, total_h, p, surface=effective_surface)
