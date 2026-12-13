"""Editorial prose component for markframe (Tufte marginalia, single-column editorial, native GFM).

Variants:
- marginalia : 820px-inner Tufte two-column spread (left margin rail + vertical rule + right prose/points).
- editorial  : 820px-inner single-column refined reading block (top rule, serif lead, crisp paragraphs/points).
- native     : Pure GitHub-Flavored Markdown heading, paragraphs, and bold-lead bullets (zero SVGs).
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from markframe.native import _escape_md_label, _escape_sub_text, _flatten_single_line, _safe_md_url
from markframe.registry import get_component, resolve_variant
from markframe.surface import resolve_surface, validate_surface, wrap_svg_surface

PROSE_WIDTH = 820
PROSE_VARIANTS = get_component("prose").variants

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
_POINT_ACCENTS = ("cyan", "teal", "blue", "violet", "amber")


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


def resolve_prose_anchor(prose: dict[str, Any], field: str = "prose.anchor") -> Optional[str]:
    raw = prose.get("anchor")
    if raw is None:
        return None
    if not isinstance(raw, str) or not _ANCHOR_RE.fullmatch(raw):
        raise ValueError(f"{field} must match ^[a-z0-9][a-z0-9_-]*$, got {raw!r}")
    return raw


def _wrap_text(
    raw: Any,
    max_px: float,
    font_size: float,
    *,
    family: str = "sans",
    bold: bool = False,
    measure_fn: MeasureFn,
) -> list[str]:
    """Normalize a string or list of strings into lines wrapped to max_px."""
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
        if not cur or measure_fn(cand, font_size, family=family, bold=bold) <= max_px:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _normalize_points(raw_points: Any) -> list[dict[str, Optional[str]]]:
    if not isinstance(raw_points, list):
        return []
    out: list[dict[str, Optional[str]]] = []
    for idx, item in enumerate(raw_points):
        if isinstance(item, str):
            txt = _flatten_single_line(item)
            if txt:
                out.append({"label": "", "text": txt, "accent": _POINT_ACCENTS[idx % len(_POINT_ACCENTS)]})
        elif isinstance(item, dict):
            lbl = _flatten_single_line(item.get("label"))
            txt = _flatten_single_line(item.get("text"))
            if lbl or txt:
                out.append(
                    {
                        "label": lbl,
                        "text": txt,
                        "accent": item.get("accent") if isinstance(item.get("accent"), str) else _POINT_ACCENTS[idx % len(_POINT_ACCENTS)],
                    }
                )
    return out


def _check_nested_prose_control_chars(prose: dict[str, Any]) -> None:
    for field in ("index", "eyebrow", "title", "caption", "url"):
        if _has_xml_illegal_char(prose.get(field)):
            raise ValueError(f"prose.{field} contains XML-illegal control characters")
    for wrappable in ("note", "lead", "body"):
        val = prose.get(wrappable)
        if isinstance(val, str) and _has_xml_illegal_char(val):
            raise ValueError(f"prose.{wrappable} contains XML-illegal control characters")
        if isinstance(val, list):
            for idx, item in enumerate(val):
                if _has_xml_illegal_char(item):
                    raise ValueError(f"prose.{wrappable}[{idx}] contains XML-illegal control characters")
    badge = prose.get("badge")
    if isinstance(badge, dict):
        for bfield in ("label", "value", "detail"):
            if _has_xml_illegal_char(badge.get(bfield)):
                raise ValueError(f"prose.badge.{bfield} contains XML-illegal control characters")
    pts = prose.get("points")
    if isinstance(pts, list):
        for pi, pt in enumerate(pts):
            if isinstance(pt, str) and _has_xml_illegal_char(pt):
                raise ValueError(f"prose.points[{pi}] contains XML-illegal control characters")
            if isinstance(pt, dict):
                for pfield in ("label", "text"):
                    if _has_xml_illegal_char(pt.get(pfield)):
                        raise ValueError(f"prose.points[{pi}].{pfield} contains XML-illegal control characters")


def derive_prose_alt(prose: dict[str, Any]) -> str:
    raw_alt = prose.get("alt")
    if isinstance(raw_alt, str):
        clean_alt = _flatten_single_line(raw_alt)
        if clean_alt:
            return clean_alt
    title = _flatten_single_line(prose.get("title"))
    lead_raw = prose.get("lead")
    lead = (
        _flatten_single_line(" ".join(_flatten_single_line(x) for x in lead_raw if _flatten_single_line(x)))
        if isinstance(lead_raw, list)
        else _flatten_single_line(lead_raw)
    )
    if title and lead:
        return f"{title} -- {lead}"
    return title or lead or "Editorial prose"


def collect_prose_urls(prose: dict[str, Any], prefix: str = "prose") -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if isinstance(prose, dict) and isinstance(prose.get("url"), str) and prose["url"].strip():
        urls.append((f"{prefix}.url", prose["url"].strip()))
    return urls


def validate_prose_layout(
    prose: Any,
    *,
    measure_fn: MeasureFn,
    safe_url_fn: SafeUrlFn,
    prefix: str = "prose",
) -> list[str]:
    errors: list[str] = []
    if not isinstance(prose, dict):
        return [f"{prefix} must be an object"]

    try:
        variant = resolve_variant("prose", prose)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("prose."):
            msg = msg[len("prose.") :]
        return [f"{prefix}.{msg}"]

    if "url" in prose and prose["url"] is not None:
        if not isinstance(prose["url"], str) or not safe_url_fn(prose["url"]):
            errors.append(f"{prefix}.url uses disallowed or invalid URL scheme: {prose['url']!r}")
    if "alt" in prose and prose["alt"] is not None and not isinstance(prose["alt"], str):
        errors.append(f"{prefix}.alt must be a string")
    if "copy_fallback" in prose and not isinstance(prose["copy_fallback"], bool):
        errors.append(f"{prefix}.copy_fallback must be a boolean")

    try:
        resolve_prose_anchor(prose, field=f"{prefix}.anchor")
    except ValueError as exc:
        errors.append(str(exc))
    try:
        validate_surface(prose.get("surface"), field=f"{prefix}.surface")
    except ValueError as exc:
        errors.append(str(exc))

    _check_optional_color(prose.get("accent"), f"{prefix}.accent", errors)
    for field in ("index", "eyebrow", "title", "caption", "alt", "url", "anchor"):
        _check_no_xml_illegal(prose.get(field), f"{prefix}.{field}", errors)

    for wrappable in ("note", "lead", "body"):
        raw_val = prose.get(wrappable)
        if raw_val is not None:
            if isinstance(raw_val, str):
                _check_no_xml_illegal(raw_val, f"{prefix}.{wrappable}", errors)
            elif isinstance(raw_val, list) and all(isinstance(x, str) for x in raw_val):
                for idx, x in enumerate(raw_val):
                    _check_no_xml_illegal(x, f"{prefix}.{wrappable}[{idx}]", errors)
            else:
                errors.append(f"{prefix}.{wrappable} must be a string or list of strings")

    badge = prose.get("badge")
    if badge is not None:
        if not isinstance(badge, dict):
            errors.append(f"{prefix}.badge must be an object")
        else:
            _check_optional_color(badge.get("accent"), f"{prefix}.badge.accent", errors)
            for bfield in ("label", "value", "detail"):
                if badge.get(bfield) is not None and not isinstance(badge.get(bfield), str):
                    errors.append(f"{prefix}.badge.{bfield} must be a string")
                _check_no_xml_illegal(badge.get(bfield), f"{prefix}.badge.{bfield}", errors)

    raw_points = prose.get("points")
    if raw_points is not None:
        if not isinstance(raw_points, list):
            errors.append(f"{prefix}.points must be a list")
        else:
            if len(raw_points) > 6:
                errors.append(f"{prefix}.points has {len(raw_points)} items (max 6)")
            for pi, pt in enumerate(raw_points[:6]):
                if isinstance(pt, str):
                    _check_no_xml_illegal(pt, f"{prefix}.points[{pi}]", errors)
                elif isinstance(pt, dict):
                    _check_optional_color(pt.get("accent"), f"{prefix}.points[{pi}].accent", errors)
                    for pfield in ("label", "text"):
                        if pt.get(pfield) is not None and not isinstance(pt.get(pfield), str):
                            errors.append(f"{prefix}.points[{pi}].{pfield} must be a string")
                        _check_no_xml_illegal(pt.get(pfield), f"{prefix}.points[{pi}].{pfield}", errors)
                    if not (_flatten_single_line(pt.get("label")) or _flatten_single_line(pt.get("text"))):
                        errors.append(f"{prefix}.points[{pi}] requires 'label' or 'text'")
                else:
                    errors.append(f"{prefix}.points[{pi}] must be a string or object")

    has_content = any(
        [
            _flatten_single_line(prose.get("title")),
            bool(_wrap_text(prose.get("lead"), PROSE_WIDTH, 16.0, family="serif", bold=True, measure_fn=measure_fn)),
            bool(_wrap_text(prose.get("body"), PROSE_WIDTH, 13.0, family="sans", measure_fn=measure_fn)),
            bool(_normalize_points(raw_points)),
        ]
    )
    if not has_content:
        errors.append(f"{prefix} requires at least one of 'title', 'lead', 'body', or 'points'")
    if variant == "native":
        return errors

    title = _flatten_single_line(prose.get("title"))
    index = _flatten_single_line(prose.get("index"))
    eyebrow = _flatten_single_line(prose.get("eyebrow"))
    caption = _flatten_single_line(prose.get("caption"))
    points = _normalize_points(raw_points)

    if caption:
        cw = measure_fn(caption.upper(), 10.0, family="mono", letter_spacing=0.5)
        if cw > PROSE_WIDTH:
            errors.append(f"{prefix}.caption overflows {PROSE_WIDTH}px ({cw:.0f}px > {PROSE_WIDTH}px)")

    if variant == "marginalia":
        rail_w = 184
        right_w = PROSE_WIDTH - 226  # 594px
        kicker = "  ".join(p for p in (index, eyebrow.upper() if eyebrow else "") if p)
        if kicker:
            kw = measure_fn(kicker, 10.5, family="mono", bold=True, letter_spacing=1.1)
            if kw > rail_w:
                errors.append(f"{prefix} kicker overflows left margin rail ({kw:.0f}px > {rail_w}px): {kicker!r}")
        if title:
            t_lines = _wrap_text(title, rail_w, 21.0, family="serif", bold=True, measure_fn=measure_fn)
            if len(t_lines) > 2:
                errors.append(f"{prefix}.title wraps to {len(t_lines)} lines in margin rail (max 2)")
            for ti, tl in enumerate(t_lines[:2]):
                tw = measure_fn(tl, 21.0, family="serif", bold=True)
                if tw > rail_w:
                    errors.append(f"{prefix}.title[{ti}] overflows margin rail ({tw:.0f}px > {rail_w}px): {tl!r}")
        if prose.get("note") is not None and isinstance(prose.get("note"), (str, list)):
            n_lines = _wrap_text(prose["note"], rail_w, 11.5, family="sans", measure_fn=measure_fn)
            if len(n_lines) > 4:
                errors.append(f"{prefix}.note wraps to {len(n_lines)} lines (max 4)")
            for ni, nl in enumerate(n_lines[:4]):
                nw = measure_fn(nl, 11.5, family="sans")
                if nw > rail_w:
                    errors.append(f"{prefix}.note[{ni}] overflows margin rail ({nw:.0f}px > {rail_w}px): {nl!r}")
        if isinstance(badge, dict):
            b_inner = 152
            for bfield, bsz, bbold in (("label", 9.5, True), ("value", 10.5, False), ("detail", 9.5, False)):
                bval = _flatten_single_line(badge.get(bfield))
                if bval:
                    bw = measure_fn(
                        bval.upper() if bfield == "label" else bval,
                        bsz,
                        family="mono",
                        bold=bbold,
                        letter_spacing=0.8 if bfield == "label" else 0.0,
                    )
                    if bw > b_inner:
                        errors.append(f"{prefix}.badge.{bfield} overflows rail badge ({bw:.0f}px > {b_inner}px): {bval!r}")
        if prose.get("lead") is not None and isinstance(prose.get("lead"), (str, list)):
            l_lines = _wrap_text(prose["lead"], right_w, 16.0, family="serif", bold=True, measure_fn=measure_fn)
            if len(l_lines) > 2:
                errors.append(f"{prefix}.lead wraps to {len(l_lines)} lines (max 2)")
            for li, ll in enumerate(l_lines[:2]):
                lw = measure_fn(ll, 16.0, family="serif", bold=True)
                if lw > right_w:
                    errors.append(f"{prefix}.lead[{li}] overflows column ({lw:.0f}px > {right_w}px): {ll!r}")
        if prose.get("body") is not None and isinstance(prose.get("body"), (str, list)):
            b_lines = _wrap_text(prose["body"], right_w, 13.0, family="sans", measure_fn=measure_fn)
            if len(b_lines) > 5:
                errors.append(f"{prefix}.body wraps to {len(b_lines)} lines (max 5)")
            for bi, bl in enumerate(b_lines[:5]):
                bw = measure_fn(bl, 13.0, family="sans")
                if bw > right_w:
                    errors.append(f"{prefix}.body[{bi}] overflows column ({bw:.0f}px > {right_w}px): {bl!r}")
        _validate_points_bounds(points, right_w, prefix, measure_fn, errors)
        return errors

    # variant == "editorial"
    kicker = "  ·  ".join(p for p in (index, eyebrow.upper() if eyebrow else "") if p)
    if kicker:
        kw = measure_fn(kicker, 10.5, family="mono", bold=True, letter_spacing=1.1)
        if kw > PROSE_WIDTH:
            errors.append(f"{prefix} kicker overflows {PROSE_WIDTH}px ({kw:.0f}px > {PROSE_WIDTH}px)")
    if title:
        tw = measure_fn(title, 22.0, family="serif", bold=True)
        if tw > PROSE_WIDTH:
            errors.append(f"{prefix}.title overflows {PROSE_WIDTH}px ({tw:.0f}px > {PROSE_WIDTH}px): {title!r}")
    if prose.get("lead") is not None and isinstance(prose.get("lead"), (str, list)):
        l_lines = _wrap_text(prose["lead"], PROSE_WIDTH, 15.5, family="serif", bold=False, measure_fn=measure_fn)
        if len(l_lines) > 2:
            errors.append(f"{prefix}.lead wraps to {len(l_lines)} lines (max 2)")
        for li, ll in enumerate(l_lines[:2]):
            lw = measure_fn(ll, 15.5, family="serif")
            if lw > PROSE_WIDTH:
                errors.append(f"{prefix}.lead[{li}] overflows {PROSE_WIDTH}px ({lw:.0f}px > {PROSE_WIDTH}px): {ll!r}")
    if prose.get("body") is not None and isinstance(prose.get("body"), (str, list)):
        b_lines = _wrap_text(prose["body"], PROSE_WIDTH, 13.0, family="sans", measure_fn=measure_fn)
        if len(b_lines) > 6:
            errors.append(f"{prefix}.body wraps to {len(b_lines)} lines (max 6)")
        for bi, bl in enumerate(b_lines[:6]):
            bw = measure_fn(bl, 13.0, family="sans")
            if bw > PROSE_WIDTH:
                errors.append(f"{prefix}.body[{bi}] overflows {PROSE_WIDTH}px ({bw:.0f}px > {PROSE_WIDTH}px): {bl!r}")
    _validate_points_bounds(points, PROSE_WIDTH, prefix, measure_fn, errors)
    return errors


def _validate_points_bounds(
    points: list[dict[str, Optional[str]]],
    col_w: float,
    prefix: str,
    measure_fn: MeasureFn,
    errors: list[str],
) -> None:
    if not points:
        return
    max_lbl_w = 0.0
    for pi, pt in enumerate(points):
        lbl = pt["label"] or ""
        if lbl:
            lw = measure_fn(lbl, 13.0, family="sans", bold=True)
            if lw > 180:
                errors.append(f"{prefix}.points[{pi}].label overflows 180px ({lw:.0f}px > 180px): {lbl!r}")
            max_lbl_w = max(max_lbl_w, lw)
    text_offset = (18 + min(180.0, max_lbl_w) + 12.0) if max_lbl_w > 0 else 18.0
    text_avail = col_w - text_offset
    for pi, pt in enumerate(points):
        txt = pt["text"] or ""
        if not txt:
            continue
        lbl = pt["label"] or ""
        prefixed = f"— {txt}" if (lbl and not txt.startswith(("—", "-"))) else txt
        wrapped = _wrap_text(prefixed, text_avail, 12.5, family="sans", measure_fn=measure_fn)
        if len(wrapped) > 2:
            errors.append(f"{prefix}.points[{pi}].text wraps to {len(wrapped)} lines (max 2)")
        for wi, wl in enumerate(wrapped[:2]):
            ww = measure_fn(wl, 12.5, family="sans")
            if ww > text_avail:
                errors.append(f"{prefix}.points[{pi}].text[{wi}] overflows ({ww:.0f}px > {text_avail:.0f}px): {wl!r}")


def render_prose_native(prose: dict[str, Any], *, include_anchor: bool = True) -> str:
    """Render any prose block as clean selectable GitHub-Flavored Markdown (zero SVGs)."""
    if not isinstance(prose, dict):
        raise ValueError("prose must be an object")
    anchor = resolve_prose_anchor(prose) if include_anchor else None
    _check_nested_prose_control_chars(prose)
    raw_url = prose.get("url")
    safe_url = ""
    if raw_url is not None:
        if not isinstance(raw_url, str):
            raise ValueError(f"prose.url uses disallowed or invalid URL scheme: {raw_url!r}")
        if raw_url.strip():
            safe_url = _safe_md_url(raw_url)
            if not safe_url:
                raise ValueError(f"prose.url uses disallowed or invalid URL scheme: {raw_url!r}")

    out: list[str] = []
    if anchor:
        out.append(f'<a id="{anchor}"></a>')
    idx = _escape_sub_text(prose.get("index"))
    eb = _escape_sub_text(_flatten_single_line(prose.get("eyebrow")).upper())
    title = _escape_sub_text(prose.get("title"))
    if title:
        heading_txt = f"{idx} · {title}" if idx else title
        heading_md = f"[{_escape_md_label(heading_txt)}]({safe_url})" if safe_url else heading_txt
        out.append(f"### {heading_md}")
    if eb:
        out.append(f"<sub>**{eb}**</sub>")

    for field, bold_wrap in (("lead", True), ("body", False), ("note", False)):
        raw = prose.get(field)
        if isinstance(raw, str) and raw.strip():
            txt = _escape_sub_text(raw)
            out.append(f"**{txt}**" if bold_wrap else txt)
        elif isinstance(raw, list):
            joined = " ".join(_escape_sub_text(x) for x in raw if _escape_sub_text(x))
            if joined:
                out.append(f"**{joined}**" if bold_wrap else joined)

    points = _normalize_points(prose.get("points"))
    if points:
        bullet_lines: list[str] = []
        for pt in points:
            lbl = _escape_sub_text(pt["label"])
            txt = _escape_sub_text(pt["text"])
            if lbl and txt:
                bullet_lines.append(f"- **{lbl}** — {txt}")
            elif lbl:
                bullet_lines.append(f"- **{lbl}**")
            elif txt:
                bullet_lines.append(f"- {txt}")
        if bullet_lines:
            out.append("\n".join(bullet_lines))

    caption = _escape_sub_text(prose.get("caption"))
    if caption:
        out.append(f"<sub>{caption}</sub>")
    return "\n\n".join(out)


def _render_points_svg(
    points: list[dict[str, Optional[str]]],
    start_x: float,
    start_y: float,
    col_w: float,
    p: dict[str, str],
    *,
    sans: str,
    measure_fn: MeasureFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
) -> tuple[list[str], float]:
    parts: list[str] = []
    if not points:
        return parts, start_y
    max_lbl_w = 0.0
    for pt in points:
        if pt["label"]:
            max_lbl_w = max(max_lbl_w, measure_fn(pt["label"], 13.0, family="sans", bold=True))
    text_offset = (18.0 + min(180.0, max_lbl_w) + 12.0) if max_lbl_w > 0 else 18.0
    text_avail = col_w - text_offset

    y = start_y
    for pt in points:
        dot_color = color_fn(p, pt["accent"], "cyan")
        lbl = pt["label"] or ""
        txt = pt["text"] or ""
        parts.append(f'  <circle cx="{start_x + 5:.1f}" cy="{y - 4:.1f}" r="3" fill="{dot_color}"/>')
        if lbl:
            parts.append(
                f'  <text x="{start_x + 18:.1f}" y="{y:.1f}" fill="{p["fg"]}" font-family="{sans}" '
                f'font-size="13" font-weight="600">{esc_fn(lbl)}</text>'
            )
        prefixed = f"— {txt}" if (txt and lbl and not txt.startswith(("—", "-"))) else txt
        wrapped = _wrap_text(prefixed, text_avail, 12.5, family="sans", measure_fn=measure_fn)[:2] if prefixed else []
        for wi, line in enumerate(wrapped):
            parts.append(
                f'  <text x="{start_x + text_offset:.1f}" y="{y + wi * 17:.1f}" fill="{p["muted"]}" '
                f'font-family="{sans}" font-size="12.5">{esc_fn(line)}</text>'
            )
        rows = max(1, len(wrapped))
        y += 28.0 if rows == 1 else (rows * 17.0 + 13.0)
    return parts, y


def render_prose_svg(
    prose: dict[str, Any],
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
    """Render an 820px/860px editorial prose SVG (marginalia or editorial)."""
    if not isinstance(prose, dict):
        raise ValueError("prose must be an object")
    variant = resolve_variant("prose", prose)
    if variant not in ("marginalia", "editorial"):
        raise ValueError(f"render_prose_svg supports marginalia or editorial, got {variant!r}")
    effective_surface = resolve_surface(prose, default_surface=surface, field="prose.surface")
    _check_nested_prose_control_chars(prose)

    accent = color_fn(p, prose.get("accent"), "cyan")
    index = _flatten_single_line(prose.get("index"))
    eyebrow = _flatten_single_line(prose.get("eyebrow"))
    title = _flatten_single_line(prose.get("title"))
    caption = _flatten_single_line(prose.get("caption"))
    badge = prose.get("badge") if isinstance(prose.get("badge"), dict) else None
    points = _normalize_points(prose.get("points"))

    parts: list[str] = []
    if variant == "marginalia":
        rail_w = 184
        right_x = 226
        right_w = PROSE_WIDTH - right_x  # 594
        parts.append(
            f'  <line x1="0" y1="0.75" x2="{PROSE_WIDTH}" y2="0.75" stroke="{p["fg"]}" '
            f'stroke-opacity="0.55" stroke-width="1.25"/>'
        )
        parts.append(f'  <rect x="0" y="0" width="{rail_w}" height="2.5" fill="{accent}"/>')

        # Left margin rail
        ly = 24.0
        kicker = "  ".join(part for part in (index, eyebrow.upper() if eyebrow else "") if part)
        if kicker:
            parts.append(
                f'  <text x="0" y="{ly:.1f}" fill="{accent}" font-family="{mono}" font-size="10.5" '
                f'font-weight="700" letter-spacing="1.1">{esc_fn(kicker)}</text>'
            )
            ly += 26.0
        if title:
            t_lines = _wrap_text(title, rail_w, 21.0, family="serif", bold=True, measure_fn=measure_fn)[:2]
            for tl in t_lines:
                parts.append(
                    f'  <text x="0" y="{ly:.1f}" fill="{p["fg"]}" font-family="{serif}" font-size="21" '
                    f'font-weight="700">{esc_fn(tl)}</text>'
                )
                ly += 25.0
        n_lines = _wrap_text(prose.get("note"), rail_w, 11.5, family="sans", measure_fn=measure_fn)[:4]
        if n_lines:
            ly += 2.0
            for nl in n_lines:
                parts.append(
                    f'  <text x="0" y="{ly:.1f}" fill="{p["dim"]}" font-family="{sans}" '
                    f'font-size="11.5">{esc_fn(nl)}</text>'
                )
                ly += 16.5
        if badge:
            b_lbl = _flatten_single_line(badge.get("label"))
            b_val = _flatten_single_line(badge.get("value"))
            b_det = _flatten_single_line(badge.get("detail"))
            b_acc = color_fn(p, badge.get("accent"), "teal")
            rows_n = sum(1 for v in (b_lbl, b_val, b_det) if v)
            if rows_n > 0:
                by = ly + 8.0
                bh = 18 + rows_n * 15
                parts.append(
                    f'  <rect x="0.5" y="{by + 0.5:.1f}" width="175" height="{bh - 1}" rx="7" '
                    f'fill="{p["subcard"]}" stroke="{p["border"]}"/>'
                )
                ty = by + 18.0
                if b_lbl:
                    parts.append(
                        f'  <text x="12" y="{ty:.1f}" fill="{b_acc}" font-family="{mono}" font-size="9.5" '
                        f'font-weight="700" letter-spacing="0.8">{esc_fn(b_lbl.upper())}</text>'
                    )
                    ty += 16.0
                if b_val:
                    parts.append(
                        f'  <text x="12" y="{ty:.1f}" fill="{p["muted"]}" font-family="{mono}" '
                        f'font-size="10.5">{esc_fn(b_val)}</text>'
                    )
                    ty += 14.0
                if b_det:
                    parts.append(
                        f'  <text x="12" y="{ty:.1f}" fill="{p["dim"]}" font-family="{mono}" '
                        f'font-size="9.5">{esc_fn(b_det)}</text>'
                    )
                ly = by + bh + 6.0

        # Right editorial column
        ry = 26.0
        l_lines = _wrap_text(prose.get("lead"), right_w, 16.0, family="serif", bold=True, measure_fn=measure_fn)[:2]
        if l_lines:
            for ll in l_lines:
                parts.append(
                    f'  <text x="{right_x}" y="{ry:.1f}" fill="{p["fg"]}" font-family="{serif}" '
                    f'font-size="16" font-weight="700">{esc_fn(ll)}</text>'
                )
                ry += 22.0
            ry += 4.0
        b_lines = _wrap_text(prose.get("body"), right_w, 13.0, family="sans", measure_fn=measure_fn)[:5]
        if b_lines:
            for bl in b_lines:
                parts.append(
                    f'  <text x="{right_x}" y="{ry:.1f}" fill="{p["muted"]}" font-family="{sans}" '
                    f'font-size="13">{esc_fn(bl)}</text>'
                )
                ry += 19.0
        if points:
            if l_lines or b_lines:
                ry += 4.0
                parts.append(
                    f'  <line x1="{right_x}" y1="{ry:.1f}" x2="{PROSE_WIDTH}" y2="{ry:.1f}" '
                    f'stroke="{p["border"]}" stroke-opacity="0.7"/>'
                )
                ry += 24.0
            pt_svg, ry = _render_points_svg(
                points, float(right_x), ry, float(right_w), p,
                sans=sans, measure_fn=measure_fn, color_fn=color_fn, esc_fn=esc_fn,
            )
            parts.extend(pt_svg)

        body_h = max(ly, ry, 96.0)
        parts.insert(
            2,
            f'  <line x1="202" y1="16" x2="202" y2="{body_h - 6:.1f}" stroke="{p["border"]}" stroke-width="1"/>',
        )
        total_h = int(round(body_h))
    else:  # editorial
        parts.append(
            f'  <line x1="0" y1="0.75" x2="{PROSE_WIDTH}" y2="0.75" stroke="{p["fg"]}" '
            f'stroke-opacity="0.55" stroke-width="1.25"/>'
        )
        parts.append(f'  <rect x="0" y="0" width="44" height="2.5" fill="{accent}"/>')
        y = 24.0
        kicker = "  ·  ".join(part for part in (index, eyebrow.upper() if eyebrow else "") if part)
        if kicker:
            parts.append(
                f'  <text x="0" y="{y:.1f}" fill="{accent}" font-family="{mono}" font-size="10.5" '
                f'font-weight="700" letter-spacing="1.1">{esc_fn(kicker)}</text>'
            )
            y += 26.0
        if title:
            parts.append(
                f'  <text x="0" y="{y:.1f}" fill="{p["fg"]}" font-family="{serif}" font-size="22" '
                f'font-weight="700">{esc_fn(title)}</text>'
            )
            y += 24.0
        l_lines = _wrap_text(prose.get("lead"), PROSE_WIDTH, 15.5, family="serif", measure_fn=measure_fn)[:2]
        if l_lines:
            for ll in l_lines:
                parts.append(
                    f'  <text x="0" y="{y:.1f}" fill="{p["fg"]}" font-family="{serif}" '
                    f'font-size="15.5">{esc_fn(ll)}</text>'
                )
                y += 21.0
            y += 4.0
        b_lines = _wrap_text(prose.get("body"), PROSE_WIDTH, 13.0, family="sans", measure_fn=measure_fn)[:6]
        if b_lines:
            for bl in b_lines:
                parts.append(
                    f'  <text x="0" y="{y:.1f}" fill="{p["muted"]}" font-family="{sans}" '
                    f'font-size="13">{esc_fn(bl)}</text>'
                )
                y += 19.0
        if points:
            if title or l_lines or b_lines:
                y += 4.0
                parts.append(
                    f'  <line x1="0" y1="{y:.1f}" x2="{PROSE_WIDTH}" y2="{y:.1f}" '
                    f'stroke="{p["border"]}" stroke-opacity="0.7"/>'
                )
                y += 24.0
            pt_svg, y = _render_points_svg(
                points, 0.0, y, float(PROSE_WIDTH), p,
                sans=sans, measure_fn=measure_fn, color_fn=color_fn, esc_fn=esc_fn,
            )
            parts.extend(pt_svg)
        total_h = int(round(max(y, 72.0)))

    if caption:
        parts.append(
            f'  <text x="0" y="{total_h + 10}" fill="{p["dim"]}" font-family="{mono}" font-size="10" '
            f'letter-spacing="0.5">{esc_fn(caption.upper())}</text>'
        )
        total_h += 18

    inner = "\n".join(parts)
    return wrap_svg_surface(inner, PROSE_WIDTH, total_h, p, surface=effective_surface, pad_y=16)
