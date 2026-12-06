"""Markdown-outwards stats (KPI strip) component for markframe.

Variants:
- monograph : Booktabs 820px-inner top/bottom rules, open typographic columns, right-aligned delta tags, optional meta + caption.
- ticker    : Compact 820px-inner 44-58px tabular monospace telemetry strip bounded by thin hairlines with 2px accent ticks.
- tiles     : Recessed 820px-inner metric tiles (2-5 items) with 24px top-left accent ticks and no double-nested outer box.
- boxed     : Existing 860px framed dark/light KPI card (preserved as default for backwards compatibility).
- native    : Pure GitHub-Flavored Markdown 1-row metric table (zero SVGs emitted).
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from markframe.native import _clean_md_cell, _escape_md_label, _escape_sub_text, _flatten_single_line, _safe_md_url
from markframe.registry import get_component, resolve_variant
from markframe.surface import resolve_surface, validate_surface, wrap_svg_surface

STATS_WIDTH = 820
STATS_VARIANTS = get_component("stats").variants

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
_DEFAULT_ACCENTS = ("cyan", "teal", "blue", "violet", "amber")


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


def _clean_stats_cell(val: Any) -> str:
    return _clean_md_cell(val).replace("<", "&lt;").replace(">", "&gt;")


def derive_stats_alt(stats: dict[str, Any]) -> str:
    raw_alt = stats.get("alt")
    if isinstance(raw_alt, str):
        clean_alt = _flatten_single_line(raw_alt)
        if clean_alt:
            return clean_alt
    eyebrow = _flatten_single_line(stats.get("eyebrow"))
    items = stats.get("items")
    parts: list[str] = []
    if isinstance(items, list):
        for it in items:
            if not isinstance(it, dict):
                continue
            lbl = _flatten_single_line(it.get("label"))
            val = _flatten_single_line(it.get("value"))
            if lbl and val:
                parts.append(f"{lbl}: {val}")
            elif lbl or val:
                parts.append(lbl or val)
    summary = ", ".join(parts)
    if eyebrow and summary:
        return f"{eyebrow} -- {summary}"
    return summary or eyebrow or "Metrics"


def collect_stats_urls(stats: dict[str, Any], prefix: str = "stats") -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if isinstance(stats, dict) and isinstance(stats.get("url"), str) and stats["url"].strip():
        urls.append((f"{prefix}.url", stats["url"].strip()))
    return urls


def validate_stats_layout(
    stats: Any,
    *,
    measure_fn: MeasureFn,
    safe_url_fn: SafeUrlFn,
    boxed_validate_fn: Callable[[dict[str, Any], str, list[str]], None],
    prefix: str = "stats",
) -> list[str]:
    errors: list[str] = []
    if not isinstance(stats, dict):
        return [f"{prefix} must be an object"]

    try:
        variant = resolve_variant("stats", stats)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("stats."):
            msg = msg[len("stats.") :]
        return [f"{prefix}.{msg}"]

    if "url" in stats and stats["url"] is not None:
        if not isinstance(stats["url"], str) or not safe_url_fn(stats["url"]):
            errors.append(f"{prefix}.url uses disallowed or invalid URL scheme: {stats['url']!r}")
    if "alt" in stats and stats["alt"] is not None and not isinstance(stats["alt"], str):
        errors.append(f"{prefix}.alt must be a string")
    try:
        validate_surface(stats.get("surface"), field=f"{prefix}.surface")
    except ValueError as exc:
        errors.append(str(exc))

    _check_optional_color(stats.get("accent"), f"{prefix}.accent", errors)
    for field in ("eyebrow", "meta", "caption", "alt", "url"):
        _check_no_xml_illegal(stats.get(field), f"{prefix}.{field}", errors)

    items = stats.get("items")
    if not isinstance(items, list) or len(items) < 2 or len(items) > 5:
        count = len(items) if isinstance(items, list) else type(items).__name__
        errors.append(f"{prefix}.items must have 2 to 5 items, got {count}")
        return errors

    all_dicts = True
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"{prefix}.items[{idx}] must be an object")
            all_dicts = False
            continue
        _check_optional_color(item.get("accent"), f"{prefix}.items[{idx}].accent", errors)
        for field in ("label", "value", "detail", "delta"):
            _check_no_xml_illegal(item.get(field), f"{prefix}.items[{idx}].{field}", errors)
        if not _flatten_single_line(item.get("label")):
            errors.append(f"{prefix}.items[{idx}].label is required")
        if not _flatten_single_line(item.get("value")):
            errors.append(f"{prefix}.items[{idx}].value is required")

    if variant == "native":
        return errors

    if not all_dicts:
        return errors

    if variant == "boxed":
        boxed_validate_fn(stats, prefix, errors)
        return errors

    n = len(items)
    eyebrow = _flatten_single_line(stats.get("eyebrow"))
    meta = _flatten_single_line(stats.get("meta"))
    caption = _flatten_single_line(stats.get("caption"))

    if variant == "monograph":
        eb_w = measure_fn(eyebrow.upper(), 10.5, family="mono", bold=True, letter_spacing=1.0) if eyebrow else 0.0
        mw = measure_fn(meta.upper(), 10.0, family="mono", bold=True, letter_spacing=0.8) if meta else 0.0
        if eb_w > STATS_WIDTH:
            errors.append(f"{prefix}.eyebrow overflows {STATS_WIDTH}px ({eb_w:.0f}px > {STATS_WIDTH}px)")
        if mw > STATS_WIDTH:
            errors.append(f"{prefix}.meta overflows {STATS_WIDTH}px ({mw:.0f}px > {STATS_WIDTH}px)")
        if eb_w > 0 and mw > 0 and eb_w + 20 + mw > STATS_WIDTH:
            errors.append(f"{prefix}.eyebrow collides with meta ({eb_w + 20 + mw:.0f}px > {STATS_WIDTH}px)")

        col_w = STATS_WIDTH / n
        for idx, item in enumerate(items):
            pad_l = 0 if idx == 0 else 18
            pad_r = 0 if idx == n - 1 else 16
            avail_w = col_w - pad_l - pad_r
            label = _flatten_single_line(item.get("label"))
            value = _flatten_single_line(item.get("value"))
            delta = _flatten_single_line(item.get("delta"))
            detail = _flatten_single_line(item.get("detail"))
            if label:
                lw = 12.0 + measure_fn(label.upper(), 9.5, family="mono", bold=True, letter_spacing=0.9)
                if delta:
                    dw = measure_fn(delta, 9.5, family="mono", bold=True)
                    if lw + 8.0 + dw > avail_w + 1e-6:
                        errors.append(
                            f"{prefix}.items[{idx}].label collides with delta ({lw + 8 + dw:.0f}px > {avail_w:.0f}px)"
                        )
                elif lw > avail_w + 1e-6:
                    errors.append(f"{prefix}.items[{idx}].label overflows ({lw:.0f}px > {avail_w:.0f}px): {label!r}")
            if value:
                vw = measure_fn(value, 25.0, family="serif", bold=True)
                if vw > avail_w + 1e-6:
                    errors.append(f"{prefix}.items[{idx}].value overflows ({vw:.0f}px > {avail_w:.0f}px): {value!r}")
            if detail:
                det_w = measure_fn(detail, 11.5, family="sans")
                if det_w > avail_w + 1e-6:
                    errors.append(f"{prefix}.items[{idx}].detail overflows ({det_w:.0f}px > {avail_w:.0f}px): {detail!r}")
        if caption:
            cw = measure_fn(caption, 10.0, family="mono", letter_spacing=0.4)
            if cw > STATS_WIDTH:
                errors.append(f"{prefix}.caption overflows {STATS_WIDTH}px ({cw:.0f}px > {STATS_WIDTH}px)")
        return errors

    if variant == "ticker":
        eb_w = measure_fn(eyebrow.upper(), 9.5, family="mono", bold=True, letter_spacing=1.1) if eyebrow else 0.0
        mw = measure_fn(meta.upper(), 9.5, family="mono", bold=True, letter_spacing=0.8) if meta else 0.0
        if eb_w > STATS_WIDTH:
            errors.append(f"{prefix}.eyebrow overflows {STATS_WIDTH}px ({eb_w:.0f}px > {STATS_WIDTH}px)")
        if mw > STATS_WIDTH:
            errors.append(f"{prefix}.meta overflows {STATS_WIDTH}px ({mw:.0f}px > {STATS_WIDTH}px)")
        if eb_w > 0 and mw > 0 and eb_w + 20 + mw > STATS_WIDTH:
            errors.append(f"{prefix}.eyebrow collides with meta ({eb_w + 20 + mw:.0f}px > {STATS_WIDTH}px)")

        col_w = STATS_WIDTH / n
        for idx, item in enumerate(items):
            pad_l = 0 if idx == 0 else 16
            pad_r = 0 if idx == n - 1 else 14
            avail_w = col_w - pad_l - 11 - pad_r
            label = _flatten_single_line(item.get("label"))
            value = _flatten_single_line(item.get("value"))
            delta = _flatten_single_line(item.get("delta"))
            detail = _flatten_single_line(item.get("detail"))
            if label:
                lw = measure_fn(label.upper(), 9.0, family="mono", bold=True, letter_spacing=0.9)
                if delta:
                    dw = measure_fn(delta, 9.0, family="mono", bold=True)
                    if lw + 8.0 + dw > avail_w + 1e-6:
                        errors.append(
                            f"{prefix}.items[{idx}].label collides with delta ({lw + 8 + dw:.0f}px > {avail_w:.0f}px)"
                        )
                elif lw > avail_w + 1e-6:
                    errors.append(f"{prefix}.items[{idx}].label overflows ({lw:.0f}px > {avail_w:.0f}px): {label!r}")
            if value:
                vw = measure_fn(value, 18.0, family="mono", bold=True)
                if vw > avail_w + 1e-6:
                    errors.append(f"{prefix}.items[{idx}].value overflows ({vw:.0f}px > {avail_w:.0f}px): {value!r}")
            if detail:
                det_w = measure_fn(detail, 10.5, family="sans")
                if det_w > avail_w + 1e-6:
                    errors.append(f"{prefix}.items[{idx}].detail overflows ({det_w:.0f}px > {avail_w:.0f}px): {detail!r}")
        return errors

    # variant == "tiles"
    hdr_max = STATS_WIDTH - 28
    eb_w = measure_fn(eyebrow.upper(), 10.0, family="mono", bold=True, letter_spacing=0.9) if eyebrow else 0.0
    mw = measure_fn(meta.upper(), 9.5, family="mono", bold=True, letter_spacing=0.8) if meta else 0.0
    if eb_w > hdr_max:
        errors.append(f"{prefix}.eyebrow overflows {hdr_max}px ({eb_w:.0f}px > {hdr_max}px)")
    if mw > hdr_max:
        errors.append(f"{prefix}.meta overflows {hdr_max}px ({mw:.0f}px > {hdr_max}px)")
    if eb_w > 0 and mw > 0 and eb_w + 20 + mw > hdr_max:
        errors.append(f"{prefix}.eyebrow collides with meta ({eb_w + 20 + mw:.0f}px > {hdr_max}px)")

    gap = 12
    tile_w = (STATS_WIDTH - gap * (n - 1)) / n
    inner_w = tile_w - 28
    for idx, item in enumerate(items):
        label = _flatten_single_line(item.get("label"))
        value = _flatten_single_line(item.get("value"))
        delta = _flatten_single_line(item.get("delta"))
        detail = _flatten_single_line(item.get("detail"))
        if label:
            lw = measure_fn(label.upper(), 9.5, family="mono", bold=True, letter_spacing=0.8)
            if delta:
                dw = measure_fn(delta, 9.5, family="mono", bold=True)
                if lw + 8.0 + dw > inner_w + 1e-6:
                    errors.append(
                        f"{prefix}.items[{idx}].label collides with delta ({lw + 8 + dw:.0f}px > {inner_w:.0f}px)"
                    )
            elif lw > inner_w + 1e-6:
                errors.append(f"{prefix}.items[{idx}].label overflows ({lw:.0f}px > {inner_w:.0f}px): {label!r}")
        if value:
            vw = measure_fn(value, 22.0, family="serif", bold=True)
            if vw > inner_w + 1e-6:
                errors.append(f"{prefix}.items[{idx}].value overflows ({vw:.0f}px > {inner_w:.0f}px): {value!r}")
        if detail:
            det_w = measure_fn(detail, 11.0, family="sans")
            if det_w > inner_w + 1e-6:
                errors.append(f"{prefix}.items[{idx}].detail overflows ({det_w:.0f}px > {inner_w:.0f}px): {detail!r}")
    if caption:
        cw = measure_fn(caption, 10.0, family="mono", letter_spacing=0.4)
        if cw > STATS_WIDTH:
            errors.append(f"{prefix}.caption overflows {STATS_WIDTH}px ({cw:.0f}px > {STATS_WIDTH}px)")
    return errors


def render_stats_native(stats: dict[str, Any]) -> str:
    """Render any stats spec as a pure GitHub-Flavored Markdown 1-row metric table."""
    if not isinstance(stats, dict):
        raise ValueError("stats must be an object")
    for field in ("eyebrow", "meta", "caption", "url"):
        if _has_xml_illegal_char(stats.get(field)):
            raise ValueError(f"stats.{field} contains XML-illegal control characters")
    raw_url = stats.get("url")
    safe_url = ""
    if raw_url is not None:
        if not isinstance(raw_url, str):
            raise ValueError(f"stats.url uses disallowed or invalid URL scheme: {raw_url!r}")
        if raw_url.strip():
            safe_url = _safe_md_url(raw_url)
            if not safe_url:
                raise ValueError(f"stats.url uses disallowed or invalid URL scheme: {raw_url!r}")

    raw_items = stats.get("items")
    if not isinstance(raw_items, list) or len(raw_items) < 2 or len(raw_items) > 5:
        count = len(raw_items) if isinstance(raw_items, list) else type(raw_items).__name__
        raise ValueError(f"stats module requires 2 to 5 items, got {count}")
    if not all(isinstance(it, dict) for it in raw_items):
        raise ValueError("stats.items must contain objects")

    headers: list[str] = []
    cells: list[str] = []
    for idx, it in enumerate(raw_items):
        for field in ("label", "value", "detail", "delta"):
            if _has_xml_illegal_char(it.get(field)):
                raise ValueError(f"stats.items[{idx}].{field} contains XML-illegal control characters")
        lbl = _clean_stats_cell(it.get("label"))
        val = _clean_stats_cell(it.get("value"))
        if not lbl:
            raise ValueError(f"stats.items[{idx}].label is required")
        if not val:
            raise ValueError(f"stats.items[{idx}].value is required")
        delta = _clean_stats_cell(it.get("delta"))
        detail = _clean_stats_cell(it.get("detail"))
        headers.append(lbl)
        cell = f"**{val}**"
        if delta:
            cell += f" · {delta}"
        if detail:
            cell += f" ({detail})"
        cells.append(cell)

    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(":---" for _ in raw_items) + " |",
        "| " + " | ".join(cells) + " |",
    ]
    eyebrow = _escape_sub_text(stats.get("eyebrow"))
    meta = _escape_sub_text(stats.get("meta"))
    top_text = " · ".join(p for p in (eyebrow, meta) if p)
    if top_text:
        top_md = f"[{_escape_md_label(top_text)}]({safe_url})" if safe_url else top_text
        lines.insert(0, f"<sub>{top_md}</sub>\n")
    caption = _escape_sub_text(stats.get("caption"))
    if caption:
        cap_md = f"[{_escape_md_label(caption)}]({safe_url})" if (safe_url and not top_text) else caption
        lines.append(f"\n<sub>{cap_md}</sub>")
    return "\n".join(lines)


def render_stats_svg(
    stats: dict[str, Any],
    p: dict[str, str],
    *,
    sans: str,
    serif: str,
    mono: str,
    color_fn: ColorFn,
    esc_fn: EscFn,
    surface: Optional[str] = None,
) -> str:
    """Render an 820px/860px Markdown-outwards stats strip (monograph, ticker, or tiles)."""
    if not isinstance(stats, dict):
        raise ValueError("stats must be an object")
    variant = resolve_variant("stats", stats)
    if variant not in ("monograph", "ticker", "tiles"):
        raise ValueError(f"render_stats_svg supports monograph, ticker, or tiles, got {variant!r}")
    effective_surface = resolve_surface(stats, default_surface=surface, field="stats.surface")
    for field in ("eyebrow", "meta", "caption"):
        if _has_xml_illegal_char(stats.get(field)):
            raise ValueError(f"stats.{field} contains XML-illegal control characters")

    raw_items = stats.get("items")
    if not isinstance(raw_items, list) or len(raw_items) < 2 or len(raw_items) > 5:
        count = len(raw_items) if isinstance(raw_items, list) else type(raw_items).__name__
        raise ValueError(f"stats module requires 2 to 5 items, got {count}")
    if not all(isinstance(it, dict) for it in raw_items):
        raise ValueError("stats.items must contain objects")

    clean_items: list[dict[str, Any]] = []
    for idx, it in enumerate(raw_items):
        for field in ("label", "value", "detail", "delta"):
            if _has_xml_illegal_char(it.get(field)):
                raise ValueError(f"stats.items[{idx}].{field} contains XML-illegal control characters")
        label = _flatten_single_line(it.get("label"))
        value = _flatten_single_line(it.get("value"))
        if not label:
            raise ValueError(f"stats.items[{idx}].label is required")
        if not value:
            raise ValueError(f"stats.items[{idx}].value is required")
        clean_items.append(
            {
                "label": label,
                "value": value,
                "detail": _flatten_single_line(it.get("detail")),
                "delta": _flatten_single_line(it.get("delta")),
                "accent": color_fn(p, it.get("accent"), _DEFAULT_ACCENTS[idx % len(_DEFAULT_ACCENTS)]),
            }
        )

    n = len(clean_items)
    eyebrow = _flatten_single_line(stats.get("eyebrow"))
    meta = _flatten_single_line(stats.get("meta"))
    caption = _flatten_single_line(stats.get("caption"))
    has_header = bool(eyebrow or meta)
    has_detail = any(it["detail"] for it in clean_items)
    top_accent = color_fn(p, stats.get("accent"), "cyan")

    if variant == "monograph":
        parts: list[str] = [
            f'  <line x1="0" y1="0.75" x2="{STATS_WIDTH}" y2="0.75" stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>',
            f'  <rect x="0" y="0" width="32" height="2" fill="{top_accent}"/>',
        ]
        if has_header:
            if eyebrow:
                parts.append(
                    f'  <text x="0" y="23" fill="{p["fg"]}" font-family="{mono}" font-size="10.5" '
                    f'font-weight="600" letter-spacing="1.0">{esc_fn(eyebrow.upper())}</text>'
                )
            if meta:
                parts.append(
                    f'  <text x="{STATS_WIDTH}" y="23" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
                    f'font-size="10" font-weight="600" letter-spacing="0.8">{esc_fn(meta.upper())}</text>'
                )
            parts.append(f'  <line x1="0" y1="34.5" x2="{STATS_WIDTH}" y2="34.5" stroke="{p["border"]}" stroke-width="1"/>')
            y0 = 46
        else:
            y0 = 14

        col_w = STATS_WIDTH / n
        band_h = 74 if has_detail else 56
        for idx, it in enumerate(clean_items):
            x0 = idx * col_w
            pad_l = 0 if idx == 0 else 18
            pad_r = 0 if idx == n - 1 else 16
            tx = x0 + pad_l
            rx = x0 + col_w - pad_r
            accent = it["accent"]
            if idx > 0:
                parts.append(
                    f'  <line x1="{x0:.1f}" y1="{y0 + 4}" x2="{x0:.1f}" y2="{y0 + band_h - 6}" '
                    f'stroke="{p["border"]}" stroke-width="1"/>'
                )
            parts.append(f'  <circle cx="{tx + 3:.1f}" cy="{y0 + 10}" r="2.5" fill="{accent}"/>')
            parts.append(
                f'  <text x="{tx + 12:.1f}" y="{y0 + 13.5}" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="9.5" font-weight="600" letter-spacing="0.9">{esc_fn(it["label"].upper())}</text>'
            )
            if it["delta"]:
                parts.append(
                    f'  <text x="{rx:.1f}" y="{y0 + 13.5}" text-anchor="end" fill="{accent}" font-family="{mono}" '
                    f'font-size="9.5" font-weight="600">{esc_fn(it["delta"])}</text>'
                )
            parts.append(
                f'  <text x="{tx:.1f}" y="{y0 + 44}" fill="{p["fg"]}" font-family="{serif}" '
                f'font-size="25" font-weight="700">{esc_fn(it["value"])}</text>'
            )
            if it["detail"]:
                parts.append(
                    f'  <text x="{tx:.1f}" y="{y0 + 64}" fill="{p["muted"]}" font-family="{sans}" '
                    f'font-size="11.5">{esc_fn(it["detail"])}</text>'
                )

        y_bot = y0 + band_h + 6
        parts.append(
            f'  <line x1="0" y1="{y_bot + 0.75}" x2="{STATS_WIDTH}" y2="{y_bot + 0.75}" '
            f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
        )
        if caption:
            parts.append(
                f'  <text x="0" y="{y_bot + 21}" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="10" letter-spacing="0.4">{esc_fn(caption)}</text>'
            )
            total_h = y_bot + 30
        else:
            total_h = y_bot + 4
    elif variant == "ticker":
        parts = []
        y_top = 0
        if has_header:
            if eyebrow:
                parts.append(
                    f'  <text x="0" y="11" fill="{p["dim"]}" font-family="{mono}" font-size="9.5" '
                    f'font-weight="600" letter-spacing="1.1">{esc_fn(eyebrow.upper())}</text>'
                )
            if meta:
                parts.append(
                    f'  <text x="{STATS_WIDTH}" y="11" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
                    f'font-size="9.5" font-weight="600" letter-spacing="0.8">{esc_fn(meta.upper())}</text>'
                )
            y_top = 20

        band_h = 58 if has_detail else 44
        parts.append(
            f'  <line x1="0" y1="{y_top + 0.5}" x2="{STATS_WIDTH}" y2="{y_top + 0.5}" stroke="{p["border"]}" stroke-width="1"/>'
        )
        col_w = STATS_WIDTH / n
        for idx, it in enumerate(clean_items):
            x0 = idx * col_w
            accent = it["accent"]
            if idx > 0:
                parts.append(
                    f'  <line x1="{x0:.1f}" y1="{y_top + 10}" x2="{x0:.1f}" y2="{y_top + band_h - 10}" '
                    f'stroke="{p["border"]}" stroke-width="1"/>'
                )
            pad_l = 0 if idx == 0 else 16
            pad_r = 0 if idx == n - 1 else 14
            bx = x0 + pad_l
            rx = x0 + col_w - pad_r
            parts.append(
                f'  <rect x="{bx:.1f}" y="{y_top + 11}" width="2" height="{band_h - 22}" rx="1" fill="{accent}"/>'
            )
            tx = bx + 11
            parts.append(
                f'  <text x="{tx:.1f}" y="{y_top + 20}" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="9" font-weight="600" letter-spacing="0.9">{esc_fn(it["label"].upper())}</text>'
            )
            if it["delta"]:
                parts.append(
                    f'  <text x="{rx:.1f}" y="{y_top + 20}" text-anchor="end" fill="{accent}" font-family="{mono}" '
                    f'font-size="9" font-weight="600">{esc_fn(it["delta"])}</text>'
                )
            parts.append(
                f'  <text x="{tx:.1f}" y="{y_top + 39}" fill="{p["fg"]}" font-family="{mono}" '
                f'font-size="18" font-weight="700">{esc_fn(it["value"])}</text>'
            )
            if it["detail"]:
                parts.append(
                    f'  <text x="{tx:.1f}" y="{y_top + 52}" fill="{p["muted"]}" font-family="{sans}" '
                    f'font-size="10.5">{esc_fn(it["detail"])}</text>'
                )
        y_bot = y_top + band_h
        parts.append(
            f'  <line x1="0" y1="{y_bot + 0.5}" x2="{STATS_WIDTH}" y2="{y_bot + 0.5}" stroke="{p["border"]}" stroke-width="1"/>'
        )
        total_h = y_bot + 2
    else:  # variant == "tiles"
        parts = []
        y_tile = 0
        if has_header:
            parts.append(
                f'  <rect x="0.5" y="0.5" width="{STATS_WIDTH - 1}" height="32" rx="6" '
                f'fill="{p["subcard"]}" stroke="{p["border"]}"/>'
            )
            if eyebrow:
                parts.append(
                    f'  <text x="14" y="20" fill="{p["fg"]}" font-family="{mono}" font-size="10" '
                    f'font-weight="600" letter-spacing="0.9">{esc_fn(eyebrow.upper())}</text>'
                )
            if meta:
                parts.append(
                    f'  <text x="{STATS_WIDTH - 14}" y="20" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
                    f'font-size="9.5" font-weight="600" letter-spacing="0.8">{esc_fn(meta.upper())}</text>'
                )
            y_tile = 42

        gap = 12
        tile_w = (STATS_WIDTH - gap * (n - 1)) / n
        tile_h = 80 if has_detail else 64
        for idx, it in enumerate(clean_items):
            x0 = idx * (tile_w + gap)
            accent = it["accent"]
            parts.append(
                f'  <rect x="{x0 + 0.5:.1f}" y="{y_tile + 0.5}" width="{tile_w - 1:.1f}" height="{tile_h - 1}" '
                f'rx="6" fill="{p["subcard"]}" fill-opacity="0.55" stroke="{p["border"]}"/>'
            )
            parts.append(f'  <rect x="{x0 + 14:.1f}" y="{y_tile}" width="24" height="2" fill="{accent}"/>')
            parts.append(
                f'  <text x="{x0 + 14:.1f}" y="{y_tile + 21}" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="9.5" font-weight="600" letter-spacing="0.8">{esc_fn(it["label"].upper())}</text>'
            )
            if it["delta"]:
                parts.append(
                    f'  <text x="{x0 + tile_w - 14:.1f}" y="{y_tile + 21}" text-anchor="end" fill="{accent}" '
                    f'font-family="{mono}" font-size="9.5" font-weight="600">{esc_fn(it["delta"])}</text>'
                )
            val_y = y_tile + (49 if has_detail else 48)
            parts.append(
                f'  <text x="{x0 + 14:.1f}" y="{val_y}" fill="{p["fg"]}" font-family="{serif}" '
                f'font-size="22" font-weight="700">{esc_fn(it["value"])}</text>'
            )
            if it["detail"]:
                parts.append(
                    f'  <text x="{x0 + 14:.1f}" y="{y_tile + 68}" fill="{p["muted"]}" font-family="{sans}" '
                    f'font-size="11">{esc_fn(it["detail"])}</text>'
                )
        y_bot = y_tile + tile_h
        if caption:
            parts.append(
                f'  <text x="0" y="{y_bot + 18}" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="10" letter-spacing="0.4">{esc_fn(caption)}</text>'
            )
            total_h = y_bot + 26
        else:
            total_h = y_bot + 2

    inner = "\n".join(parts)
    return wrap_svg_surface(inner, STATS_WIDTH, total_h, p, surface=effective_surface)
