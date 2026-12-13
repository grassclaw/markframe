"""Layout bounds, Markdown link verification, SVG XML safety, and brand mark loading."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from markframe.components.callout import (
    CALLOUT_PRESETS,
    CALLOUT_VARIANTS,
    collect_callout_urls,
    validate_callout_layout,
)
from markframe.components.code import (
    CODE_VARIANTS,
    collect_code_urls,
    validate_code_layout,
)
from markframe.components.diagram import (
    DIAGRAM_VARIANTS,
    collect_diagram_urls,
    resolve_diagram_variant,
    validate_diagram_layout,
    validate_diagram_preference,
)
from markframe.components.elist import (
    LIST_VARIANTS,
    collect_list_urls,
    validate_list_layout,
)
from markframe.components.prose import (
    PROSE_VARIANTS,
    collect_prose_urls,
    validate_prose_layout,
)
from markframe.components.section import (
    SECTION_LEVELS,
    SECTION_VARIANTS,
    collect_section_urls,
    resolve_section_anchor,
    resolve_section_level,
    validate_section_layout,
)
from markframe.components.stats import (
    STATS_VARIANTS,
    collect_stats_urls,
    validate_stats_layout,
)
from markframe.components.table import (
    TABLE_VARIANTS,
    collect_table_urls,
    validate_table_layout,
)
from markframe.metrics import (
    BLOCK_ID_RE,
    BLOCK_TYPES,
    _has_control_char,
    _opt_str,
    _single_line_opt,
    chip_width,
    diagram_arrow_gap,
    esc,
    extract_markdown_anchors,
    feature_cta_width,
    is_safe_url,
    measure_text_px,
    nav_pill_width,
    resolve_lines,
    section_meta_width,
    slugify,
)
from markframe.registry import get_component, resolve_variant
from markframe.surface import validate_surface

SAFE_VIEWBOX_RE = re.compile(r"^\s*-?\d+(?:\.\d+)?(?:\s+-?\d+(?:\.\d+)?){3}\s*$")
SAFE_PATH_D_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9.,+\-\sEe]+$")
SAFE_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]*$")
URL_REF_RE = re.compile(r"^url\(#([A-Za-z_][A-Za-z0-9_.:-]*)\)$")

SKIP_GEOMETRY_CONTAINERS = frozenset({"defs", "clipPath", "mask", "pattern", "symbol", "metadata", "title", "desc"})
SAFE_ARTWORK_TAGS = frozenset(
    {
        "defs",
        "style",
        "linearGradient",
        "radialGradient",
        "stop",
        "clipPath",
        "mask",
        "filter",
        "feGaussianBlur",
        "g",
        "path",
        "circle",
        "ellipse",
        "rect",
        "polygon",
        "polyline",
        "line",
        "animate",
        "animateTransform",
    }
)
SAFE_ARTWORK_ATTRS = frozenset(
    {
        "id",
        "class",
        "d",
        "fill",
        "fill-rule",
        "fill-opacity",
        "stroke",
        "stroke-width",
        "stroke-linecap",
        "stroke-linejoin",
        "stroke-opacity",
        "opacity",
        "clip-path",
        "mask",
        "filter",
        "transform",
        "cx",
        "cy",
        "r",
        "rx",
        "ry",
        "x",
        "y",
        "x1",
        "y1",
        "x2",
        "y2",
        "width",
        "height",
        "points",
        "offset",
        "stop-color",
        "stop-opacity",
        "gradientUnits",
        "gradientTransform",
        "spreadMethod",
        "fx",
        "fy",
        "stdDeviation",
        "attributeName",
        "values",
        "keyTimes",
        "keySplines",
        "calcMode",
        "dur",
        "repeatCount",
        "begin",
        "type",
        "from",
        "to",
    }
)
SAFE_ANIMATE_ATTRS = frozenset(
    {"d", "opacity", "transform", "cx", "cy", "r", "rx", "ry", "x", "y", "stroke-dashoffset"}
)
FORBIDDEN_STYLE_PATTERNS = (
    re.compile(r"@import\b", re.IGNORECASE),
    re.compile(r"javascript\s*:", re.IGNORECASE),
    re.compile(r"expression\s*\(", re.IGNORECASE),
    re.compile(r"behavior\s*:", re.IGNORECASE),
    re.compile(r"url\s*\(\s*['\"]?\s*(?:https?:|//|data:)", re.IGNORECASE),
)
SAFE_CLASS_RE = re.compile(r"^[A-Za-z0-9_\-\s]+$")
SAFE_TRANSFORM_RE = re.compile(
    r"^(?:\s*(?:translate|scale|rotate|skewX|skewY|matrix)\(\s*[-+0-9.,\sEe]+\)\s*)+$"
)
SAFE_ATTR_VAL_RE = re.compile(r"^[A-Za-z0-9#.,+\-%\s()_:;]+$")


FORBIDDEN_SVG_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("script element", re.compile(r"<\s*script\b", re.IGNORECASE)),
    ("foreignObject element", re.compile(r"<\s*foreignObject\b", re.IGNORECASE)),
    ("javascript: URI", re.compile(r"javascript\s*:", re.IGNORECASE)),
    ("external @import", re.compile(r"@import\b", re.IGNORECASE)),
]



def _check_variant(
    component_name: str,
    data: dict[str, Any] | None,
    prefix: str,
    errors: list[str],
    explicit: str | None = None,
) -> str | None:
    try:
        return resolve_variant(component_name, data, explicit=explicit)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith(f"{component_name}.variant "):
            rest = msg[len(f"{component_name}.variant ") :]
            msg = f"{prefix} {rest}" if prefix.endswith("_variant") else f"{prefix}.variant {rest}"
        elif msg.startswith(f"{component_name}."):
            msg = f"{prefix}.{msg[len(component_name) + 1:]}"
        else:
            msg = f"{prefix}: {msg}"
        errors.append(msg)
        return None


def _validate_feature_layout(
    feat: Any,
    prefix: str,
    auto_wrap: bool,
    errors: list[str],
) -> None:
    if not isinstance(feat, dict):
        errors.append(f"{prefix} must be an object")
        return
    variant = _check_variant("feature", feat, prefix, errors)
    if feat.get("url") and not is_safe_url(str(feat["url"])):
        errors.append(f"{prefix}.url uses disallowed URL scheme: {feat['url']!r}")

    pillars = feat.get("pillars", [])
    if not isinstance(pillars, list) or not pillars or len(pillars) > 4:
        count = len(pillars) if isinstance(pillars, list) else type(pillars).__name__
        errors.append(f"{prefix}.pillars must have 1 to 4 items, got {count}")
        return
    if variant == "native":
        for pi, pillar in enumerate(pillars):
            if not isinstance(pillar, dict):
                errors.append(f"{prefix}.pillars[{pi}] must be an object")
                continue
            raw_pl = pillar.get("lines", [])
            if raw_pl is not None and not isinstance(raw_pl, (str, list)):
                errors.append(f"{prefix}.pillars[{pi}].lines must be a string or list of strings")
        return

    feat_wrap = bool(feat.get("auto_wrap", auto_wrap))
    cta_raw = str(feat.get("cta", "OPEN ↗"))
    cta_x = 832 - feature_cta_width(cta_raw)
    eb = str(feat.get("eyebrow", ""))
    eb_w = measure_text_px(eb, 10.5, family="mono", bold=True, letter_spacing=1.4)
    if 28 + eb_w > cta_x - 12:
        errors.append(f"{prefix}.eyebrow collides with CTA pill ({28 + eb_w:.0f}px > {cta_x - 12}px)")

    for field, size, fam, bold in (
        ("title", 20.5, "serif", True),
        ("lead", 13.0, "sans", False),
        ("lead_emphasis", 13.0, "sans", False),
    ):
        val = str(feat.get(field, ""))
        w = measure_text_px(val, size, family=fam, bold=bold)
        if w > 804:
            errors.append(f"{prefix}.{field} overflows 804px ({w:.0f}px > 804px)")

    n = len(pillars)
    card_w = (804 - 12 * (n - 1)) // n
    inner_w = card_w - 28
    for pi, pillar in enumerate(pillars):
        if not isinstance(pillar, dict):
            errors.append(f"{prefix}.pillars[{pi}] must be an object")
            continue
        p_label = str(pillar.get("label", f"0{pi + 1}"))
        lw = measure_text_px(p_label, 10, family="mono", bold=True)
        if lw > inner_w:
            errors.append(f"{prefix}.pillars[{pi}].label overflows ({lw:.0f}px > {inner_w}px)")
        raw_pl = pillar.get("lines", [])
        if raw_pl is not None and not isinstance(raw_pl, (str, list)):
            errors.append(f"{prefix}.pillars[{pi}].lines must be a string or list of strings")
            continue
        if isinstance(raw_pl, list) and not feat_wrap and len(raw_pl) > 3:
            errors.append(f"{prefix}.pillars[{pi}].lines has {len(raw_pl)} lines (max 3)")
        p_lines = resolve_lines(raw_pl, inner_w, 3, 12.0, family="sans", auto_wrap=feat_wrap)
        for li, line in enumerate(p_lines):
            w = measure_text_px(line, 12.0, family="sans")
            if w > inner_w:
                errors.append(
                    f"{prefix}.pillars[{pi}].lines[{li}] overflows ({w:.0f}px > {inner_w}px): {line!r}"
                )


def _validate_cards_layout(
    cards: Any,
    prefix: str,
    auto_wrap: bool,
    errors: list[str],
    variant: str = "boxed",
) -> None:
    if not isinstance(cards, list):
        errors.append(f"{prefix} must be a list of cards")
        return
    for ci, card in enumerate(cards):
        if not isinstance(card, dict):
            errors.append(f"{prefix}[{ci}] must be an object")
            continue
        if card.get("url") and not is_safe_url(str(card["url"])):
            errors.append(f"{prefix}[{ci}].url uses disallowed URL scheme: {card['url']!r}")
        title = str(card.get("title", "")).strip()
        if not title:
            errors.append(f"{prefix}[{ci}].title is required")
        raw_cl = card.get("lines", [])
        if raw_cl is not None and not isinstance(raw_cl, (str, list)):
            errors.append(f"{prefix}[{ci}].lines must be a string or list of strings")
            continue
        if variant == "native":
            continue
        card_wrap = bool(card.get("auto_wrap", auto_wrap))
        eb = str(card.get("eyebrow", ""))
        eb_w = measure_text_px(eb, 10, family="mono", bold=True, letter_spacing=1.2)
        if eb_w > 342:
            errors.append(f"{prefix}[{ci}].eyebrow overflows ({eb_w:.0f}px > 342px)")
        if title:
            tw = measure_text_px(title, 19, family="serif", bold=True)
            if tw > 378:
                errors.append(f"{prefix}[{ci}].title overflows ({tw:.0f}px > 378px): {title!r}")
        if isinstance(raw_cl, list) and not card_wrap and len(raw_cl) > 2:
            errors.append(f"{prefix}[{ci}].lines has {len(raw_cl)} lines (max 2)")
        c_lines = resolve_lines(raw_cl, 378, 2, 12.5, family="sans", auto_wrap=card_wrap)
        for li, line in enumerate(c_lines):
            w = measure_text_px(line, 12.5, family="sans")
            if w > 378:
                errors.append(f"{prefix}[{ci}].lines[{li}] overflows ({w:.0f}px > 378px): {line!r}")
        footer = str(card.get("footer", ""))
        fw = measure_text_px(footer, 10.5, family="mono")
        if fw > 378:
            errors.append(f"{prefix}[{ci}].footer overflows ({fw:.0f}px > 378px): {footer!r}")


def _validate_stats_boxed_layout(stats: dict[str, Any], prefix: str, errors: list[str]) -> None:
    items = stats.get("items", [])
    eb = _opt_str(stats.get("eyebrow"))
    if eb:
        eb_w = measure_text_px(eb, 10.0, family="mono", bold=True, letter_spacing=1.4)
        if eb_w > 804:
            errors.append(f"{prefix}.eyebrow overflows 804px ({eb_w:.0f}px > 804px)")
    n = len(items)
    card_w = (804 - 12 * (n - 1)) // n
    inner_w = card_w - 28
    for idx, item in enumerate(items):
        label = _opt_str(item.get("label"))
        value = _opt_str(item.get("value"))
        detail = _opt_str(item.get("detail"))
        if label:
            lw = measure_text_px(label, 10.0, family="mono", bold=True, letter_spacing=0.9)
            if lw > inner_w:
                errors.append(f"{prefix}.items[{idx}].label overflows ({lw:.0f}px > {inner_w}px): {label!r}")
        if value:
            val_size = 22.0 if detail else 24.0
            vw = measure_text_px(value, val_size, family="serif", bold=True)
            if vw > inner_w:
                errors.append(f"{prefix}.items[{idx}].value overflows ({vw:.0f}px > {inner_w}px): {value!r}")
        if detail:
            dw = measure_text_px(detail, 11.0, family="sans")
            if dw > inner_w:
                errors.append(f"{prefix}.items[{idx}].detail overflows ({dw:.0f}px > {inner_w}px): {detail!r}")


def _validate_stats_layout(stats: Any, prefix: str, errors: list[str]) -> None:
    errors.extend(
        validate_stats_layout(
            stats,
            measure_fn=measure_text_px,
            safe_url_fn=is_safe_url,
            boxed_validate_fn=_validate_stats_boxed_layout,
            prefix=prefix,
        )
    )


def _validate_section_boxed_layout(sec: dict[str, Any], prefix: str, errors: list[str]) -> None:
    try:
        level = resolve_section_level(sec, field=f"{prefix}.level")
    except ValueError:
        level = 2
    title = _opt_str(sec.get("title"))
    index = _opt_str(sec.get("index"))
    eyebrow = _opt_str(sec.get("eyebrow"))
    meta = _opt_str(sec.get("meta"))
    if index:
        iw = measure_text_px(index, 11.0, family="mono", bold=True)
        if iw > 28:
            errors.append(f"{prefix}.index overflows 28px badge ({iw:.0f}px > 28px): {index!r}")
    meta_w = 0
    if meta:
        meta_w = section_meta_width(meta)
        if meta_w > 300:
            errors.append(f"{prefix}.meta pill overflows 300px ({meta_w}px > 300px): {meta!r}")
    title_x = 68 if index else 24
    right_bound = (836 - meta_w - 16) if meta else 836
    avail_w = right_bound - title_x
    if avail_w <= 0:
        errors.append(f"{prefix} leaves no horizontal space for title")
        return
    if eyebrow:
        ew = measure_text_px(eyebrow, 10.0, family="mono", bold=True, letter_spacing=1.3)
        if ew > avail_w:
            errors.append(f"{prefix}.eyebrow overflows ({ew:.0f}px > {avail_w}px): {eyebrow!r}")
    if title:
        if level == 1:
            t_size = 21.0 if eyebrow else 24.0
        elif level == 3:
            t_size = 15.0 if eyebrow else 16.5
        else:
            t_size = 18.0 if eyebrow else 20.0
        tw = measure_text_px(title, t_size, family="serif", bold=True)
        if tw > avail_w:
            errors.append(f"{prefix}.title overflows ({tw:.0f}px > {avail_w}px): {title!r}")


def _validate_section_layout(sec: Any, prefix: str, errors: list[str]) -> None:
    errors.extend(
        validate_section_layout(
            sec,
            measure_fn=measure_text_px,
            safe_url_fn=is_safe_url,
            boxed_validate_fn=_validate_section_boxed_layout,
            prefix=prefix,
        )
    )


def _validate_diagram_boxed_layout(diag: dict[str, Any], prefix: str, errors: list[str]) -> None:
    nodes = diag.get("nodes", [])
    if not isinstance(nodes, list) or len(nodes) < 2 or len(nodes) > 5:
        count = len(nodes) if isinstance(nodes, list) else type(nodes).__name__
        errors.append(f"{prefix}.nodes must have 2 to 5 items, got {count}")
        return
    title_val = diag.get("title")
    title = "ARCHITECTURE" if title_val is None else str(title_val).strip()
    caption = _opt_str(diag.get("caption"))
    title_w = measure_text_px(title, 10.5, family="mono", bold=True, letter_spacing=1.4) if title else 0.0
    caption_w = measure_text_px(caption, 10.5, family="mono") if caption else 0.0
    if title_w > 804:
        errors.append(f"{prefix}.title overflows 804px ({title_w:.0f}px > 804px)")
    if caption_w > 804:
        errors.append(f"{prefix}.caption overflows 804px ({caption_w:.0f}px > 804px)")
    if title and caption and 28 + title_w + 16 > 832 - caption_w:
        errors.append(
            f"{prefix}.title collides with caption ({28 + title_w + 16:.0f}px > {832 - caption_w:.0f}px)"
        )

    n = len(nodes)
    arrow_gap = diagram_arrow_gap(nodes)
    node_w = (804 - arrow_gap * (n - 1)) // n
    inner_w = node_w - 20
    for idx, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(f"{prefix}.nodes[{idx}] must be an object")
            continue
        ntitle = _opt_str(node.get("title"))
        if not ntitle:
            errors.append(f"{prefix}.nodes[{idx}].title is required")
        else:
            tw = measure_text_px(ntitle, 11.5, family="mono", bold=True)
            if tw > inner_w:
                errors.append(f"{prefix}.nodes[{idx}].title overflows ({tw:.0f}px > {inner_w}px): {ntitle!r}")
        sub1_raw = _opt_str(node.get("sub1"))
        sub2_raw = _opt_str(node.get("sub2"))
        sub_raw = _opt_str(node.get("sub"))
        sub_fields = (("sub1", sub1_raw), ("sub2", sub2_raw)) if (sub1_raw or sub2_raw) else (("sub", sub_raw),)
        for field, val in sub_fields:
            if val:
                sw = measure_text_px(val, 11.0, family="sans")
                if sw > inner_w:
                    errors.append(f"{prefix}.nodes[{idx}].{field} overflows ({sw:.0f}px > {inner_w}px): {val!r}")
        edge = _opt_str(node.get("arrow_label"))
        if edge and idx < n - 1:
            ew = measure_text_px(edge, 9.0, family="mono")
            if ew > arrow_gap - 4:
                errors.append(
                    f"{prefix}.nodes[{idx}].arrow_label overflows gap ({ew:.0f}px > {arrow_gap - 4}px): {edge!r}"
                )

    status = _opt_str(diag.get("status"))
    if status:
        sw = measure_text_px(status, 10.5, family="mono")
        if sw > 764:
            errors.append(f"{prefix}.status overflows status bar ({sw:.0f}px > 764px): {status!r}")


def _validate_diagram_layout(
    diag: Any,
    prefix: str,
    errors: list[str],
    *,
    preference: str | None = None,
) -> None:
    errors.extend(
        validate_diagram_layout(
            diag,
            measure_fn=measure_text_px,
            safe_url_fn=is_safe_url,
            boxed_validate_fn=_validate_diagram_boxed_layout,
            prefix=prefix,
            preference=preference,
        )
    )


def _validate_callout_boxed_layout(
    callout: dict[str, Any],
    prefix: str,
    callout_wrap: bool,
    errors: list[str],
) -> None:
    raw_kind = callout.get("kind")
    kind = raw_kind.strip().lower() if isinstance(raw_kind, str) else "note"
    _, preset_badge = CALLOUT_PRESETS.get(kind, ("blue", "NOTE"))
    badge = _opt_str(callout.get("badge")) or preset_badge
    cta_raw = _opt_str(callout.get("cta"))
    badge_right = 41 + measure_text_px(badge, 10.0, family="mono", bold=True, letter_spacing=1.3)
    if cta_raw:
        cta_x = 832 - feature_cta_width(cta_raw)
        if badge_right > cta_x - 12:
            errors.append(f"{prefix}.badge collides with CTA pill ({badge_right:.0f}px > {cta_x - 12}px)")
    elif badge_right > 832:
        errors.append(f"{prefix}.badge overflows 832px ({badge_right:.0f}px > 832px)")

    title = _opt_str(callout.get("title"))
    if title:
        tw = measure_text_px(title, 17.5, family="serif", bold=True)
        if tw > 808:
            errors.append(f"{prefix}.title overflows 808px ({tw:.0f}px > 808px): {title!r}")

    raw_lines = callout.get("lines", [])
    if isinstance(raw_lines, list) and not callout_wrap and len(raw_lines) > 2:
        errors.append(f"{prefix}.lines has {len(raw_lines)} lines (max 2)")
    c_lines = resolve_lines(raw_lines, 808, 2, 13.0, family="sans", auto_wrap=callout_wrap)
    for li, line in enumerate(c_lines):
        w = measure_text_px(line, 13.0, family="sans")
        if w > 808:
            errors.append(f"{prefix}.lines[{li}] overflows 808px ({w:.0f}px > 808px): {line!r}")


def _validate_callout_layout(
    callout: Any,
    prefix: str,
    auto_wrap: bool,
    errors: list[str],
) -> None:
    errors.extend(
        validate_callout_layout(
            callout,
            measure_fn=measure_text_px,
            resolve_lines_fn=resolve_lines,
            safe_url_fn=is_safe_url,
            boxed_validate_fn=_validate_callout_boxed_layout,
            auto_wrap=auto_wrap,
            prefix=prefix,
        )
    )


def validate_layout(spec: dict[str, Any]) -> list[str]:
    """Validate text widths and geometric bounds against SVG box dimensions."""
    errors: list[str] = []
    auto_wrap = bool(spec.get("auto_wrap", False))

    if "compile_mode" in spec and spec["compile_mode"] is not None:
        cm = spec["compile_mode"]
        if not isinstance(cm, str) or cm not in ("hybrid", "editorial"):
            errors.append(f"compile_mode must be 'hybrid' or 'editorial', got {cm!r}")

    if "hero" in spec:
        hero = spec["hero"]
        if not isinstance(hero, dict):
            errors.append("hero must be an object")
        else:
            hero_variant = _check_variant("hero", hero, "hero", errors)
            if hero.get("url") and not is_safe_url(str(hero["url"])):
                errors.append(f"hero.url uses disallowed URL scheme: {hero['url']!r}")
            if hero_variant != "native":
                hero_wrap = bool(hero.get("auto_wrap", auto_wrap))
                mark_obj = hero.get("mark")
                if mark_obj is not None and not isinstance(mark_obj, dict):
                    errors.append("hero.mark must be an object")
                elif isinstance(mark_obj, dict):
                    if "light_svg_file" in mark_obj and (
                        not isinstance(mark_obj["light_svg_file"], str) or not mark_obj["light_svg_file"].strip()
                    ):
                        errors.append("hero.mark.light_svg_file must be a non-empty path string")
                    for cfield in ("light_fill", "light_tile_from", "light_tile_to", "light_tile_border"):
                        cval = mark_obj.get(cfield)
                        if cval is not None and not isinstance(cval, str):
                            errors.append(f"hero.mark.{cfield} must be a color token string")
                has_mark = bool(mark_obj)
                raw_wm = hero.get("wordmark")
                raw_eb = hero.get("eyebrow")
                if raw_wm is not None and not isinstance(raw_wm, str):
                    errors.append("hero.wordmark must be a string")
                elif _has_control_char(raw_wm):
                    errors.append("hero.wordmark contains XML-illegal control characters")
                if raw_eb is not None and not isinstance(raw_eb, str):
                    errors.append("hero.eyebrow must be a string")
                elif _has_control_char(raw_eb):
                    errors.append("hero.eyebrow contains XML-illegal control characters")
                wordmark = _single_line_opt(raw_wm) if isinstance(raw_wm, str) else ""
                has_wordmark = bool(wordmark)
                has_lockup = has_mark or has_wordmark
                has_schematic = bool(hero.get("schematic"))
                max_x = 516 if has_schematic else 824
                left_max_w = max_x - 36
                header_x = 86 if has_mark else (49 if has_wordmark else 36)
                header_max_w = max_x - header_x

                eyebrow = _single_line_opt(raw_eb) if isinstance(raw_eb, str) else ""
                if has_mark and has_wordmark:
                    w = measure_text_px(wordmark, 16, family="mono", bold=True, letter_spacing=0.4)
                    if w > header_max_w:
                        errors.append(f"hero.wordmark overflows left column ({w:.0f}px > {header_max_w}px)")
                elif has_wordmark:
                    wm_size = 22 if eyebrow else 24
                    w = measure_text_px(wordmark, wm_size, family="sans", bold=True, letter_spacing=-0.3)
                    if w > header_max_w:
                        errors.append(f"hero.wordmark overflows left column ({w:.0f}px > {header_max_w}px)")

                if eyebrow:
                    eb_size = 10.5 if has_wordmark else 11.0
                    eb_ls = 1.4 if (has_mark and has_wordmark) else (1.3 if has_wordmark else 1.5)
                    w = measure_text_px(eyebrow, eb_size, family="mono", bold=True, letter_spacing=eb_ls)
                    if w > header_max_w:
                        errors.append(f"hero.eyebrow overflows left column ({w:.0f}px > {header_max_w}px)")

                hl_size = 29 if has_lockup else 30
                raw_hl = hero.get("headline", [])
                if isinstance(raw_hl, list) and not hero_wrap and len(raw_hl) > 2:
                    errors.append(f"hero.headline has {len(raw_hl)} lines (max 2)")
                headlines = resolve_lines(raw_hl, left_max_w, 2, hl_size, family="serif", bold=True, auto_wrap=hero_wrap)
                for idx, line in enumerate(headlines):
                    w = measure_text_px(line, hl_size, family="serif", bold=True)
                    if w > left_max_w:
                        errors.append(f"hero.headline[{idx}] overflows left column ({w:.0f}px > {left_max_w}px): {line!r}")

                raw_sub = hero.get("subtitle", [])
                if isinstance(raw_sub, list) and not hero_wrap and len(raw_sub) > 2:
                    errors.append(f"hero.subtitle has {len(raw_sub)} lines (max 2)")
                subtitles = resolve_lines(raw_sub, left_max_w, 2, 13.5, family="sans", auto_wrap=hero_wrap)
                for idx, line in enumerate(subtitles):
                    w = measure_text_px(line, 13.5, family="sans")
                    if w > left_max_w:
                        errors.append(f"hero.subtitle[{idx}] overflows left column ({w:.0f}px > {left_max_w}px): {line!r}")

                chips = hero.get("chips", [])
                if not isinstance(chips, list):
                    errors.append("hero.chips must be a list of chip objects")
                else:
                    if len(chips) > 4:
                        errors.append(f"hero.chips has {len(chips)} items (max 4)")
                    valid_chips: list[dict[str, Any]] = []
                    for ci, chip in enumerate(chips[:4]):
                        if not isinstance(chip, dict) or not str(chip.get("label", "")).strip():
                            errors.append(f"hero.chips[{ci}] must be an object with a non-empty 'label'")
                            continue
                        valid_chips.append(chip)
                        cw = chip_width(chip)
                        if cw < 40:
                            errors.append(f"hero.chips[{ci}].width ({cw}px) must be at least 40px")
                        needed = measure_text_px(str(chip["label"]), 11.5, family="sans") + 32
                        if cw < needed:
                            errors.append(
                                f"hero.chips[{ci}] explicit width ({cw}px) is narrower than label ({needed:.0f}px)"
                            )
                    if valid_chips:
                        total_chips_w = sum(chip_width(c) for c in valid_chips) + 10 * max(0, len(valid_chips) - 1)
                        if 36 + total_chips_w > max_x:
                            errors.append(
                                f"hero.chips right edge ({36 + total_chips_w}px) exceeds safe bound ({max_x}px)"
                            )

                schematic = hero.get("schematic")
                if schematic is not None and not isinstance(schematic, dict):
                    errors.append("hero.schematic must be an object")
                elif isinstance(schematic, dict):
                    s_title = str(schematic.get("title", "ARCHITECTURE"))
                    w = measure_text_px(s_title, 10, family="mono", letter_spacing=1.2)
                    if w > 264:
                        errors.append(f"hero.schematic.title overflows ({w:.0f}px > 264px)")

                    left = schematic.get("left", {"title": "INPUT", "sub": "parsed"})
                    if isinstance(left, dict):
                        for field, size, fam, bold in (
                            ("title", 10.5, "mono", True),
                            ("sub", 10.0, "sans", False),
                        ):
                            val = str(left.get(field, ""))
                            w = measure_text_px(val, size, family=fam, bold=bold)
                            if w > 72:
                                errors.append(f"hero.schematic.left.{field} overflows node ({w:.0f}px > 72px): {val!r}")

                    center = schematic.get("center", {"title": "CORE", "sub1": "policy", "sub2": "gate"})
                    if isinstance(center, dict):
                        for field, size, fam, bold in (
                            ("title", 10.5, "mono", True),
                            ("sub1", 10.0, "sans", False),
                            ("sub2", 10.0, "sans", False),
                        ):
                            val = str(center.get(field, ""))
                            w = measure_text_px(val, size, family=fam, bold=bold)
                            if w > 76:
                                errors.append(f"hero.schematic.center.{field} overflows node ({w:.0f}px > 76px): {val!r}")

                    right = schematic.get("right", {"title": "OUT", "sub": "verified"})
                    if isinstance(right, dict):
                        for field, size, fam, bold in (
                            ("title", 10.0, "mono", True),
                            ("sub", 10.0, "sans", False),
                        ):
                            val = str(right.get(field, ""))
                            w = measure_text_px(val, size, family=fam, bold=bold)
                            if w > 50:
                                errors.append(f"hero.schematic.right.{field} overflows node ({w:.0f}px > 50px): {val!r}")

                    status = str(schematic.get("status", "status: nominal"))
                    w = measure_text_px(status, 10, family="mono")
                    if w > 231:
                        errors.append(f"hero.schematic.status overflows status bar ({w:.0f}px > 231px): {status!r}")

    nav_variant = _check_variant("nav", None, "nav_variant", errors, explicit=spec.get("nav_variant"))
    if "nav" in spec:
        nav_items = spec["nav"]
        if not isinstance(nav_items, list):
            errors.append("nav must be a list of link objects")
        elif nav_items:
            valid_nav: list[dict[str, Any]] = []
            for ni, item in enumerate(nav_items):
                if not isinstance(item, dict) or not str(item.get("label", "")).strip():
                    errors.append(f"nav[{ni}] must be an object with a non-empty 'label'")
                    continue
                if not str(item.get("url", "")).strip():
                    errors.append(f"nav[{ni}].url is required")
                if item.get("url") and not is_safe_url(str(item["url"])):
                    errors.append(f"nav[{ni}].url uses disallowed URL scheme: {item['url']!r}")
                valid_nav.append(item)
                if nav_variant != "native":
                    nw = nav_pill_width(item)
                    if nw < 40:
                        errors.append(f"nav[{ni}].width ({nw}px) must be at least 40px")
                    needed = measure_text_px(str(item["label"]), 12.0, family="sans") + 32
                    if nw < needed:
                        errors.append(
                            f"nav[{ni}] explicit width ({nw}px) is narrower than label ({needed:.0f}px)"
                        )
            if valid_nav and nav_variant != "native":
                total_nav_w = sum(nav_pill_width(item) for item in valid_nav) + 6 * max(0, len(valid_nav) - 1)
                if total_nav_w > 860:
                    errors.append(f"nav pills row overflows 860px ({total_nav_w}px > 860px)")

    if "stats" in spec:
        _validate_stats_layout(spec["stats"], "stats", errors)

    if "feature" in spec:
        _validate_feature_layout(spec["feature"], "feature", auto_wrap, errors)

    diagram_pref: str | None = None
    try:
        diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))
    except ValueError as exc:
        errors.append(str(exc))
    try:
        validate_surface(spec.get("surface"), field="surface")
    except ValueError as exc:
        errors.append(str(exc))

    if "diagram" in spec:
        _validate_diagram_layout(spec["diagram"], "diagram", errors, preference=diagram_pref)

    if "callout" in spec:
        _validate_callout_layout(spec["callout"], "callout", auto_wrap, errors)

    if "table" in spec:
        validate_table_layout(
            spec["table"],
            "table",
            errors,
            measure_fn=measure_text_px,
            is_safe_url_fn=is_safe_url,
        )

    if "code" in spec:
        errors.extend(
            validate_code_layout(
                spec["code"],
                measure_fn=measure_text_px,
                safe_url_fn=is_safe_url,
                prefix="code",
            )
        )

    if "prose" in spec:
        errors.extend(
            validate_prose_layout(
                spec["prose"],
                measure_fn=measure_text_px,
                safe_url_fn=is_safe_url,
                prefix="prose",
            )
        )

    if "list" in spec:
        errors.extend(
            validate_list_layout(
                spec["list"],
                measure_fn=measure_text_px,
                safe_url_fn=is_safe_url,
                prefix="list",
            )
        )

    if "sections" in spec:
        secs = spec["sections"]
        if not isinstance(secs, list):
            errors.append("sections must be a list of section objects")
        else:
            for si, sec in enumerate(secs):
                _validate_section_layout(sec, f"sections[{si}]", errors)

    cards_variant = _check_variant("cards", None, "cards_variant", errors, explicit=spec.get("cards_variant"))
    if "cards" in spec:
        _validate_cards_layout(spec["cards"], "cards", auto_wrap, errors, variant=cards_variant or "boxed")

    if "blocks" in spec and spec["blocks"] is not None:
        blocks = spec["blocks"]
        if not isinstance(blocks, dict):
            errors.append("blocks must be a JSON object mapping block IDs to module definitions")
        else:
            for bid, block in blocks.items():
                if not isinstance(bid, str) or not BLOCK_ID_RE.fullmatch(bid):
                    errors.append(f"blocks.{bid!r} ID must match ^[a-z0-9]+(?:-[a-z0-9]+)*$")
                    continue
                if not isinstance(block, dict):
                    errors.append(f"blocks.{bid} must be an object")
                    continue
                btype = block.get("type")
                if btype not in BLOCK_TYPES:
                    valid = ", ".join(sorted(BLOCK_TYPES))
                    errors.append(f"blocks.{bid}.type {btype!r} invalid; expected one of: {valid}")
                    continue
                bwrap = block["auto_wrap"] if isinstance(block.get("auto_wrap"), bool) else auto_wrap
                if btype == "stats":
                    _validate_stats_layout(block, f"blocks.{bid}", errors)
                elif btype == "section":
                    _validate_section_layout(block, f"blocks.{bid}", errors)
                elif btype == "diagram":
                    _validate_diagram_layout(block, f"blocks.{bid}", errors, preference=diagram_pref)
                elif btype == "callout":
                    _validate_callout_layout(block, f"blocks.{bid}", bwrap, errors)
                elif btype == "table":
                    validate_table_layout(
                        block,
                        f"blocks.{bid}",
                        errors,
                        measure_fn=measure_text_px,
                        is_safe_url_fn=is_safe_url,
                    )
                elif btype == "code":
                    errors.extend(
                        validate_code_layout(
                            block,
                            measure_fn=measure_text_px,
                            safe_url_fn=is_safe_url,
                            prefix=f"blocks.{bid}",
                        )
                    )
                elif btype == "prose":
                    errors.extend(
                        validate_prose_layout(
                            block,
                            measure_fn=measure_text_px,
                            safe_url_fn=is_safe_url,
                            prefix=f"blocks.{bid}",
                        )
                    )
                elif btype == "list":
                    errors.extend(
                        validate_list_layout(
                            block,
                            measure_fn=measure_text_px,
                            safe_url_fn=is_safe_url,
                            prefix=f"blocks.{bid}",
                        )
                    )
                elif btype == "feature":
                    _validate_feature_layout(block, f"blocks.{bid}", bwrap, errors)
                elif btype == "cards":
                    bvar = _check_variant("cards", block, f"blocks.{bid}", errors)
                    cards_list = block.get("cards")
                    if not isinstance(cards_list, list) or not cards_list:
                        errors.append(f"blocks.{bid}.cards must be a non-empty list")
                    else:
                        _validate_cards_layout(
                            cards_list, f"blocks.{bid}.cards", bwrap, errors, variant=bvar or "boxed"
                        )

    if "attribution" in spec:
        attr_val = spec["attribution"]
        if not (isinstance(attr_val, bool) or attr_val in ("top", "footer")):
            errors.append(
                f"attribution must be true, false, 'top', or 'footer', got {attr_val!r}"
            )

    return errors


def warn_mobile_readability(spec: dict[str, Any], viewport_px: int = 390) -> list[str]:
    """Return non-fatal readability warnings for modules that scale tightly on mobile viewports."""
    warnings: list[str] = []
    effective_w = max(240, viewport_px - 32)
    scale = effective_w / 860.0
    try:
        diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))
    except ValueError:
        diagram_pref = None

    def _check_diagram(diag: Any, prefix: str) -> None:
        if not isinstance(diag, dict):
            return
        try:
            eff = resolve_diagram_variant(diag, preference=diagram_pref)
        except ValueError:
            return
        if eff in ("schematic", "boxed"):
            nodes = diag.get("nodes") or []
            if isinstance(nodes, list) and len(nodes) >= 5:
                sub_px = 10.5 * scale
                warnings.append(
                    f"{prefix}: {len(nodes)}-node horizontal {eff} diagram scales subtitles to ~{sub_px:.1f}px "
                    f"at {viewport_px}px mobile width; consider 3-4 nodes or variant 'layers'"
                )

    def _check_table(tbl: Any, prefix: str) -> None:
        if not isinstance(tbl, dict):
            return
        try:
            var = resolve_variant("table", tbl)
        except ValueError:
            return
        if var == "native":
            return
        cols = tbl.get("columns") or []
        if not isinstance(cols, list):
            return
        if len(cols) >= 5:
            cell_px = 12.5 * scale
            hint = "consider 3-4 columns" if tbl.get("copy_fallback") else "consider 3-4 columns and copy_fallback: true"
            warnings.append(
                f"{prefix}: {len(cols)}-column SVG table scales text to ~{cell_px:.1f}px at {viewport_px}px mobile width; {hint}"
            )
        elif len(cols) == 4 and not tbl.get("copy_fallback"):
            warnings.append(
                f"{prefix}: 4-column SVG table lacks copy_fallback: true for small {viewport_px}px mobile screens"
            )

    def _check_stats(st: Any, prefix: str) -> None:
        if not isinstance(st, dict):
            return
        try:
            var = resolve_variant("stats", st)
        except ValueError:
            return
        if var == "native":
            return
        items = st.get("items") or []
        if isinstance(items, list) and len(items) >= 5:
            lbl_px = 10.0 * scale
            warnings.append(
                f"{prefix}: {len(items)}-item stats strip scales labels to ~{lbl_px:.1f}px at {viewport_px}px mobile width; "
                "consider 3-4 KPIs"
            )

    def _check_code(code: Any, prefix: str) -> None:
        if not isinstance(code, dict):
            return
        try:
            var = resolve_variant("code", code)
        except ValueError:
            return
        if var == "split" and not code.get("copy_fallback"):
            warnings.append(
                f"{prefix}: side-by-side 'split' code block lacks copy_fallback: true for {viewport_px}px mobile readers"
            )

    def _check_prose(prose: Any, prefix: str) -> None:
        if not isinstance(prose, dict):
            return
        try:
            var = resolve_variant("prose", prose)
        except ValueError:
            return
        if var == "marginalia" and not prose.get("copy_fallback"):
            rail_px = 10.5 * scale
            warnings.append(
                f"{prefix}: two-column 'marginalia' prose scales margin text to ~{rail_px:.1f}px at {viewport_px}px "
                "mobile width and lacks copy_fallback: true"
            )

    def _check_list(elist: Any, prefix: str) -> None:
        if not isinstance(elist, dict):
            return
        try:
            var = resolve_variant("list", elist)
        except ValueError:
            return
        if var == "grid" and not elist.get("copy_fallback"):
            cell_px = 12.5 * scale
            warnings.append(
                f"{prefix}: 2-column 'grid' list scales cell copy to ~{cell_px:.1f}px at {viewport_px}px "
                "mobile width and lacks copy_fallback: true"
            )

    _check_diagram(spec.get("diagram"), "diagram")
    _check_table(spec.get("table"), "table")
    _check_stats(spec.get("stats"), "stats")
    _check_code(spec.get("code"), "code")
    _check_prose(spec.get("prose"), "prose")
    _check_list(spec.get("list"), "list")

    blocks = spec.get("blocks")
    if isinstance(blocks, dict):
        for bid, block in blocks.items():
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "diagram":
                _check_diagram(block, f"blocks.{bid}")
            elif btype == "table":
                _check_table(block, f"blocks.{bid}")
            elif btype == "stats":
                _check_stats(block, f"blocks.{bid}")
            elif btype == "code":
                _check_code(block, f"blocks.{bid}")
            elif btype == "prose":
                _check_prose(block, f"blocks.{bid}")
            elif btype == "list":
                _check_list(block, f"blocks.{bid}")

    return warnings


def validate_links(
    spec: dict[str, Any],
    repo_root: Path,
    readme_text: str | None = None,
) -> list[str]:
    """Validate that local relative URLs and in-README anchor links resolve."""
    errors: list[str] = []
    urls: list[tuple[str, str]] = []
    if "hero" in spec and isinstance(spec["hero"], dict) and spec["hero"].get("url"):
        urls.append(("hero.url", str(spec["hero"]["url"])))
    for idx, item in enumerate(spec.get("nav", [])):
        if isinstance(item, dict) and item.get("url"):
            urls.append((f"nav[{idx}].url", str(item["url"])))
    if "stats" in spec and isinstance(spec["stats"], dict):
        urls.extend(collect_stats_urls(spec["stats"], "stats"))
    if "feature" in spec and isinstance(spec["feature"], dict) and spec["feature"].get("url"):
        urls.append(("feature.url", str(spec["feature"]["url"])))
    if "diagram" in spec and isinstance(spec["diagram"], dict):
        urls.extend(collect_diagram_urls(spec["diagram"], "diagram"))
    if "callout" in spec and isinstance(spec["callout"], dict):
        urls.extend(collect_callout_urls(spec["callout"], "callout"))
    if "table" in spec:
        urls.extend(collect_table_urls(spec["table"], "table"))
    if "code" in spec and isinstance(spec["code"], dict):
        urls.extend(collect_code_urls(spec["code"], "code"))
    if "prose" in spec and isinstance(spec["prose"], dict):
        urls.extend(collect_prose_urls(spec["prose"], "prose"))
    if "list" in spec and isinstance(spec["list"], dict):
        urls.extend(collect_list_urls(spec["list"], "list"))
    for idx, sec in enumerate(spec.get("sections", [])):
        if isinstance(sec, dict):
            urls.extend(collect_section_urls(sec, f"sections[{idx}]"))
    for idx, card in enumerate(spec.get("cards", [])):
        if isinstance(card, dict) and card.get("url"):
            urls.append((f"cards[{idx}].url", str(card["url"])))
    blocks = spec.get("blocks")
    if isinstance(blocks, dict):
        for bid, block in blocks.items():
            if not isinstance(block, dict):
                continue
            if block.get("type") == "table":
                urls.extend(collect_table_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "code":
                urls.extend(collect_code_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "prose":
                urls.extend(collect_prose_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "list":
                urls.extend(collect_list_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "diagram":
                urls.extend(collect_diagram_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "callout":
                urls.extend(collect_callout_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "section":
                urls.extend(collect_section_urls(block, f"blocks.{bid}"))
            elif block.get("type") == "stats":
                urls.extend(collect_stats_urls(block, f"blocks.{bid}"))
            elif block.get("url"):
                urls.append((f"blocks.{bid}.url", str(block["url"])))
            if block.get("type") == "cards" and isinstance(block.get("cards"), list):
                for ci, card in enumerate(block["cards"]):
                    if isinstance(card, dict) and card.get("url"):
                        urls.append((f"blocks.{bid}.cards[{ci}].url", str(card["url"])))

    readme_anchors = extract_markdown_anchors(readme_text) if readme_text is not None else None
    resolved_root = repo_root.resolve()

    for field, raw_url in urls:
        url = raw_url.strip()
        if not is_safe_url(url):
            errors.append(f"{field}: disallowed URL scheme: {raw_url!r}")
            continue
        parsed = urlparse(url)
        if parsed.scheme.lower() in ("http", "https", "mailto"):
            continue
        if url.startswith("#"):
            if readme_anchors is not None:
                frag = unquote(url[1:]).strip().lower()
                if frag not in readme_anchors:
                    errors.append(f"{field}: anchor {url!r} not found in README headings")
            continue
        raw_path, _, frag = url.partition("#")
        path_part = unquote(raw_path.split("?", 1)[0])
        if path_part.startswith("/"):
            errors.append(f"{field}: absolute local path not allowed in repo links: {url!r}")
            continue
        target = (resolved_root / path_part).resolve()
        if not target.is_relative_to(resolved_root):
            errors.append(f"{field}: local link escapes repository root: {url!r}")
            continue
        if not target.exists():
            errors.append(f"{field}: local target does not exist: {url!r}")
            continue
        if frag and target.is_file() and target.suffix.lower() in (".md", ".markdown"):
            target_anchors = extract_markdown_anchors(target.read_text(encoding="utf-8", errors="ignore"))
            if unquote(frag).strip().lower() not in target_anchors:
                errors.append(f"{field}: anchor #{frag} not found in {path_part}")

    return errors


def validate_svg(svg_text: str, filename: str = "<memory>") -> None:
    if not svg_text.strip():
        raise ValueError(f"{filename}: empty SVG output")
    for label, pattern in FORBIDDEN_SVG_PATTERNS:
        if pattern.search(svg_text):
            raise ValueError(f"{filename}: forbidden GitHub SVG construct ({label})")
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        raise ValueError(f"{filename}: invalid XML: {exc}") from exc
    if not root.tag.endswith("svg"):
        raise ValueError(f"{filename}: root element must be <svg>, got {root.tag}")
    for elem in root.iter():
        tag_lower = _local_tag(elem.tag).lower()
        if tag_lower in ("script", "foreignobject"):
            raise ValueError(f"{filename}: forbidden GitHub SVG construct (<{tag_lower}> element)")
        for attr in elem.attrib:
            if _local_tag(attr).lower().startswith("on"):
                raise ValueError(f"{filename}: forbidden GitHub SVG construct (inline event handler {attr!r})")


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _collect_visible_paths(elem: ET.Element, out: list[tuple[str, str | None]]) -> None:
    for child in elem:
        name = _local_tag(child.tag)
        if name in SKIP_GEOMETRY_CONTAINERS:
            continue
        if name == "path":
            d_attr = (child.attrib.get("d") or "").strip()
            if d_attr:
                out.append((d_attr, child.attrib.get("fill-rule")))
        _collect_visible_paths(child, out)


def _sanitize_style_text(css: str) -> str:
    if "<" in css or ">" in css:
        raise ValueError("hero.mark <style> may not contain angle brackets")
    for pattern in FORBIDDEN_STYLE_PATTERNS:
        if pattern.search(css):
            raise ValueError("hero.mark <style> contains forbidden CSS construct")
    return css.strip()


def _sanitize_artwork_element(elem: ET.Element, id_prefix: str, indent: int = 8) -> str:
    name = _local_tag(elem.tag)
    if name in ("metadata", "title", "desc"):
        return ""
    if name not in SAFE_ARTWORK_TAGS:
        raise ValueError(f"hero.mark preserve_colors disallows SVG element <{name}>")

    pad = " " * indent
    if name == "style":
        css_text = _sanitize_style_text(elem.text or "")
        if not css_text:
            return ""
        return f"{pad}<style>{css_text}</style>"

    anim_attr = (elem.attrib.get("attributeName") or "").strip() if name in ("animate", "animateTransform") else ""
    if name in ("animate", "animateTransform") and anim_attr not in SAFE_ANIMATE_ATTRS:
        raise ValueError(f"hero.mark disallows animated attributeName {anim_attr!r}")

    attrs: list[str] = []
    for raw_k, raw_v in elem.attrib.items():
        if "}" in raw_k:
            raise ValueError(f"hero.mark preserve_colors disallows namespaced attribute {raw_k!r}")
        if raw_k not in SAFE_ARTWORK_ATTRS:
            continue
        val = raw_v.strip()
        if raw_k == "id":
            if not SAFE_ID_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains invalid SVG id {val!r}")
            val = f"{id_prefix}{val}"
        elif raw_k == "class":
            if not SAFE_CLASS_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains invalid class {val!r}")
        elif raw_k == "d":
            if not SAFE_PATH_D_RE.fullmatch(val):
                raise ValueError("hero.mark contains unsupported characters in SVG path data")
        elif raw_k == "values" and name == "animate" and anim_attr == "d":
            frames = [frame.strip() for frame in val.split(";") if frame.strip()]
            if not frames or any(not SAFE_PATH_D_RE.fullmatch(frame) for frame in frames):
                raise ValueError("hero.mark <animate> values contain unsupported SVG path data")
        elif raw_k == "transform":
            if not SAFE_TRANSFORM_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains unsupported SVG transform {val!r}")
        elif raw_k in ("fill", "stroke", "clip-path", "mask", "filter"):
            m = URL_REF_RE.fullmatch(val)
            if m:
                val = f"url(#{id_prefix}{m.group(1)})"
            elif not SAFE_ATTR_VAL_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains unsupported {raw_k} value {val!r}")
        else:
            if not SAFE_ATTR_VAL_RE.fullmatch(val):
                raise ValueError(f"hero.mark contains unsupported {raw_k} value {val!r}")
        attrs.append(f'{raw_k}="{esc(val)}"')

    attr_str = (" " + " ".join(attrs)) if attrs else ""
    children = [
        rendered
        for child in elem
        if (rendered := _sanitize_artwork_element(child, id_prefix, indent + 2))
    ]
    if children:
        inner = "\n".join(children)
        return f"{pad}<{name}{attr_str}>\n{inner}\n{pad}</{name}>"
    return f"{pad}<{name}{attr_str}/>"


def load_mark_artwork(mark: dict[str, Any], base_dir: Path | None = None, id_prefix: str = "mfm-") -> tuple[str, str]:
    """Load and sanitize multi-color static vector artwork from an SVG file."""
    svg_file = mark.get("svg_file")
    if not svg_file:
        raise ValueError("hero.mark with preserve_colors=true requires 'svg_file'")
    src = Path(svg_file)
    if not src.is_absolute() and base_dir is not None:
        src = (base_dir / src).resolve()
    if not src.is_file():
        raise ValueError(f"hero.mark.svg_file not found: {src}")
    raw_svg = src.read_text(encoding="utf-8")
    validate_svg(raw_svg, str(src))
    root = ET.fromstring(raw_svg)
    view_box = mark.get("view_box") or root.attrib.get("viewBox")
    if not view_box or not SAFE_VIEWBOX_RE.fullmatch(str(view_box)):
        raise ValueError(f"hero.mark requires a valid 4-number view_box, got {view_box!r}")
    parts = [
        rendered
        for child in root
        if (rendered := _sanitize_artwork_element(child, id_prefix, indent=8))
    ]
    if not parts:
        raise ValueError("hero.mark.svg_file contains no renderable SVG artwork")
    return str(view_box).strip(), "\n".join(parts)


def load_mark_geometry(mark: dict[str, Any], base_dir: Path | None = None) -> tuple[str, list[tuple[str, str | None]]]:
    """Resolve and sanitize vector path geometry for a hero brand mark."""
    view_box = mark.get("view_box")
    paths: list[tuple[str, str | None]] = []

    svg_file = mark.get("svg_file")
    if svg_file:
        src = Path(svg_file)
        if not src.is_absolute() and base_dir is not None:
            src = (base_dir / src).resolve()
        if not src.is_file():
            raise ValueError(f"hero.mark.svg_file not found: {src}")
        raw_svg = src.read_text(encoding="utf-8")
        validate_svg(raw_svg, str(src))
        root = ET.fromstring(raw_svg)
        if not view_box:
            view_box = root.attrib.get("viewBox")
        _collect_visible_paths(root, paths)
    else:
        raw_paths = mark.get("paths")
        if raw_paths is None and "path" in mark:
            raw_paths = [mark["path"]]
        if isinstance(raw_paths, str):
            raw_paths = [raw_paths]
        for entry in raw_paths or []:
            if isinstance(entry, dict):
                d_attr = str(entry.get("d", "")).strip()
                rule = entry.get("fill_rule")
            else:
                d_attr = str(entry).strip()
                rule = mark.get("fill_rule")
            if d_attr:
                paths.append((d_attr, rule))

    if not view_box or not SAFE_VIEWBOX_RE.fullmatch(str(view_box)):
        raise ValueError(f"hero.mark requires a valid 4-number view_box, got {view_box!r}")
    if not paths:
        raise ValueError("hero.mark requires at least one SVG path via 'path', 'paths', or 'svg_file'")

    sanitized: list[tuple[str, str | None]] = []
    default_rule = mark.get("fill_rule")
    for d_attr, rule in paths:
        if not SAFE_PATH_D_RE.fullmatch(d_attr):
            raise ValueError("hero.mark contains unsupported characters in SVG path data")
        final_rule = rule or default_rule
        if final_rule is not None and final_rule not in ("evenodd", "nonzero"):
            raise ValueError(f"hero.mark fill_rule must be 'evenodd' or 'nonzero', got {final_rule!r}")
        sanitized.append((d_attr, final_rule))

    return str(view_box).strip(), sanitized

