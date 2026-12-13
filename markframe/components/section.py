"""Markdown-outwards section divider component for markframe.

Variants:
- monograph : Booktabs 820px-inner top chapter rule + accent tick + mono kicker/meta + serif heading (+ optional lead deck).
- ledger    : Compact 820px-inner inline rule (index + sans title ---- hairline ---- meta).
- strip     : Recessed 820px-inner calm 44-52px band + inset accent bar + hairline meta pill (spec/terminal/layers sibling).
- split     : Two-column 820px-inner chapter opener (index/eyebrow + serif title left; vertical rule; editorial lead copy right).
- kicker    : Pill-badge kicker above Georgia serif heading + optional right meta/CTA pill (+ optional lead deck).
- inline    : Real selectable GitHub Markdown heading prefixed by a tiny dark/light SVG accent badge (preserves native TOC/Cmd+F).
- boxed     : Existing 860x62 framed section ribbon (preserved as default for backwards compatibility).
- native    : Pure GitHub-Flavored Markdown ## heading with optional <sub> kicker/meta and lead (zero SVGs emitted).
"""

from __future__ import annotations

import html
import re
from typing import Any, Callable, Optional

from markframe.native import _escape_md_label, _escape_sub_text, _flatten_single_line, _safe_md_url
from markframe.registry import get_component, resolve_variant
from markframe.surface import resolve_surface, validate_surface, wrap_svg_surface

SECTION_WIDTH = 820
SECTION_VARIANTS = get_component("section").variants
SECTION_LEVELS = (1, 2, 3)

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

_MONOGRAPH_SCALE: dict[int, dict[str, Any]] = {
    1: {
        "title_size": 26.0, "title_size_str": "26",
        "index_size": 11.0, "index_size_str": "11",
        "kicker_size": 10.5, "kicker_size_str": "10.5",
        "total_h_kicker": 74, "total_h_plain": 54,
        "rule_y": "1", "rule_w": "2", "rule_op": "0.82", "rule_token": "fg",
        "tick_w": 48, "tick_h": 3,
        "kicker_y": 25, "title_y_kicker": 61, "title_y_plain": 41,
    },
    2: {
        "title_size": 21.0, "title_size_str": "21",
        "index_size": 10.5, "index_size_str": "10.5",
        "kicker_size": 10.0, "kicker_size_str": "10",
        "total_h_kicker": 62, "total_h_plain": 44,
        "rule_y": "0.75", "rule_w": "1.5", "rule_op": "0.72", "rule_token": "fg",
        "tick_w": 36, "tick_h": 2,
        "kicker_y": 23, "title_y_kicker": 51, "title_y_plain": 34,
    },
    3: {
        "title_size": 16.5, "title_size_str": "16.5",
        "index_size": 9.5, "index_size_str": "9.5",
        "kicker_size": 9.0, "kicker_size_str": "9",
        "total_h_kicker": 50, "total_h_plain": 36,
        "rule_y": "0.5", "rule_w": "1", "rule_op": "1", "rule_token": "border",
        "tick_w": 24, "tick_h": 2,
        "kicker_y": 19, "title_y_kicker": 41, "title_y_plain": 27,
    },
}

_LEDGER_SCALE: dict[int, dict[str, Any]] = {
    1: {
        "title_size": 21.0, "title_size_str": "21",
        "index_size": 15.0, "index_size_str": "15",
        "eyebrow_size": 10.0, "eyebrow_size_str": "10",
        "meta_size": 10.5, "meta_size_str": "10.5",
        "total_h_eyebrow": 48, "total_h_plain": 42,
        "y_main_eyebrow": 35, "y_main_plain": 29,
        "eyebrow_y": 11, "rule_offset": 6, "rule_w": "1.5",
    },
    2: {
        "title_size": 17.0, "title_size_str": "17",
        "index_size": 13.0, "index_size_str": "13",
        "eyebrow_size": 9.5, "eyebrow_size_str": "9.5",
        "meta_size": 10.0, "meta_size_str": "10",
        "total_h_eyebrow": 40, "total_h_plain": 34,
        "y_main_eyebrow": 28, "y_main_plain": 23,
        "eyebrow_y": 10, "rule_offset": 5, "rule_w": "1",
    },
    3: {
        "title_size": 14.0, "title_size_str": "14",
        "index_size": 11.5, "index_size_str": "11.5",
        "eyebrow_size": 9.0, "eyebrow_size_str": "9",
        "meta_size": 9.5, "meta_size_str": "9.5",
        "total_h_eyebrow": 34, "total_h_plain": 28,
        "y_main_eyebrow": 25, "y_main_plain": 19,
        "eyebrow_y": 9, "rule_offset": 4.5, "rule_w": "1",
    },
}

_STRIP_SCALE: dict[int, dict[str, Any]] = {
    1: {
        "title_size": 19.0, "title_size_str": "19",
        "index_size": 13.0, "index_size_str": "13",
        "eyebrow_size": 10.0, "eyebrow_size_str": "10",
        "total_h_eyebrow": 60, "total_h_plain": 52,
        "bar_w": "3.5", "bar_inset": 9,
        "eyebrow_y": 21, "title_y_eyebrow": 45, "title_y_plain": "32.5",
    },
    2: {
        "title_size": 15.5, "title_size_str": "15.5",
        "index_size": 11.5, "index_size_str": "11.5",
        "eyebrow_size": 9.5, "eyebrow_size_str": "9.5",
        "total_h_eyebrow": 52, "total_h_plain": 44,
        "bar_w": "2.5", "bar_inset": 9,
        "eyebrow_y": 19, "title_y_eyebrow": 39, "title_y_plain": "27.5",
    },
    3: {
        "title_size": 13.5, "title_size_str": "13.5",
        "index_size": 10.5, "index_size_str": "10.5",
        "eyebrow_size": 9.0, "eyebrow_size_str": "9",
        "total_h_eyebrow": 44, "total_h_plain": 36,
        "bar_w": "2", "bar_inset": 7,
        "eyebrow_y": 16, "title_y_eyebrow": 33, "title_y_plain": "23",
    },
}

_SPLIT_SCALE: dict[int, dict[str, Any]] = {
    1: {"title_size": 25.0, "title_size_str": "25", "kicker_size": 10.5, "kicker_size_str": "10.5", "left_w": 276},
    2: {"title_size": 22.0, "title_size_str": "22", "kicker_size": 10.0, "kicker_size_str": "10", "left_w": 268},
    3: {"title_size": 17.5, "title_size_str": "17.5", "kicker_size": 9.5, "kicker_size_str": "9.5", "left_w": 256},
}

_KICKER_SCALE: dict[int, dict[str, Any]] = {
    1: {"title_size": 26.0, "title_size_str": "26", "pill_font": 10.0, "pill_font_str": "10", "pill_h": 22},
    2: {"title_size": 22.0, "title_size_str": "22", "pill_font": 9.5, "pill_font_str": "9.5", "pill_h": 20},
    3: {"title_size": 17.5, "title_size_str": "17.5", "pill_font": 9.0, "pill_font_str": "9", "pill_h": 18},
}


def _resolve_lead_lines(
    raw: Any,
    max_px: float,
    font_size: float,
    measure_fn: MeasureFn,
) -> list[str]:
    """Normalize optional section.lead (string or list of strings) into wrapped lines."""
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


def _check_lead_control_chars(raw_lead: Any) -> None:
    if isinstance(raw_lead, str):
        if _has_xml_illegal_char(raw_lead):
            raise ValueError("section.lead contains XML-illegal control characters")
    elif isinstance(raw_lead, list):
        for idx, item in enumerate(raw_lead):
            if _has_xml_illegal_char(item):
                raise ValueError(f"section.lead[{idx}] contains XML-illegal control characters")


def _inline_badge_width(index: str, measure_fn: MeasureFn) -> int:
    if not index:
        return 10
    return max(26, min(64, round(measure_fn(index, 11.0, family="mono", bold=True, letter_spacing=0.6) + 14)))


def _kicker_pill_width(text: str, font_size: float, measure_fn: MeasureFn) -> int:
    return max(56, round(measure_fn(text.upper(), font_size, family="mono", bold=True, letter_spacing=0.9) + 32))


def _kicker_cta_width(meta: str, measure_fn: MeasureFn) -> int:
    return max(74, round(measure_fn(meta, 11.0, family="mono", bold=True) + 26))


def resolve_section_level(section: dict[str, Any], field: str = "section.level") -> int:
    raw = section.get("level")
    if raw is None:
        return 2
    if isinstance(raw, bool) or not isinstance(raw, int) or raw not in SECTION_LEVELS:
        raise ValueError(f"{field} must be 1, 2, or 3, got {raw!r}")
    return raw


def resolve_section_anchor(section: dict[str, Any], field: str = "section.anchor") -> Optional[str]:
    raw = section.get("anchor")
    if raw is None:
        return None
    if not isinstance(raw, str) or not _ANCHOR_RE.fullmatch(raw):
        raise ValueError(f"{field} must match ^[a-z0-9][a-z0-9_-]*$, got {raw!r}")
    return raw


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
    level = 2
    try:
        level = resolve_section_level(sec, field=f"{prefix}.level")
    except ValueError as exc:
        errors.append(str(exc))
    try:
        resolve_section_anchor(sec, field=f"{prefix}.anchor")
    except ValueError as exc:
        errors.append(str(exc))
    try:
        validate_surface(sec.get("surface"), field=f"{prefix}.surface")
    except ValueError as exc:
        errors.append(str(exc))

    _check_optional_color(sec.get("accent"), f"{prefix}.accent", errors)
    for field in ("title", "index", "eyebrow", "meta", "alt", "slug", "url", "anchor"):
        _check_no_xml_illegal(sec.get(field), f"{prefix}.{field}", errors)

    raw_lead = sec.get("lead")
    if raw_lead is not None:
        if isinstance(raw_lead, str):
            _check_no_xml_illegal(raw_lead, f"{prefix}.lead", errors)
        elif isinstance(raw_lead, list) and all(isinstance(x, str) for x in raw_lead):
            for li, x in enumerate(raw_lead):
                _check_no_xml_illegal(x, f"{prefix}.lead[{li}]", errors)
        else:
            errors.append(f"{prefix}.lead must be a string or list of strings")

    title = _flatten_single_line(sec.get("title"))
    if not title:
        errors.append(f"{prefix}.title is required")
    if variant == "native":
        return errors

    if variant == "inline":
        idx_str = _flatten_single_line(sec.get("index"))
        if idx_str:
            iw = measure_fn(idx_str, 11.0, family="mono", bold=True, letter_spacing=0.6)
            if iw > 50:
                errors.append(f"{prefix}.index overflows inline badge (50px max): {idx_str!r}")
        return errors

    if variant == "boxed":
        boxed_validate_fn(sec, prefix, errors)
        return errors

    index = _flatten_single_line(sec.get("index"))
    eyebrow = _flatten_single_line(sec.get("eyebrow"))
    meta = _flatten_single_line(sec.get("meta"))

    if variant == "monograph":
        sc = _MONOGRAPH_SCALE[level]
        left_w = 0.0
        if index:
            left_w = measure_fn(index, sc["index_size"], family="mono", bold=True, letter_spacing=0.8)
            if left_w > 80:
                errors.append(f"{prefix}.index overflows 80px ({left_w:.0f}px > 80px): {index!r}")
        if eyebrow:
            if index:
                left_w += 24.0
            ew = measure_fn(eyebrow.upper(), sc["kicker_size"], family="mono", bold=True, letter_spacing=1.2)
            left_w += ew
        meta_w = measure_fn(meta.upper(), sc["kicker_size"], family="mono", bold=True, letter_spacing=0.8) if meta else 0.0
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
            tw = measure_fn(title, sc["title_size"], family="serif", bold=True)
            if tw > SECTION_WIDTH:
                errors.append(f"{prefix}.title overflows {SECTION_WIDTH}px ({tw:.0f}px > {SECTION_WIDTH}px): {title!r}")
        if raw_lead is not None and isinstance(raw_lead, (str, list)):
            lead_lines = _resolve_lead_lines(raw_lead, SECTION_WIDTH, 13.5, measure_fn)
            if len(lead_lines) > 2:
                errors.append(f"{prefix}.lead wraps to {len(lead_lines)} lines (max 2)")
            for li, line in enumerate(lead_lines[:2]):
                lw = measure_fn(line, 13.5, family="sans")
                if lw > SECTION_WIDTH:
                    errors.append(f"{prefix}.lead[{li}] overflows {SECTION_WIDTH}px ({lw:.0f}px > {SECTION_WIDTH}px): {line!r}")
        return errors

    if variant == "split":
        sc = _SPLIT_SCALE[level]
        left_w = sc["left_w"]
        right_w = SECTION_WIDTH - (left_w + 36)
        kicker_txt = "  ·  ".join(p for p in (index, eyebrow.upper() if eyebrow else "") if p)
        if kicker_txt:
            kw = measure_fn(kicker_txt, sc["kicker_size"], family="mono", bold=True, letter_spacing=1.1)
            if kw > left_w:
                errors.append(f"{prefix} kicker overflows split left column ({kw:.0f}px > {left_w}px): {kicker_txt!r}")
        if title:
            tw = measure_fn(title, sc["title_size"], family="serif", bold=True)
            if tw > left_w:
                errors.append(f"{prefix}.title overflows split left column ({tw:.0f}px > {left_w}px): {title!r}")
        lead_lines = (
            _resolve_lead_lines(raw_lead, right_w, 13.0, measure_fn)
            if isinstance(raw_lead, (str, list))
            else []
        )
        if lead_lines:
            if len(lead_lines) > 3:
                errors.append(f"{prefix}.lead wraps to {len(lead_lines)} lines (max 3)")
            for li, line in enumerate(lead_lines[:3]):
                lw = measure_fn(line, 13.0, family="sans")
                if lw > right_w:
                    errors.append(f"{prefix}.lead[{li}] overflows split right column ({lw:.0f}px > {right_w}px): {line!r}")
        elif meta:
            mw = measure_fn(meta, 13.0, family="sans")
            if mw > right_w:
                errors.append(f"{prefix}.meta overflows split right column ({mw:.0f}px > {right_w}px): {meta!r}")
        return errors

    if variant == "kicker":
        sc = _KICKER_SCALE[level]
        pill_text = " · ".join(p for p in (index, eyebrow) if p)
        if pill_text:
            pw = _kicker_pill_width(pill_text, sc["pill_font"], measure_fn)
            if pw > 380:
                errors.append(f"{prefix} kicker pill overflows 380px ({pw}px > 380px): {pill_text!r}")
        title_avail = SECTION_WIDTH
        if meta:
            cw = _kicker_cta_width(meta, measure_fn)
            if cw > 240:
                errors.append(f"{prefix}.meta pill overflows 240px ({cw}px > 240px): {meta!r}")
            title_avail = SECTION_WIDTH - cw - 18
        if title:
            tw = measure_fn(title, sc["title_size"], family="serif", bold=True)
            if tw > title_avail:
                errors.append(f"{prefix}.title overflows ({tw:.0f}px > {title_avail}px): {title!r}")
        if raw_lead is not None and isinstance(raw_lead, (str, list)):
            lead_lines = _resolve_lead_lines(raw_lead, SECTION_WIDTH, 13.0, measure_fn)
            if len(lead_lines) > 2:
                errors.append(f"{prefix}.lead wraps to {len(lead_lines)} lines (max 2)")
            for li, line in enumerate(lead_lines[:2]):
                lw = measure_fn(line, 13.0, family="sans")
                if lw > SECTION_WIDTH:
                    errors.append(f"{prefix}.lead[{li}] overflows {SECTION_WIDTH}px ({lw:.0f}px > {SECTION_WIDTH}px): {line!r}")
        return errors

    if variant == "ledger":
        sc = _LEDGER_SCALE[level]
        if eyebrow:
            ew = measure_fn(eyebrow.upper(), sc["eyebrow_size"], family="mono", bold=True, letter_spacing=1.1)
            if ew > SECTION_WIDTH:
                errors.append(f"{prefix}.eyebrow overflows {SECTION_WIDTH}px ({ew:.0f}px > {SECTION_WIDTH}px): {eyebrow!r}")
        x_cur = 0.0
        if index:
            iw = measure_fn(index, sc["index_size"], family="mono", bold=True)
            if iw > 80:
                errors.append(f"{prefix}.index overflows 80px ({iw:.0f}px > 80px): {index!r}")
            x_cur = iw + 12.0
        tw = measure_fn(title, sc["title_size"], family="sans", bold=True) if title else 0.0
        if meta:
            mw = measure_fn(meta.upper(), sc["meta_size"], family="mono", bold=True, letter_spacing=0.8)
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
    sc = _STRIP_SCALE[level]
    x_text = 18
    if index:
        iw = measure_fn(index, sc["index_size"], family="mono", bold=True)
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
        ew = measure_fn(eyebrow.upper(), sc["eyebrow_size"], family="mono", bold=True, letter_spacing=1.1)
        if ew > avail_w:
            errors.append(f"{prefix}.eyebrow overflows ({ew:.0f}px > {avail_w}px): {eyebrow!r}")
    if title:
        tw = measure_fn(title, sc["title_size"], family="sans", bold=True)
        if tw > avail_w:
            errors.append(f"{prefix}.title overflows ({tw:.0f}px > {avail_w}px): {title!r}")
    return errors


def render_section_native(section: dict[str, Any]) -> str:
    """Render any section spec as a pure GitHub-Flavored Markdown heading + optional sub line."""
    if not isinstance(section, dict):
        raise ValueError("section must be an object")
    level = resolve_section_level(section)
    anchor = resolve_section_anchor(section)
    for field in ("title", "index", "eyebrow", "meta", "url"):
        if _has_xml_illegal_char(section.get(field)):
            raise ValueError(f"section.{field} contains XML-illegal control characters")
    _check_lead_control_chars(section.get("lead"))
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
    hashes = "#" * level
    out: list[str] = []
    if anchor:
        out.append(f'<a id="{anchor}"></a>')
    out.append(f"{hashes} {heading_md}")
    sub_parts = [p for p in (eyebrow, meta) if p]
    if sub_parts:
        out.append(f"<sub>{' · '.join(sub_parts)}</sub>")
    raw_lead = section.get("lead")
    if isinstance(raw_lead, str) and raw_lead.strip():
        out.append(_escape_sub_text(raw_lead))
    elif isinstance(raw_lead, list):
        lead_joined = " ".join(_escape_sub_text(x) for x in raw_lead if _escape_sub_text(x))
        if lead_joined:
            out.append(lead_joined)
    return "\n\n".join(out)


def render_section_inline_badge_svg(
    section: dict[str, Any],
    p: dict[str, str],
    *,
    mono: str,
    measure_fn: MeasureFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
) -> str:
    """Render a compact dark/light SVG accent badge for an inline real Markdown heading."""
    if _has_xml_illegal_char(section.get("index")):
        raise ValueError("section.index contains XML-illegal control characters")
    index = _flatten_single_line(section.get("index"))
    accent = color_fn(p, section.get("accent"), "cyan")
    w = _inline_badge_width(index, measure_fn)
    h = 20
    if index:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">\n'
            f'  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="5" fill="{p["chip"]}" stroke="{accent}" stroke-opacity="0.65"/>\n'
            f'  <text x="{w / 2.0:.1f}" y="13.8" text-anchor="middle" fill="{accent}" font-family="{mono}" '
            f'font-size="11" font-weight="700" letter-spacing="0.6">{esc_fn(index)}</text>\n'
            f"</svg>\n"
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">\n'
        f'  <rect x="3" y="2" width="4" height="16" rx="2" fill="{accent}"/>\n'
        f"</svg>\n"
    )


def render_section_inline_md(section: dict[str, Any], badge_html: str) -> str:
    """Render a real selectable Markdown heading prefixed by a dark/light inline SVG badge."""
    if not isinstance(section, dict):
        raise ValueError("section must be an object")
    level = resolve_section_level(section)
    anchor = resolve_section_anchor(section)
    for field in ("title", "index", "eyebrow", "meta", "url"):
        if _has_xml_illegal_char(section.get(field)):
            raise ValueError(f"section.{field} contains XML-illegal control characters")
    _check_lead_control_chars(section.get("lead"))
    raw_url = section.get("url")
    safe_url = ""
    if raw_url is not None:
        if not isinstance(raw_url, str):
            raise ValueError(f"section.url uses disallowed or invalid URL scheme: {raw_url!r}")
        if raw_url.strip():
            safe_url = _safe_md_url(raw_url)
            if not safe_url:
                raise ValueError(f"section.url uses disallowed or invalid URL scheme: {raw_url!r}")
    title = _escape_sub_text(section.get("title"))
    if not title:
        raise ValueError("section module requires a non-empty 'title'")
    eyebrow = html.escape(_flatten_single_line(section.get("eyebrow")).upper(), quote=False)
    meta = html.escape(_flatten_single_line(section.get("meta")), quote=False)
    heading_md = f"[{_escape_md_label(title)}]({safe_url})" if safe_url else title
    hashes = "#" * level
    out: list[str] = []
    if anchor:
        out.append(f'<a id="{anchor}"></a>')
    kicker_parts = [f"<strong>{eyebrow}</strong>" if eyebrow else "", meta]
    kicker_line = " &nbsp;·&nbsp; ".join(part for part in kicker_parts if part)
    if kicker_line:
        out.append(f"<sub>{kicker_line}</sub>")
    out.append(f"{hashes} {badge_html} {heading_md}")
    raw_lead = section.get("lead")
    if isinstance(raw_lead, str) and raw_lead.strip():
        out.append(_escape_sub_text(raw_lead))
    elif isinstance(raw_lead, list):
        lead_joined = " ".join(_escape_sub_text(x) for x in raw_lead if _escape_sub_text(x))
        if lead_joined:
            out.append(lead_joined)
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
    """Render an 820px/860px section divider (monograph, ledger, strip, split, kicker, or inline badge)."""
    if not isinstance(section, dict):
        raise ValueError("section must be an object")
    variant = resolve_variant("section", section)
    if variant == "inline":
        return render_section_inline_badge_svg(
            section, p, mono=mono, measure_fn=measure_fn, color_fn=color_fn, esc_fn=esc_fn
        )
    if variant not in ("monograph", "ledger", "strip", "split", "kicker"):
        raise ValueError(
            f"render_section_svg supports monograph, ledger, strip, split, kicker, or inline, got {variant!r}"
        )
    level = resolve_section_level(section)
    effective_surface = resolve_surface(section, default_surface=surface, field="section.surface")
    for field in ("title", "index", "eyebrow", "meta"):
        if _has_xml_illegal_char(section.get(field)):
            raise ValueError(f"section.{field} contains XML-illegal control characters")
    _check_lead_control_chars(section.get("lead"))

    title = _flatten_single_line(section.get("title"))
    if not title:
        raise ValueError("section module requires a non-empty 'title'")
    accent = color_fn(p, section.get("accent"), "cyan")
    index = _flatten_single_line(section.get("index"))
    eyebrow = _flatten_single_line(section.get("eyebrow"))
    meta = _flatten_single_line(section.get("meta"))
    raw_lead = section.get("lead")

    if variant == "monograph":
        sc = _MONOGRAPH_SCALE[level]
        has_kicker = bool(index or eyebrow or meta)
        lead_lines = _resolve_lead_lines(raw_lead, SECTION_WIDTH, 13.5, measure_fn) if raw_lead is not None else []
        total_h = sc["total_h_kicker"] if has_kicker else sc["total_h_plain"]
        rule_op_attr = f' stroke-opacity="{sc["rule_op"]}"' if sc["rule_op"] != "1" else ""
        parts: list[str] = [
            f'  <line x1="0" y1="{sc["rule_y"]}" x2="{SECTION_WIDTH}" y2="{sc["rule_y"]}" '
            f'stroke="{p[sc["rule_token"]]}"{rule_op_attr} stroke-width="{sc["rule_w"]}"/>',
            f'  <rect x="0" y="0" width="{sc["tick_w"]}" height="{sc["tick_h"]}" fill="{accent}"/>',
        ]
        if has_kicker:
            x_cur = 0.0
            ky = sc["kicker_y"]
            if index:
                parts.append(
                    f'  <text x="0" y="{ky}" fill="{accent}" font-family="{mono}" font-size="{sc["index_size_str"]}" '
                    f'font-weight="700" letter-spacing="0.8">{esc_fn(index)}</text>'
                )
                x_cur = measure_fn(index, sc["index_size"], family="mono", bold=True, letter_spacing=0.8) + 10.0
            if eyebrow:
                if index:
                    parts.append(
                        f'  <text x="{x_cur:.1f}" y="{ky}" fill="{p["dim"]}" font-family="{mono}" font-size="{sc["index_size_str"]}">/</text>'
                    )
                    x_cur += 14.0
                parts.append(
                    f'  <text x="{x_cur:.1f}" y="{ky}" fill="{p["dim"]}" font-family="{mono}" font-size="{sc["kicker_size_str"]}" '
                    f'font-weight="600" letter-spacing="1.2">{esc_fn(eyebrow.upper())}</text>'
                )
            if meta:
                parts.append(
                    f'  <text x="{SECTION_WIDTH}" y="{ky}" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
                    f'font-size="{sc["kicker_size_str"]}" font-weight="600" letter-spacing="0.8">{esc_fn(meta.upper())}</text>'
                )
            title_y = sc["title_y_kicker"]
            parts.append(
                f'  <text x="0" y="{title_y}" fill="{p["fg"]}" font-family="{serif}" font-size="{sc["title_size_str"]}" '
                f'font-weight="700">{esc_fn(title)}</text>'
            )
        else:
            title_y = sc["title_y_plain"]
            parts.append(
                f'  <text x="0" y="{title_y}" fill="{p["fg"]}" font-family="{serif}" font-size="{sc["title_size_str"]}" '
                f'font-weight="700">{esc_fn(title)}</text>'
            )
        if lead_lines:
            lead_y0 = title_y + 22
            for li, line in enumerate(lead_lines[:2]):
                parts.append(
                    f'  <text x="0" y="{lead_y0 + li * 18}" fill="{p["muted"]}" font-family="{sans}" '
                    f'font-size="13.5">{esc_fn(line)}</text>'
                )
            total_h = lead_y0 + (len(lead_lines[:2]) - 1) * 18 + 10
    elif variant == "split":
        sc = _SPLIT_SCALE[level]
        left_w = sc["left_w"]
        div_x = left_w + 16
        right_x = div_x + 20
        right_w = SECTION_WIDTH - right_x
        kicker_txt = "  ·  ".join(part for part in (index, eyebrow.upper() if eyebrow else "") if part)
        lead_lines = _resolve_lead_lines(raw_lead, right_w, 13.0, measure_fn) if raw_lead is not None else []
        if not lead_lines and meta:
            lead_lines = [meta]
        title_y = 50 if kicker_txt else 36
        left_h = title_y + 12
        right_h = (22 + len(lead_lines[:3]) * 19 + 8) if lead_lines else left_h
        total_h = max(left_h, right_h, 62)
        parts = [
            f'  <line x1="0" y1="0.75" x2="{SECTION_WIDTH}" y2="0.75" stroke="{p["border_light"]}" stroke-width="1"/>',
            f'  <rect x="0" y="0" width="32" height="2.5" fill="{accent}"/>',
        ]
        if kicker_txt:
            parts.append(
                f'  <text x="0" y="21" fill="{accent}" font-family="{mono}" font-size="{sc["kicker_size_str"]}" '
                f'font-weight="700" letter-spacing="1.1">{esc_fn(kicker_txt)}</text>'
            )
        parts.append(
            f'  <text x="0" y="{title_y}" fill="{p["fg"]}" font-family="{serif}" font-size="{sc["title_size_str"]}" '
            f'font-weight="700">{esc_fn(title)}</text>'
        )
        parts.append(
            f'  <line x1="{div_x}" y1="12" x2="{div_x}" y2="{total_h - 6}" stroke="{p["border"]}" stroke-width="1"/>'
        )
        if lead_lines:
            block_h = (len(lead_lines[:3]) - 1) * 19
            start_y = max(24, round((total_h - block_h) / 2.0 + 4))
            for li, line in enumerate(lead_lines[:3]):
                parts.append(
                    f'  <text x="{right_x}" y="{start_y + li * 19}" fill="{p["muted"]}" font-family="{sans}" '
                    f'font-size="13">{esc_fn(line)}</text>'
                )
    elif variant == "kicker":
        sc = _KICKER_SCALE[level]
        pill_text = " · ".join(part for part in (index, eyebrow) if part)
        lead_lines = _resolve_lead_lines(raw_lead, SECTION_WIDTH, 13.0, measure_fn) if raw_lead is not None else []
        parts = []
        if pill_text:
            pw = _kicker_pill_width(pill_text, sc["pill_font"], measure_fn)
            ph = sc["pill_h"]
            parts.append(
                f'  <rect x="0.5" y="0.5" width="{pw - 1}" height="{ph - 1}" rx="{ph / 2.0:.1f}" '
                f'fill="{p["chip"]}" stroke="{accent}" stroke-opacity="0.55"/>'
            )
            parts.append(f'  <circle cx="12" cy="{ph / 2.0:.1f}" r="3" fill="{accent}"/>')
            parts.append(
                f'  <text x="21" y="{ph / 2.0 + 3.5:.1f}" fill="{accent}" font-family="{mono}" '
                f'font-size="{sc["pill_font_str"]}" font-weight="700" letter-spacing="0.9">{esc_fn(pill_text.upper())}</text>'
            )
            title_y = ph + 28
        else:
            parts.append(f'  <rect x="0" y="0" width="36" height="3" rx="1.5" fill="{accent}"/>')
            title_y = 30
        parts.append(
            f'  <text x="0" y="{title_y}" fill="{p["fg"]}" font-family="{serif}" font-size="{sc["title_size_str"]}" '
            f'font-weight="700">{esc_fn(title)}</text>'
        )
        if meta:
            cw = _kicker_cta_width(meta, measure_fn)
            cx = SECTION_WIDTH - cw
            cy = max(4, title_y - 24)
            parts.append(
                f'  <rect x="{cx + 0.5}" y="{cy + 0.5}" width="{cw - 1}" height="27" rx="7" '
                f'fill="{p["subcard"]}" stroke="{p["border_light"]}"/>'
            )
            parts.append(
                f'  <text x="{cx + cw / 2.0:.1f}" y="{cy + 18}" text-anchor="middle" fill="{accent}" '
                f'font-family="{mono}" font-size="11" font-weight="600">{esc_fn(meta)}</text>'
            )
        total_h = title_y + 12
        if lead_lines:
            lead_y0 = title_y + 22
            for li, line in enumerate(lead_lines[:2]):
                parts.append(
                    f'  <text x="0" y="{lead_y0 + li * 18}" fill="{p["muted"]}" font-family="{sans}" '
                    f'font-size="13">{esc_fn(line)}</text>'
                )
            total_h = lead_y0 + (len(lead_lines[:2]) - 1) * 18 + 8
    elif variant == "ledger":
        sc = _LEDGER_SCALE[level]
        total_h = sc["total_h_eyebrow"] if eyebrow else sc["total_h_plain"]
        y_main = sc["y_main_eyebrow"] if eyebrow else sc["y_main_plain"]
        parts = []
        if eyebrow:
            parts.append(
                f'  <text x="0" y="{sc["eyebrow_y"]}" fill="{p["dim"]}" font-family="{mono}" font-size="{sc["eyebrow_size_str"]}" '
                f'font-weight="600" letter-spacing="1.1">{esc_fn(eyebrow.upper())}</text>'
            )
        x_cur = 0.0
        if index:
            parts.append(
                f'  <text x="0" y="{y_main}" fill="{accent}" font-family="{mono}" font-size="{sc["index_size_str"]}" '
                f'font-weight="700">{esc_fn(index)}</text>'
            )
            x_cur = measure_fn(index, sc["index_size"], family="mono", bold=True) + 12.0
        parts.append(
            f'  <text x="{x_cur:.1f}" y="{y_main}" fill="{p["fg"]}" font-family="{sans}" '
            f'font-size="{sc["title_size_str"]}" font-weight="700">{esc_fn(title)}</text>'
        )
        tw = measure_fn(title, sc["title_size"], family="sans", bold=True)
        rule_x1 = x_cur + tw + 14.0
        if meta:
            mw = measure_fn(meta.upper(), sc["meta_size"], family="mono", bold=True, letter_spacing=0.8)
            rule_x2 = SECTION_WIDTH - mw - 14.0
            parts.append(
                f'  <text x="{SECTION_WIDTH}" y="{y_main - 1}" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="{sc["meta_size_str"]}" font-weight="600" letter-spacing="0.8">{esc_fn(meta.upper())}</text>'
            )
        else:
            rule_x2 = float(SECTION_WIDTH)
        if rule_x2 > rule_x1 + 12.0:
            rule_y = y_main - sc["rule_offset"]
            rule_y_str = f"{rule_y:g}"
            parts.append(
                f'  <line x1="{rule_x1:.1f}" y1="{rule_y_str}" x2="{rule_x2:.1f}" y2="{rule_y_str}" '
                f'stroke="{p["border"]}" stroke-width="{sc["rule_w"]}"/>'
            )
    else:  # variant == "strip"
        sc = _STRIP_SCALE[level]
        total_h = sc["total_h_eyebrow"] if eyebrow else sc["total_h_plain"]
        bar_inset = sc["bar_inset"]
        parts = [
            f'  <rect x="0.5" y="0.5" width="{SECTION_WIDTH - 1}" height="{total_h - 1}" rx="6" '
            f'fill="{p["subcard"]}" fill-opacity="0.55" stroke="{p["border"]}"/>',
            f'  <rect x="0.5" y="{bar_inset}" width="{sc["bar_w"]}" height="{total_h - 2 * bar_inset}" rx="1" fill="{accent}"/>',
        ]
        x_text = 18
        if index:
            parts.append(
                f'  <text x="18" y="{total_h / 2.0 + 4.0:.1f}" fill="{accent}" font-family="{mono}" '
                f'font-size="{sc["index_size_str"]}" font-weight="700">{esc_fn(index)}</text>'
            )
            iw = measure_fn(index, sc["index_size"], family="mono", bold=True)
            div_x = round(18 + iw + 12)
            div_inset = 11 if level != 3 else 9
            parts.append(
                f'  <line x1="{div_x}" y1="{div_inset}" x2="{div_x}" y2="{total_h - div_inset}" stroke="{p["border"]}" stroke-width="1"/>'
            )
            x_text = div_x + 14
        if eyebrow:
            parts.append(
                f'  <text x="{x_text}" y="{sc["eyebrow_y"]}" fill="{p["dim"]}" font-family="{mono}" font-size="{sc["eyebrow_size_str"]}" '
                f'font-weight="600" letter-spacing="1.1">{esc_fn(eyebrow.upper())}</text>'
            )
            parts.append(
                f'  <text x="{x_text}" y="{sc["title_y_eyebrow"]}" fill="{p["fg"]}" font-family="{sans}" font-size="{sc["title_size_str"]}" '
                f'font-weight="700">{esc_fn(title)}</text>'
            )
        else:
            parts.append(
                f'  <text x="{x_text}" y="{sc["title_y_plain"]}" fill="{p["fg"]}" font-family="{sans}" font-size="{sc["title_size_str"]}" '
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
