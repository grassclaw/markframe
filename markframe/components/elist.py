"""Editorial numbered list component for markframe (Swiss 2-col grid, ruled rows, native GFM).

Variants:
- grid   : 820px-inner borderless Swiss 2-column numbered spec grid (2-6 items) with hairlines and mono tags.
- ruled  : 820px-inner single-column hairline-ruled list (2-8 items), crisp on desktop and 390px mobile.
- native : Pure GitHub-Flavored Markdown bold-lead bullet list with optional inline code tags (zero SVGs).
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from markframe.native import _escape_md_label, _escape_sub_text, _flatten_single_line, _md_code_span, _safe_md_url
from markframe.registry import get_component, resolve_variant
from markframe.surface import resolve_surface, validate_surface, wrap_svg_surface

LIST_WIDTH = 820
LIST_VARIANTS = get_component("list").variants

MeasureFn = Callable[..., float]
ColorFn = Callable[[dict[str, str], Optional[str], str], str]
EscFn = Callable[[str], str]
SafeUrlFn = Callable[[str], bool]

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")
_ANCHOR_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_VALID_COLOR_NAMES = frozenset(
    {
        "bg", "card", "subcard", "chip", "border", "border_light", "fg",
        "muted", "dim", "cyan", "blue", "violet", "teal", "amber", "coral",
    }
)
_ITEM_ACCENTS = ("cyan", "teal", "blue", "violet", "amber")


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


def resolve_list_anchor(elist: dict[str, Any], field: str = "list.anchor") -> Optional[str]:
    raw = elist.get("anchor")
    if raw is None:
        return None
    if not isinstance(raw, str) or not _ANCHOR_RE.fullmatch(raw):
        raise ValueError(f"{field} must match ^[a-z0-9][a-z0-9_-]*$, got {raw!r}")
    return raw


def _wrap_text(raw: Any, max_px: float, font_size: float, measure_fn: MeasureFn) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [_flatten_single_line(x) for x in raw if _flatten_single_line(x)]
    if not isinstance(raw, str):
        return []
    text = _flatten_single_line(raw)
    if not text:
        return []
    words = text.split()
    lines: list[str] = []
    cur = ""
    for word in words:
        cand = f"{cur} {word}".strip()
        if not cur or measure_fn(cand, font_size, family="sans") <= max_px:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _tag_pill_width(tag: str, measure_fn: MeasureFn) -> int:
    return max(56, round(measure_fn(tag, 9.5, family="mono", bold=True) + 18))


def derive_list_alt(elist: dict[str, Any]) -> str:
    raw_alt = elist.get("alt")
    if isinstance(raw_alt, str):
        clean_alt = _flatten_single_line(raw_alt)
        if clean_alt:
            return clean_alt
    title = _flatten_single_line(elist.get("title")) or _flatten_single_line(elist.get("eyebrow"))
    items = elist.get("items")
    count = len(items) if isinstance(items, list) else 0
    if title:
        return f"{title} ({count} items)" if count else title
    return f"Editorial list ({count} items)" if count else "Editorial list"


def collect_list_urls(elist: dict[str, Any], prefix: str = "list") -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if isinstance(elist, dict) and isinstance(elist.get("url"), str) and elist["url"].strip():
        urls.append((f"{prefix}.url", elist["url"].strip()))
    return urls


def validate_list_layout(
    elist: Any,
    *,
    measure_fn: MeasureFn,
    safe_url_fn: SafeUrlFn,
    prefix: str = "list",
) -> list[str]:
    errors: list[str] = []
    if not isinstance(elist, dict):
        return [f"{prefix} must be an object"]

    try:
        variant = resolve_variant("list", elist)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("list."):
            msg = msg[len("list.") :]
        return [f"{prefix}.{msg}"]

    if "url" in elist and elist["url"] is not None:
        if not isinstance(elist["url"], str) or not safe_url_fn(elist["url"]):
            errors.append(f"{prefix}.url uses disallowed or invalid URL scheme: {elist['url']!r}")
    if "alt" in elist and elist["alt"] is not None and not isinstance(elist["alt"], str):
        errors.append(f"{prefix}.alt must be a string")
    if "copy_fallback" in elist and not isinstance(elist["copy_fallback"], bool):
        errors.append(f"{prefix}.copy_fallback must be a boolean")

    try:
        resolve_list_anchor(elist, field=f"{prefix}.anchor")
    except ValueError as exc:
        errors.append(str(exc))
    try:
        validate_surface(elist.get("surface"), field=f"{prefix}.surface")
    except ValueError as exc:
        errors.append(str(exc))

    _check_optional_color(elist.get("accent"), f"{prefix}.accent", errors)
    for field in ("eyebrow", "title", "meta", "caption", "alt", "url", "anchor"):
        _check_no_xml_illegal(elist.get(field), f"{prefix}.{field}", errors)

    items = elist.get("items")
    max_items = 6 if variant == "grid" else 8
    if not isinstance(items, list) or len(items) < 2 or len(items) > max_items:
        errors.append(f"{prefix}.items must contain 2 to {max_items} item objects")
        return errors

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"{prefix}.items[{idx}] must be an object")
            continue
        _check_optional_color(item.get("accent"), f"{prefix}.items[{idx}].accent", errors)
        for ifield in ("index", "title", "tag"):
            _check_no_xml_illegal(item.get(ifield), f"{prefix}.items[{idx}].{ifield}", errors)
        if not _flatten_single_line(item.get("title")):
            errors.append(f"{prefix}.items[{idx}].title is required")
        for dfield in ("text", "lines"):
            raw_desc = item.get(dfield)
            if raw_desc is not None:
                if isinstance(raw_desc, str):
                    _check_no_xml_illegal(raw_desc, f"{prefix}.items[{idx}].{dfield}", errors)
                elif isinstance(raw_desc, list) and all(isinstance(x, str) for x in raw_desc):
                    for li, x in enumerate(raw_desc):
                        _check_no_xml_illegal(x, f"{prefix}.items[{idx}].{dfield}[{li}]", errors)
                else:
                    errors.append(f"{prefix}.items[{idx}].{dfield} must be a string or list of strings")

    if variant == "native":
        return errors

    eyebrow = _flatten_single_line(elist.get("eyebrow"))
    title = _flatten_single_line(elist.get("title"))
    meta = _flatten_single_line(elist.get("meta"))
    caption = _flatten_single_line(elist.get("caption"))
    ew = measure_fn(eyebrow.upper(), 10.0, family="mono", bold=True, letter_spacing=1.1) if eyebrow else 0.0
    mw = measure_fn(meta.upper(), 10.0, family="mono", bold=True, letter_spacing=0.8) if meta else 0.0
    if ew > LIST_WIDTH:
        errors.append(f"{prefix}.eyebrow overflows {LIST_WIDTH}px ({ew:.0f}px > {LIST_WIDTH}px): {eyebrow!r}")
    if mw > LIST_WIDTH:
        errors.append(f"{prefix}.meta overflows {LIST_WIDTH}px ({mw:.0f}px > {LIST_WIDTH}px): {meta!r}")
    if eyebrow and meta and ew + 20 + mw > LIST_WIDTH:
        errors.append(f"{prefix}.eyebrow collides with meta ({ew + 20 + mw:.0f}px > {LIST_WIDTH}px)")
    if title:
        tw = measure_fn(title, 20.0, family="serif", bold=True)
        if tw > LIST_WIDTH:
            errors.append(f"{prefix}.title overflows {LIST_WIDTH}px ({tw:.0f}px > {LIST_WIDTH}px): {title!r}")
    if caption:
        cw = measure_fn(caption.upper(), 10.0, family="mono", letter_spacing=0.5)
        if cw > LIST_WIDTH:
            errors.append(f"{prefix}.caption overflows {LIST_WIDTH}px ({cw:.0f}px > {LIST_WIDTH}px)")

    if variant == "grid":
        col_w = 398
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            num = _flatten_single_line(item.get("index")) or f"{idx + 1:02d}"
            nw = measure_fn(num, 11.0, family="mono", bold=True, letter_spacing=0.8)
            if nw > 24:
                errors.append(f"{prefix}.items[{idx}].index overflows 24px ({nw:.0f}px > 24px): {num!r}")
            tag = _flatten_single_line(item.get("tag"))
            tag_w = _tag_pill_width(tag, measure_fn) if tag else 0
            if tag_w > 130:
                errors.append(f"{prefix}.items[{idx}].tag overflows 130px ({tag_w}px > 130px): {tag!r}")
            ititle = _flatten_single_line(item.get("title"))
            title_avail = col_w - 28 - (tag_w + 10 if tag else 0)
            if ititle:
                itw = measure_fn(ititle, 14.0, family="sans", bold=True)
                if itw > title_avail:
                    errors.append(f"{prefix}.items[{idx}].title overflows grid cell ({itw:.0f}px > {title_avail}px): {ititle!r}")
            raw_desc = item.get("text") if item.get("text") is not None else item.get("lines")
            if raw_desc is not None and isinstance(raw_desc, (str, list)):
                desc_avail = col_w - 28
                d_lines = _wrap_text(raw_desc, desc_avail, 12.5, measure_fn)
                if len(d_lines) > 3:
                    errors.append(f"{prefix}.items[{idx}].text wraps to {len(d_lines)} lines (max 3)")
                for di, dl in enumerate(d_lines[:3]):
                    dw = measure_fn(dl, 12.5, family="sans")
                    if dw > desc_avail:
                        errors.append(f"{prefix}.items[{idx}].text[{di}] overflows grid cell ({dw:.0f}px > {desc_avail}px): {dl!r}")
        return errors

    # variant == "ruled"
    max_title_w = 0.0
    max_tag_w = 0
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        num = _flatten_single_line(item.get("index")) or f"{idx + 1:02d}"
        nw = measure_fn(num, 11.0, family="mono", bold=True)
        if nw > 34:
            errors.append(f"{prefix}.items[{idx}].index overflows 34px ({nw:.0f}px > 34px): {num!r}")
        ititle = _flatten_single_line(item.get("title"))
        if ititle:
            itw = measure_fn(ititle, 13.5, family="sans", bold=True)
            if itw > 220:
                errors.append(f"{prefix}.items[{idx}].title overflows 220px ({itw:.0f}px > 220px): {ititle!r}")
            max_title_w = max(max_title_w, itw)
        tag = _flatten_single_line(item.get("tag"))
        if tag:
            tw = _tag_pill_width(tag, measure_fn)
            if tw > 130:
                errors.append(f"{prefix}.items[{idx}].tag overflows 130px ({tw}px > 130px): {tag!r}")
            max_tag_w = max(max_tag_w, tw)

    desc_x = 34 + min(220.0, max_title_w) + 18.0
    desc_right = LIST_WIDTH - (max_tag_w + 14 if max_tag_w else 0)
    desc_avail = desc_right - desc_x
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        raw_desc = item.get("text") if item.get("text") is not None else item.get("lines")
        if raw_desc is not None and isinstance(raw_desc, (str, list)):
            d_lines = _wrap_text(raw_desc, desc_avail, 12.5, measure_fn)
            if len(d_lines) > 2:
                errors.append(f"{prefix}.items[{idx}].text wraps to {len(d_lines)} lines (max 2)")
            for di, dl in enumerate(d_lines[:2]):
                dw = measure_fn(dl, 12.5, family="sans")
                if dw > desc_avail:
                    errors.append(f"{prefix}.items[{idx}].text[{di}] overflows ruled row ({dw:.0f}px > {desc_avail:.0f}px): {dl!r}")
    return errors


def _check_nested_list_control_chars(elist: dict[str, Any]) -> None:
    for field in ("eyebrow", "title", "meta", "caption", "url"):
        if _has_xml_illegal_char(elist.get(field)):
            raise ValueError(f"list.{field} contains XML-illegal control characters")
    items = elist.get("items")
    if isinstance(items, list):
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            for ifield in ("index", "title", "tag"):
                if _has_xml_illegal_char(item.get(ifield)):
                    raise ValueError(f"list.items[{idx}].{ifield} contains XML-illegal control characters")
            for dfield in ("text", "lines"):
                val = item.get(dfield)
                if isinstance(val, str) and _has_xml_illegal_char(val):
                    raise ValueError(f"list.items[{idx}].{dfield} contains XML-illegal control characters")
                if isinstance(val, list):
                    for li, x in enumerate(val):
                        if _has_xml_illegal_char(x):
                            raise ValueError(f"list.items[{idx}].{dfield}[{li}] contains XML-illegal control characters")


def render_list_native(elist: dict[str, Any], *, include_anchor: bool = True) -> str:
    """Render any editorial list spec as pure GitHub-Flavored Markdown (zero SVGs)."""
    if not isinstance(elist, dict):
        raise ValueError("list must be an object")
    anchor = resolve_list_anchor(elist) if include_anchor else None
    _check_nested_list_control_chars(elist)
    raw_url = elist.get("url")
    safe_url = ""
    if raw_url is not None:
        if not isinstance(raw_url, str):
            raise ValueError(f"list.url uses disallowed or invalid URL scheme: {raw_url!r}")
        if raw_url.strip():
            safe_url = _safe_md_url(raw_url)
            if not safe_url:
                raise ValueError(f"list.url uses disallowed or invalid URL scheme: {raw_url!r}")

    out: list[str] = []
    if anchor:
        out.append(f'<a id="{anchor}"></a>')
    title = _escape_sub_text(elist.get("title"))
    eb = _escape_sub_text(elist.get("eyebrow"))
    meta = _escape_sub_text(elist.get("meta"))
    if title:
        h_md = f"[{_escape_md_label(title)}]({safe_url})" if safe_url else title
        out.append(f"### {h_md}")
    sub = " · ".join(part for part in (eb, meta) if part)
    if sub:
        out.append(f"<sub>{sub}</sub>")

    items = elist.get("items") or []
    lines: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        ititle = _escape_sub_text(item.get("title"))
        raw_desc = item.get("text") if item.get("text") is not None else item.get("lines")
        if isinstance(raw_desc, list):
            desc = " ".join(_escape_sub_text(x) for x in raw_desc if _escape_sub_text(x))
        else:
            desc = _escape_sub_text(raw_desc)
        tag = _flatten_single_line(item.get("tag"))
        tag_md = f" ({_md_code_span(tag)})" if tag else ""
        if ititle and desc:
            lines.append(f"- **{ititle}** — {desc}{tag_md}")
        elif ititle:
            lines.append(f"- **{ititle}**{tag_md}")
    if lines:
        out.append("\n".join(lines))
    caption = _escape_sub_text(elist.get("caption"))
    if caption:
        out.append(f"<sub>{caption}</sub>")
    return "\n\n".join(out)


def render_list_svg(
    elist: dict[str, Any],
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
    """Render an 820px/860px editorial numbered list SVG (grid or ruled)."""
    if not isinstance(elist, dict):
        raise ValueError("list must be an object")
    variant = resolve_variant("list", elist)
    if variant not in ("grid", "ruled"):
        raise ValueError(f"render_list_svg supports grid or ruled, got {variant!r}")
    effective_surface = resolve_surface(elist, default_surface=surface, field="list.surface")
    _check_nested_list_control_chars(elist)

    items = elist.get("items")
    if not isinstance(items, list) or len(items) < 2:
        raise ValueError("list module requires at least 2 item objects")

    default_acc = elist.get("accent")
    eyebrow = _flatten_single_line(elist.get("eyebrow"))
    title = _flatten_single_line(elist.get("title"))
    meta = _flatten_single_line(elist.get("meta"))
    caption = _flatten_single_line(elist.get("caption"))

    parts: list[str] = []
    y_top = 0.0
    if eyebrow or meta:
        if eyebrow:
            parts.append(
                f'  <text x="0" y="12" fill="{color_fn(p, default_acc, "cyan")}" font-family="{mono}" '
                f'font-size="10" font-weight="700" letter-spacing="1.1">{esc_fn(eyebrow.upper())}</text>'
            )
        if meta:
            parts.append(
                f'  <text x="{LIST_WIDTH}" y="12" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="10" font-weight="600" letter-spacing="0.8">{esc_fn(meta.upper())}</text>'
            )
        y_top = 24.0
    if title:
        parts.append(
            f'  <text x="0" y="{y_top + 18:.1f}" fill="{p["fg"]}" font-family="{serif}" font-size="20" '
            f'font-weight="700">{esc_fn(title)}</text>'
        )
        y_top += 34.0

    if variant == "grid":
        col_w = 398
        gutter = 24
        y_cur = y_top
        for row_idx in range(0, len(items), 2):
            pair = items[row_idx : row_idx + 2]
            row_h = 0.0
            prepared: list[tuple[int, dict[str, Any], list[str]]] = []
            for offset, item in enumerate(pair):
                raw_desc = item.get("text") if item.get("text") is not None else item.get("lines")
                d_lines = _wrap_text(raw_desc, col_w - 28, 12.5, measure_fn)[:3] if raw_desc is not None else []
                cell_h = 34.0 + (len(d_lines) * 18.0 + 10.0 if d_lines else 8.0)
                row_h = max(row_h, cell_h)
                prepared.append((row_idx + offset, item, d_lines))

            for col_idx, (abs_idx, item, d_lines) in enumerate(prepared):
                cx = col_idx * (col_w + gutter)
                acc_tok = item.get("accent") or default_acc or _ITEM_ACCENTS[abs_idx % len(_ITEM_ACCENTS)]
                acc = color_fn(p, acc_tok, "cyan")
                num = _flatten_single_line(item.get("index")) or f"{abs_idx + 1:02d}"
                ititle = _flatten_single_line(item.get("title"))
                tag = _flatten_single_line(item.get("tag"))
                parts.append(
                    f'  <line x1="{cx}" y1="{y_cur + 0.5:.1f}" x2="{cx + col_w}" y2="{y_cur + 0.5:.1f}" '
                    f'stroke="{p["border"]}" stroke-width="1"/>'
                )
                parts.append(f'  <rect x="{cx}" y="{y_cur:.1f}" width="24" height="2" fill="{acc}"/>')
                parts.append(
                    f'  <text x="{cx}" y="{y_cur + 24:.1f}" fill="{acc}" font-family="{mono}" font-size="11" '
                    f'font-weight="700" letter-spacing="0.8">{esc_fn(num)}</text>'
                )
                parts.append(
                    f'  <text x="{cx + 28}" y="{y_cur + 24:.1f}" fill="{p["fg"]}" font-family="{sans}" '
                    f'font-size="14" font-weight="700">{esc_fn(ititle)}</text>'
                )
                if tag:
                    tw = _tag_pill_width(tag, measure_fn)
                    tx = cx + col_w - tw
                    parts.append(
                        f'  <rect x="{tx + 0.5:.1f}" y="{y_cur + 10.5:.1f}" width="{tw - 1}" height="19" rx="4" '
                        f'fill="{p["chip"]}" stroke="{p["border_light"]}" stroke-opacity="0.75"/>'
                    )
                    parts.append(
                        f'  <text x="{tx + tw / 2.0:.1f}" y="{y_cur + 23:.1f}" text-anchor="middle" fill="{acc}" '
                        f'font-family="{mono}" font-size="9.5" font-weight="600">{esc_fn(tag)}</text>'
                    )
                for di, dl in enumerate(d_lines):
                    parts.append(
                        f'  <text x="{cx + 28}" y="{y_cur + 46 + di * 18:.1f}" fill="{p["muted"]}" '
                        f'font-family="{sans}" font-size="12.5">{esc_fn(dl)}</text>'
                    )
            y_cur += row_h + 10.0
        total_h = int(round(max(y_cur - 6.0, 56.0)))
    else:  # ruled
        max_title_w = 0.0
        max_tag_w = 0
        for item in items:
            ititle = _flatten_single_line(item.get("title"))
            if ititle:
                max_title_w = max(max_title_w, measure_fn(ititle, 13.5, family="sans", bold=True))
            tag = _flatten_single_line(item.get("tag"))
            if tag:
                max_tag_w = max(max_tag_w, _tag_pill_width(tag, measure_fn))
        desc_x = 34.0 + min(220.0, max_title_w) + 18.0
        desc_right = LIST_WIDTH - (max_tag_w + 14 if max_tag_w else 0)
        desc_avail = desc_right - desc_x

        y_cur = y_top
        for idx, item in enumerate(items):
            acc_tok = item.get("accent") or default_acc or _ITEM_ACCENTS[idx % len(_ITEM_ACCENTS)]
            acc = color_fn(p, acc_tok, "cyan")
            num = _flatten_single_line(item.get("index")) or f"{idx + 1:02d}"
            ititle = _flatten_single_line(item.get("title"))
            tag = _flatten_single_line(item.get("tag"))
            raw_desc = item.get("text") if item.get("text") is not None else item.get("lines")
            d_lines = _wrap_text(raw_desc, desc_avail, 12.5, measure_fn)[:2] if raw_desc is not None else []
            row_h = 40.0 if len(d_lines) <= 1 else 54.0

            if idx > 0 or y_top > 0:
                parts.append(
                    f'  <line x1="0" y1="{y_cur + 0.5:.1f}" x2="{LIST_WIDTH}" y2="{y_cur + 0.5:.1f}" '
                    f'stroke="{p["border"]}" stroke-opacity="0.75"/>'
                )
            base_y = y_cur + 24.0
            parts.append(
                f'  <text x="0" y="{base_y:.1f}" fill="{acc}" font-family="{mono}" font-size="11" '
                f'font-weight="700">{esc_fn(num)}</text>'
            )
            parts.append(
                f'  <text x="34" y="{base_y:.1f}" fill="{p["fg"]}" font-family="{sans}" font-size="13.5" '
                f'font-weight="700">{esc_fn(ititle)}</text>'
            )
            for di, dl in enumerate(d_lines):
                parts.append(
                    f'  <text x="{desc_x:.1f}" y="{base_y + di * 17:.1f}" fill="{p["muted"]}" '
                    f'font-family="{sans}" font-size="12.5">{esc_fn(dl)}</text>'
                )
            if tag:
                tw = _tag_pill_width(tag, measure_fn)
                tx = LIST_WIDTH - tw
                ty = y_cur + (row_h - 20.0) / 2.0
                parts.append(
                    f'  <rect x="{tx + 0.5:.1f}" y="{ty + 0.5:.1f}" width="{tw - 1}" height="19" rx="4" '
                    f'fill="{p["chip"]}" stroke="{p["border_light"]}" stroke-opacity="0.75"/>'
                )
                parts.append(
                    f'  <text x="{tx + tw / 2.0:.1f}" y="{ty + 13:.1f}" text-anchor="middle" fill="{acc}" '
                    f'font-family="{mono}" font-size="9.5" font-weight="600">{esc_fn(tag)}</text>'
                )
            y_cur += row_h
        total_h = int(round(max(y_cur + 2.0, 52.0)))

    if caption:
        parts.append(
            f'  <text x="0" y="{total_h + 12}" fill="{p["dim"]}" font-family="{mono}" font-size="10" '
            f'letter-spacing="0.5">{esc_fn(caption.upper())}</text>'
        )
        total_h += 20

    inner = "\n".join(parts)
    return wrap_svg_surface(inner, LIST_WIDTH, total_h, p, surface=effective_surface, pad_y=16)
