"""Markdown-outwards section divider component for markframe.

Variants:
- monograph : Booktabs 820px-inner top chapter rule + accent tick + mono kicker/meta + serif heading (open bottom).
- ledger    : Compact 820px-inner inline rule (index + sans title ---- hairline ---- meta).
- strip     : Recessed 820px-inner calm 44-52px band + inset accent bar + hairline meta pill (spec/terminal/layers sibling).
- boxed     : Existing 860x62 framed section ribbon (preserved as default for backwards compatibility).
- native    : Pure GitHub-Flavored Markdown ## heading with optional <sub> kicker/meta (zero SVGs emitted).
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from markframe.native import _escape_md_label, _escape_sub_text, _flatten_single_line, _safe_md_url
from markframe.registry import get_component, resolve_variant
from markframe.surface import resolve_surface, validate_surface, wrap_svg_surface

SECTION_WIDTH = 820
SECTION_VARIANTS = get_component("section").variants

MeasureFn = Callable[..., float]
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


def _strip_meta_width(meta: str, measure_fn: MeasureFn) -> int:
    return max(72, round(measure_fn(meta, 9.5, family="mono", bold=True) + 20))


def derive_section_alt(section: dict[str, Any]) -> str:
    raw_alt = section.get("alt")
    if isinstance(raw_alt, str):
        clean_alt = _flatten_single_line(raw_alt)
        if clean_alt:
            return clean_alt
    idx = _flatten_single_line(section.get("index"))
    title = _flatten_single_line(section.get("title"))
    if idx and title:
        return f"{idx} -- {title}"
    return title or "Section"


def collect_section_urls(section: dict[str, Any], prefix: str = "section") -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if isinstance(section, dict) and isinstance(section.get("url"), str) and section["url"].strip():
        urls.append((f"{prefix}.url", section["url"].strip()))
    return urls


def validate_section_layout(
    sec: Any,
    *,
    measure_fn: MeasureFn,
    safe_url_fn: SafeUrlFn,
    boxed_validate_fn: Callable[[dict[str, Any], str, list[str]], None],
    prefix: str = "section",
) -> list[str]:
    errors: list[str] = []
    if not isinstance(sec, dict):
        return [f"{prefix} must be an object"]

    try:
        variant = resolve_variant("section", sec)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("section."):
            msg = msg[len("section.") :]
        return [f"{prefix}.{msg}"]

    if "url" in sec and sec["url"] is not None:
        if not isinstance(sec["url"], str) or not safe_url_fn(sec["url"]):
            errors.append(f"{prefix}.url uses disallowed or invalid URL scheme: {sec['url']!r}")
    if "alt" in sec and sec["alt"] is not None and not isinstance(sec["alt"], str):
        errors.append(f"{prefix}.alt must be a string")
    if "slug" in sec and sec["slug"] is not None and not isinstance(sec["slug"], str):
        errors.append(f"{prefix}.slug must be a string")
    try:
        validate_surface(sec.get("surface"), field=f"{prefix}.surface")
    except ValueError as exc:
        errors.append(str(exc))

    _check_optional_color(sec.get("accent"), f"{prefix}.accent", errors)
    for field in ("title", "index", "eyebrow", "meta", "alt", "slug", "url"):
        _check_no_xml_illegal(sec.get(field), f"{prefix}.{field}", errors)

    title = _flatten_single_line(sec.get("title"))
    if not title:
        errors.append(f"{prefix}.title is required")
    if variant == "native":
        return errors

    if variant == "boxed":
        boxed_validate_fn(sec, prefix, errors)
        return errors

    index = _flatten_single_line(sec.get("index"))
    eyebrow = _flatten_single_line(sec.get("eyebrow"))
    meta = _flatten_single_line(sec.get("meta"))

    if variant == "monograph":
        left_w = 0.0
        if index:
            left_w = measure_fn(index, 10.5, family="mono", bold=True, letter_spacing=0.8)
            if left_w > 80:
                errors.append(f"{prefix}.index overflows 80px ({left_w:.0f}px > 80px): {index!r}")
        if eyebrow:
            if index:
                left_w += 24.0
            ew = measure_fn(eyebrow.upper(), 10.0, family="mono", bold=True, letter_spacing=1.2)
            left_w += ew
        meta_w = measure_fn(meta.upper(), 10.0, family="mono", bold=True, letter_spacing=0.8) if meta else 0.0
        left_field = "eyebrow" if eyebrow else "index"
        if left_w > SECTION_WIDTH:
            errors.append(f"{prefix}.{left_field} overflows {SECTION_WIDTH}px ({left_w:.0f}px > {SECTION_WIDTH}px)")
        if meta_w > SECTION_WIDTH:
            errors.append(f"{prefix}.meta overflows {SECTION_WIDTH}px ({meta_w:.0f}px > {SECTION_WIDTH}px)")
        if left_w > 0 and meta_w > 0 and left_w + 20 + meta_w > SECTION_WIDTH:
            errors.append(
                f"{prefix}.{left_field} collides with meta ({left_w + 20 + meta_w:.0f}px > {SECTION_WIDTH}px)"
            )
        if title:
            tw = measure_fn(title, 21.0, family="serif", bold=True)
            if tw > SECTION_WIDTH:
                errors.append(f"{prefix}.title overflows {SECTION_WIDTH}px ({tw:.0f}px > {SECTION_WIDTH}px): {title!r}")
        return errors

    if variant == "ledger":
        if eyebrow:
            ew = measure_fn(eyebrow.upper(), 9.5, family="mono", bold=True, letter_spacing=1.1)
            if ew > SECTION_WIDTH:
                errors.append(f"{prefix}.eyebrow overflows {SECTION_WIDTH}px ({ew:.0f}px > {SECTION_WIDTH}px): {eyebrow!r}")
        x_cur = 0.0
        if index:
            iw = measure_fn(index, 13.0, family="mono", bold=True)
            if iw > 80:
                errors.append(f"{prefix}.index overflows 80px ({iw:.0f}px > 80px): {index!r}")
            x_cur = iw + 12.0
        tw = measure_fn(title, 17.0, family="sans", bold=True) if title else 0.0
        if meta:
            mw = measure_fn(meta.upper(), 10.0, family="mono", bold=True, letter_spacing=0.8)
            if mw > 300:
                errors.append(f"{prefix}.meta overflows 300px ({mw:.0f}px > 300px): {meta!r}")
            if x_cur + tw + 24.0 + mw > SECTION_WIDTH:
                errors.append(
                    f"{prefix}.title collides with meta ({x_cur + tw + 24.0 + mw:.0f}px > {SECTION_WIDTH}px): {title!r}"
                )
        elif x_cur + tw > SECTION_WIDTH:
            errors.append(f"{prefix}.title overflows {SECTION_WIDTH}px ({x_cur + tw:.0f}px > {SECTION_WIDTH}px): {title!r}")
        return errors

    # variant == "strip"
    x_text = 18
    if index:
        iw = measure_fn(index, 11.5, family="mono", bold=True)
        if iw > 44:
            errors.append(f"{prefix}.index overflows 44px ({iw:.0f}px > 44px): {index!r}")
        x_text = round(18 + iw + 12) + 14

    right_bound = SECTION_WIDTH - 14
    if meta:
        pw = _strip_meta_width(meta, measure_fn)
        if pw > 280:
            errors.append(f"{prefix}.meta pill overflows 280px ({pw}px > 280px): {meta!r}")
        right_bound = SECTION_WIDTH - 14 - pw - 14

    avail_w = right_bound - x_text
    if avail_w <= 0:
        errors.append(f"{prefix} leaves no horizontal space for title")
        return errors
    if eyebrow:
        ew = measure_fn(eyebrow.upper(), 9.5, family="mono", bold=True, letter_spacing=1.1)
        if ew > avail_w:
            errors.append(f"{prefix}.eyebrow overflows ({ew:.0f}px > {avail_w}px): {eyebrow!r}")
    if title:
        tw = measure_fn(title, 15.5, family="sans", bold=True)
        if tw > avail_w:
            errors.append(f"{prefix}.title overflows ({tw:.0f}px > {avail_w}px): {title!r}")
    return errors


def render_section_native(section: dict[str, Any]) -> str:
    """Render any section spec as a pure GitHub-Flavored Markdown heading + optional sub line."""
    if not isinstance(section, dict):
        raise ValueError("section must be an object")
    for field in ("title", "index", "eyebrow", "meta", "url"):
        if _has_xml_illegal_char(section.get(field)):
            raise ValueError(f"section.{field} contains XML-illegal control characters")
    raw_url = section.get("url")
    safe_url = ""
    if raw_url is not None:
        if not isinstance(raw_url, str):
            raise ValueError(f"section.url uses disallowed or invalid URL scheme: {raw_url!r}")
        if raw_url.strip():
            safe_url = _safe_md_url(raw_url)
            if not safe_url:
                raise ValueError(f"section.url uses disallowed or invalid URL scheme: {raw_url!r}")
    idx = _escape_sub_text(section.get("index"))
    title = _escape_sub_text(section.get("title"))
    if not title:
        raise ValueError("section module requires a non-empty 'title'")
    eyebrow = _escape_sub_text(section.get("eyebrow"))
    meta = _escape_sub_text(section.get("meta"))
    heading_text = f"{idx} · {title}" if idx else title
    heading_md = f"[{_escape_md_label(heading_text)}]({safe_url})" if safe_url else heading_text
    out = [f"## {heading_md}"]
    sub_parts = [p for p in (eyebrow, meta) if p]
    if sub_parts:
        out.append(f"<sub>{' · '.join(sub_parts)}</sub>")
    return "\n\n".join(out)


def render_section_svg(
    section: dict[str, Any],
    p: dict[str, str],
    *,
    sans: str,
    serif: str,
    mono: str,
    measure_fn: MeasureFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
    surface: Optional[str] = None,
) -> str:
    """Render an 820px/860px Markdown-outwards section divider (monograph, ledger, or strip)."""
    if not isinstance(section, dict):
        raise ValueError("section must be an object")
    variant = resolve_variant("section", section)
    if variant not in ("monograph", "ledger", "strip"):
        raise ValueError(f"render_section_svg supports monograph, ledger, or strip, got {variant!r}")
    effective_surface = resolve_surface(section, default_surface=surface, field="section.surface")
    for field in ("title", "index", "eyebrow", "meta"):
        if _has_xml_illegal_char(section.get(field)):
            raise ValueError(f"section.{field} contains XML-illegal control characters")

    title = _flatten_single_line(section.get("title"))
    if not title:
        raise ValueError("section module requires a non-empty 'title'")
    accent = color_fn(p, section.get("accent"), "cyan")
    index = _flatten_single_line(section.get("index"))
    eyebrow = _flatten_single_line(section.get("eyebrow"))
    meta = _flatten_single_line(section.get("meta"))

    if variant == "monograph":
        has_kicker = bool(index or eyebrow or meta)
        total_h = 62 if has_kicker else 44
        parts: list[str] = [
            f'  <line x1="0" y1="0.75" x2="{SECTION_WIDTH}" y2="0.75" stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>',
            f'  <rect x="0" y="0" width="36" height="2" fill="{accent}"/>',
        ]
        if has_kicker:
            x_cur = 0.0
            if index:
                parts.append(
                    f'  <text x="0" y="23" fill="{accent}" font-family="{mono}" font-size="10.5" '
                    f'font-weight="700" letter-spacing="0.8">{esc_fn(index)}</text>'
                )
                x_cur = measure_fn(index, 10.5, family="mono", bold=True, letter_spacing=0.8) + 10.0
            if eyebrow:
                if index:
                    parts.append(
                        f'  <text x="{x_cur:.1f}" y="23" fill="{p["dim"]}" font-family="{mono}" font-size="10.5">/</text>'
                    )
                    x_cur += 14.0
                parts.append(
                    f'  <text x="{x_cur:.1f}" y="23" fill="{p["dim"]}" font-family="{mono}" font-size="10" '
                    f'font-weight="600" letter-spacing="1.2">{esc_fn(eyebrow.upper())}</text>'
                )
            if meta:
                parts.append(
                    f'  <text x="{SECTION_WIDTH}" y="23" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
                    f'font-size="10" font-weight="600" letter-spacing="0.8">{esc_fn(meta.upper())}</text>'
                )
            parts.append(
                f'  <text x="0" y="51" fill="{p["fg"]}" font-family="{serif}" font-size="21" '
                f'font-weight="700">{esc_fn(title)}</text>'
            )
        else:
            parts.append(
                f'  <text x="0" y="34" fill="{p["fg"]}" font-family="{serif}" font-size="21" '
                f'font-weight="700">{esc_fn(title)}</text>'
            )
    elif variant == "ledger":
        total_h = 40 if eyebrow else 34
        y_main = 28 if eyebrow else 23
        parts = []
        if eyebrow:
            parts.append(
                f'  <text x="0" y="10" fill="{p["dim"]}" font-family="{mono}" font-size="9.5" '
                f'font-weight="600" letter-spacing="1.1">{esc_fn(eyebrow.upper())}</text>'
            )
        x_cur = 0.0
        if index:
            parts.append(
                f'  <text x="0" y="{y_main}" fill="{accent}" font-family="{mono}" font-size="13" '
                f'font-weight="700">{esc_fn(index)}</text>'
            )
            x_cur = measure_fn(index, 13.0, family="mono", bold=True) + 12.0
        parts.append(
            f'  <text x="{x_cur:.1f}" y="{y_main}" fill="{p["fg"]}" font-family="{sans}" '
            f'font-size="17" font-weight="700">{esc_fn(title)}</text>'
        )
        tw = measure_fn(title, 17.0, family="sans", bold=True)
        rule_x1 = x_cur + tw + 14.0
        if meta:
            mw = measure_fn(meta.upper(), 10.0, family="mono", bold=True, letter_spacing=0.8)
            rule_x2 = SECTION_WIDTH - mw - 14.0
            parts.append(
                f'  <text x="{SECTION_WIDTH}" y="{y_main - 1}" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="10" font-weight="600" letter-spacing="0.8">{esc_fn(meta.upper())}</text>'
            )
        else:
            rule_x2 = float(SECTION_WIDTH)
        if rule_x2 > rule_x1 + 12.0:
            parts.append(
                f'  <line x1="{rule_x1:.1f}" y1="{y_main - 5}" x2="{rule_x2:.1f}" y2="{y_main - 5}" '
                f'stroke="{p["border"]}" stroke-width="1"/>'
            )
    else:  # variant == "strip"
        total_h = 52 if eyebrow else 44
        parts = [
            f'  <rect x="0.5" y="0.5" width="{SECTION_WIDTH - 1}" height="{total_h - 1}" rx="6" '
            f'fill="{p["subcard"]}" fill-opacity="0.55" stroke="{p["border"]}"/>',
            f'  <rect x="0.5" y="9" width="2.5" height="{total_h - 18}" rx="1" fill="{accent}"/>',
        ]
        x_text = 18
        if index:
            parts.append(
                f'  <text x="18" y="{total_h / 2.0 + 4.0:.1f}" fill="{accent}" font-family="{mono}" '
                f'font-size="11.5" font-weight="700">{esc_fn(index)}</text>'
            )
            iw = measure_fn(index, 11.5, family="mono", bold=True)
            div_x = round(18 + iw + 12)
            parts.append(
                f'  <line x1="{div_x}" y1="11" x2="{div_x}" y2="{total_h - 11}" stroke="{p["border"]}" stroke-width="1"/>'
            )
            x_text = div_x + 14
        if eyebrow:
            parts.append(
                f'  <text x="{x_text}" y="19" fill="{p["dim"]}" font-family="{mono}" font-size="9.5" '
                f'font-weight="600" letter-spacing="1.1">{esc_fn(eyebrow.upper())}</text>'
            )
            parts.append(
                f'  <text x="{x_text}" y="39" fill="{p["fg"]}" font-family="{sans}" font-size="15.5" '
                f'font-weight="700">{esc_fn(title)}</text>'
            )
        else:
            parts.append(
                f'  <text x="{x_text}" y="27.5" fill="{p["fg"]}" font-family="{sans}" font-size="15.5" '
                f'font-weight="700">{esc_fn(title)}</text>'
            )
        if meta:
            pw = _strip_meta_width(meta, measure_fn)
            px = SECTION_WIDTH - 14 - pw
            py = (total_h - 21) / 2.0
            parts.append(
                f'  <rect x="{px + 0.5}" y="{py + 0.5:.1f}" width="{pw - 1}" height="21" rx="10.5" '
                f'fill="{p["card"]}" stroke="{p["border"]}"/>'
            )
            parts.append(
                f'  <text x="{px + pw / 2.0:.1f}" y="{py + 14.5:.1f}" text-anchor="middle" fill="{p["muted"]}" '
                f'font-family="{mono}" font-size="9.5" font-weight="600">{esc_fn(meta)}</text>'
            )

    inner = "\n".join(parts)
    return wrap_svg_surface(inner, SECTION_WIDTH, total_h, p, surface=effective_surface, pad_y=14)
