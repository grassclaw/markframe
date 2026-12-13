"""Legacy boxed SVG renderers and top-level component dispatch helpers."""

from __future__ import annotations

from typing import Any

from markframe.components.callout import CALLOUT_PRESETS, render_callout_svg
from markframe.components.code import render_code_svg
from markframe.components.diagram import (
    render_diagram_layers_svg,
    render_diagram_schematic_svg,
    resolve_diagram_variant,
)
from markframe.components.elist import render_list_svg
from markframe.components.prose import render_prose_svg
from markframe.components.section import render_section_svg, resolve_section_level
from markframe.components.stats import render_stats_svg
from markframe.components.table import render_table_svg
from markframe.metrics import (
    MONO,
    SANS,
    SERIF,
    _has_control_char,
    _opt_str,
    _single_line_opt,
    diagram_arrow_gap,
    esc,
    feature_cta_width,
    measure_text_px,
    resolve_lines,
    section_meta_width,
)
from markframe.palettes import color_of
from markframe.registry import resolve_variant
from markframe.surface import resolve_surface

def render_stats_boxed(stats: dict[str, Any], p: dict[str, str]) -> str:
    if not isinstance(stats, dict):
        raise ValueError("stats must be an object")
    if _has_control_char(stats.get("eyebrow")):
        raise ValueError("stats.eyebrow contains XML-illegal control characters")
    raw_items = stats.get("items")
    if not isinstance(raw_items, list) or len(raw_items) < 2 or len(raw_items) > 5:
        count = len(raw_items) if isinstance(raw_items, list) else type(raw_items).__name__
        raise ValueError(f"stats module requires 2 to 5 items, got {count}")
    if not all(isinstance(it, dict) for it in raw_items):
        raise ValueError("stats.items must contain objects")
    items: list[dict[str, Any]] = list(raw_items)

    eyebrow_raw = _opt_str(stats.get("eyebrow"))
    has_eyebrow = bool(eyebrow_raw)
    height = 128 if has_eyebrow else 104
    tile_y = 38 if has_eyebrow else 14

    n = len(items)
    gap = 12
    card_w = (804 - gap * (n - 1)) // n
    row_w = n * card_w + gap * (n - 1)
    x0 = 28 + (804 - row_w) // 2
    default_accents = ["cyan", "teal", "blue", "violet", "amber"]

    tile_blocks: list[str] = []
    for idx, item in enumerate(items):
        for field in ("label", "value", "detail"):
            if _has_control_char(item.get(field)):
                raise ValueError(f"stats.items[{idx}].{field} contains XML-illegal control characters")
        x = x0 + idx * (card_w + gap)
        accent = color_of(p, item.get("accent"), default_accents[idx % len(default_accents)])
        label_raw = _opt_str(item.get("label"))
        value_raw = _opt_str(item.get("value"))
        if not label_raw:
            raise ValueError(f"stats.items[{idx}].label is required")
        if not value_raw:
            raise ValueError(f"stats.items[{idx}].value is required")
        label = esc(label_raw)
        value = esc(value_raw)
        detail_raw = _opt_str(item.get("detail"))
        if detail_raw:
            val_svg = (
                f'      <text x="14" y="48" fill="{p["fg"]}" font-family="{SERIF}" '
                f'font-size="22" font-weight="700">{value}</text>\n'
                f'      <text x="14" y="65" fill="{p["muted"]}" font-family="{SANS}" '
                f'font-size="11">{esc(detail_raw)}</text>'
            )
        else:
            val_svg = (
                f'      <text x="14" y="54" fill="{p["fg"]}" font-family="{SERIF}" '
                f'font-size="24" font-weight="700">{value}</text>'
            )
        tile_blocks.append(
            f"""    <g transform="translate({x}, {tile_y})">
      <g clip-path="url(#statsTileClip)">
        <rect width="{card_w}" height="76" fill="{p['subcard']}"/>
        <rect x="0" y="0" width="{card_w}" height="3" fill="{accent}"/>
      </g>
      <rect x="0.5" y="0.5" width="{card_w - 1}" height="75" rx="9.5" stroke="{p['border']}"/>
      <text x="14" y="21" fill="{accent}" font-family="{MONO}" font-size="10" font-weight="600" letter-spacing="0.9">{label}</text>
{val_svg}
    </g>"""
        )

    eyebrow_svg = (
        f'    <text x="28" y="27" fill="{p["cyan"]}" font-family="{MONO}" '
        f'font-size="10" font-weight="600" letter-spacing="1.4">{esc(eyebrow_raw)}</text>\n'
        if has_eyebrow
        else ""
    )
    tiles_joined = "\n".join(tile_blocks)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <linearGradient id="statsSpec" x1="0" y1="0" x2="860" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{p['cyan']}"/>
      <stop offset="50%" stop-color="{p['blue']}"/>
      <stop offset="100%" stop-color="{p['violet']}"/>
    </linearGradient>
    <clipPath id="statsClip">
      <rect width="860" height="{height}" rx="14"/>
    </clipPath>
    <clipPath id="statsTileClip">
      <rect width="{card_w}" height="76" rx="10"/>
    </clipPath>
  </defs>

  <g clip-path="url(#statsClip)">
    <rect width="860" height="{height}" fill="{p['card']}"/>
    <rect x="0" y="0" width="860" height="3" fill="url(#statsSpec)"/>
{eyebrow_svg}{tiles_joined}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="14" stroke="{p['border']}"/>
</svg>
"""


def render_stats(
    stats: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render an SVG stats strip (monograph, ticker, tiles, or legacy boxed)."""
    if not isinstance(stats, dict):
        raise ValueError("stats must be an object")
    variant = resolve_variant("stats", stats)
    effective_surface = resolve_surface(stats, default_surface=surface, field="stats.surface")
    if variant in ("monograph", "ticker", "tiles"):
        return render_stats_svg(
            stats,
            p,
            sans=SANS,
            serif=SERIF,
            mono=MONO,
            color_fn=color_of,
            esc_fn=esc,
            surface=effective_surface,
        )
    if variant == "boxed":
        return render_stats_boxed(stats, p)
    raise ValueError(f"render_stats supports SVG variants only, resolved {variant!r}")



def render_section_boxed(section: dict[str, Any], p: dict[str, str]) -> str:
    if not isinstance(section, dict):
        raise ValueError("section must be an object")
    level = resolve_section_level(section)
    for field in ("title", "index", "eyebrow", "meta"):
        if _has_control_char(section.get(field)):
            raise ValueError(f"section.{field} contains XML-illegal control characters")
    title_raw = _opt_str(section.get("title"))
    if not title_raw:
        raise ValueError("section module requires a non-empty 'title'")
    accent = color_of(p, section.get("accent"), "cyan")
    index_raw = _opt_str(section.get("index"))
    eyebrow_raw = _opt_str(section.get("eyebrow"))
    meta_raw = _opt_str(section.get("meta"))

    if level == 1:
        height, bar_w, badge_y, badge_ty = 70, 5, 22, 39
        eyebrow_y, title_ey_y, title_ey_sz = 24, 52, "21"
        title_plain_y, title_plain_sz = 43, "24"
    elif level == 3:
        height, bar_w, badge_y, badge_ty = 52, 3, 13, 30
        eyebrow_y, title_ey_y, title_ey_sz = 20, 39, "15"
        title_plain_y, title_plain_sz = 32, "16.5"
    else:
        height, bar_w, badge_y, badge_ty = 62, 4, 18, 35
        eyebrow_y, title_ey_y, title_ey_sz = 23, 46, "18"
        title_plain_y, title_plain_sz = 38, "20"

    index_svg = ""
    if index_raw:
        index_svg = (
            f'    <rect x="20" y="{badge_y}" width="34" height="26" rx="8" fill="{p["subcard"]}" '
            f'stroke="{p["border_light"]}"/>\n'
            f'    <text x="37" y="{badge_ty}" text-anchor="middle" fill="{accent}" font-family="{MONO}" '
            f'font-size="11" font-weight="700">{esc(index_raw)}</text>\n'
        )
        title_x = 68
    else:
        title_x = 24

    if eyebrow_raw:
        heading_svg = (
            f'    <text x="{title_x}" y="{eyebrow_y}" fill="{accent}" font-family="{MONO}" '
            f'font-size="10" font-weight="600" letter-spacing="1.3">{esc(eyebrow_raw)}</text>\n'
            f'    <text x="{title_x}" y="{title_ey_y}" fill="{p["fg"]}" font-family="{SERIF}" '
            f'font-size="{title_ey_sz}" font-weight="700">{esc(title_raw)}</text>'
        )
    else:
        heading_svg = (
            f'    <text x="{title_x}" y="{title_plain_y}" fill="{p["fg"]}" font-family="{SERIF}" '
            f'font-size="{title_plain_sz}" font-weight="700">{esc(title_raw)}</text>'
        )

    meta_svg = ""
    if meta_raw:
        meta_w = section_meta_width(meta_raw)
        meta_x = 836 - meta_w
        meta_cx = meta_x + meta_w // 2
        meta_svg = (
            f'\n    <rect x="{meta_x}" y="{badge_y}" width="{meta_w}" height="26" rx="13" '
            f'fill="{p["subcard"]}" stroke="{p["border"]}"/>\n'
            f'    <text x="{meta_cx}" y="{badge_ty}" text-anchor="middle" fill="{p["muted"]}" '
            f'font-family="{MONO}" font-size="10.5">{esc(meta_raw)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <clipPath id="secClip">
      <rect width="860" height="{height}" rx="12"/>
    </clipPath>
  </defs>

  <g clip-path="url(#secClip)">
    <rect width="860" height="{height}" fill="{p['card']}"/>
    <rect x="0" y="0" width="{bar_w}" height="{height}" fill="{accent}"/>
{index_svg}{heading_svg}{meta_svg}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="12" stroke="{p['border']}"/>
</svg>
"""


def render_section(
    section: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render an SVG section divider (monograph, ledger, strip, or legacy boxed)."""
    if not isinstance(section, dict):
        raise ValueError("section must be an object")
    variant = resolve_variant("section", section)
    effective_surface = resolve_surface(section, default_surface=surface, field="section.surface")
    if variant in ("monograph", "ledger", "strip", "split", "kicker", "inline"):
        return render_section_svg(
            section,
            p,
            sans=SANS,
            serif=SERIF,
            mono=MONO,
            measure_fn=measure_text_px,
            color_fn=color_of,
            esc_fn=esc,
            surface=effective_surface,
        )
    if variant == "boxed":
        return render_section_boxed(section, p)
    raise ValueError(f"render_section supports SVG variants only, resolved {variant!r}")


def render_diagram_boxed(diagram: dict[str, Any], p: dict[str, str]) -> str:
    raw_nodes = diagram.get("nodes")
    if not isinstance(raw_nodes, list) or len(raw_nodes) < 2 or len(raw_nodes) > 5 or not all(isinstance(n, dict) for n in raw_nodes):
        count = len(raw_nodes) if isinstance(raw_nodes, list) else type(raw_nodes).__name__
        raise ValueError(f"diagram module requires 2 to 5 node objects, got {count}")
    nodes: list[dict[str, Any]] = list(raw_nodes)

    title_val = diagram.get("title")
    title_raw = "ARCHITECTURE" if title_val is None else str(title_val).strip()
    caption_raw = _opt_str(diagram.get("caption"))
    status_raw = _opt_str(diagram.get("status"))
    has_status = bool(status_raw)
    height = 206 if has_status else 166

    n = len(nodes)
    arrow_gap = diagram_arrow_gap(nodes)
    node_w = (804 - arrow_gap * (n - 1)) // n
    row_w = n * node_w + arrow_gap * (n - 1)
    x0 = 28 + (804 - row_w) // 2
    default_accents = ["cyan", "blue", "violet", "teal", "amber"]

    elements: list[str] = []
    for idx, node in enumerate(nodes):
        x = x0 + idx * (node_w + arrow_gap)
        cx = x + node_w / 2
        accent = color_of(p, node.get("accent"), default_accents[idx % len(default_accents)])
        highlight = bool(node.get("highlight", False))
        ntitle_raw = _opt_str(node.get("title"))
        if not ntitle_raw:
            raise ValueError(f"diagram.nodes[{idx}].title is required")
        ntitle = esc(ntitle_raw)

        sub1_raw = _opt_str(node.get("sub1"))
        sub2_raw = _opt_str(node.get("sub2"))
        sub_raw = _opt_str(node.get("sub"))
        if sub1_raw or sub2_raw:
            subs = [s for s in (sub1_raw, sub2_raw) if s]
        elif sub_raw:
            subs = [sub_raw]
        else:
            subs = []

        if highlight:
            box_svg = (
                f'    <rect x="{x}" y="54" width="{node_w}" height="92" rx="10" '
                f'fill="{p["card"]}" stroke="url(#diagSpec)" stroke-width="1.5"/>\n'
                f'    <rect x="{x + 12}" y="60" width="{node_w - 24}" height="2" rx="1" '
                f'fill="url(#diagSpec)" opacity="0.75"/>'
            )
            title_fill = p["fg"]
        else:
            box_svg = (
                f'    <g transform="translate({x}, 58)">\n'
                f'      <g clip-path="url(#diagNodeClip)">\n'
                f'        <rect width="{node_w}" height="84" fill="{p["subcard"]}"/>\n'
                f'        <rect x="0" y="0" width="{node_w}" height="3" fill="{accent}"/>\n'
                f'      </g>\n'
                f'      <rect x="0.5" y="0.5" width="{node_w - 1}" height="83" rx="9.5" stroke="{p["border_light"]}"/>\n'
                f'    </g>'
            )
            title_fill = accent

        if len(subs) == 0:
            text_svg = (
                f'    <text x="{cx:.1f}" y="104" text-anchor="middle" fill="{title_fill}" '
                f'font-family="{MONO}" font-size="11.5" font-weight="700">{ntitle}</text>'
            )
        elif len(subs) == 1:
            text_svg = (
                f'    <text x="{cx:.1f}" y="95" text-anchor="middle" fill="{title_fill}" '
                f'font-family="{MONO}" font-size="11.5" font-weight="700">{ntitle}</text>\n'
                f'    <text x="{cx:.1f}" y="114" text-anchor="middle" fill="{p["muted"]}" '
                f'font-family="{SANS}" font-size="11">{esc(subs[0])}</text>'
            )
        else:
            sub1_fill = p["blue"] if highlight else p["muted"]
            sub2_fill = p["violet"] if highlight else p["dim"]
            text_svg = (
                f'    <text x="{cx:.1f}" y="87" text-anchor="middle" fill="{title_fill}" '
                f'font-family="{MONO}" font-size="11.5" font-weight="700">{ntitle}</text>\n'
                f'    <text x="{cx:.1f}" y="106" text-anchor="middle" fill="{sub1_fill}" '
                f'font-family="{SANS}" font-size="11">{esc(subs[0])}</text>\n'
                f'    <text x="{cx:.1f}" y="122" text-anchor="middle" fill="{sub2_fill}" '
                f'font-family="{SANS}" font-size="11">{esc(subs[1])}</text>'
            )

        elements.append(f"{box_svg}\n{text_svg}")

        if idx < n - 1:
            ax1 = x + node_w + 3
            ax2 = x + node_w + arrow_gap - 9
            tip = x + node_w + arrow_gap - 2
            amid = (ax1 + tip) / 2
            arrow_parts = [
                f'    <line x1="{ax1}" y1="100" x2="{ax2}" y2="100" stroke="{accent}" stroke-width="1.5"/>',
                f'    <polygon points="{ax2},96 {tip},100 {ax2},104" fill="{accent}"/>',
            ]
            edge_raw = _opt_str(node.get("arrow_label"))
            if edge_raw:
                arrow_parts.append(
                    f'    <text x="{amid:.1f}" y="91" text-anchor="middle" fill="{p["dim"]}" '
                    f'font-family="{MONO}" font-size="9">{esc(edge_raw)}</text>'
                )
            elements.append("\n".join(arrow_parts))

    caption_svg = (
        f'    <text x="832" y="29" text-anchor="end" fill="{p["dim"]}" font-family="{MONO}" '
        f'font-size="10.5">{esc(caption_raw)}</text>\n'
        if caption_raw
        else ""
    )

    pulse_defs = ""
    status_svg = ""
    if has_status:
        status_color = color_of(p, diagram.get("status_accent"), "teal")
        status_ring = ""
        if diagram.get("status_pulse"):
            pulse_defs = (
                "    <style>\n"
                "      @keyframes mfDiagStatusRing { 0%, 100% { transform: scale(1); opacity: 0.55; } 50% { transform: scale(2.0); opacity: 0; } }\n"
                "      .mf-diag-status-ring { transform-box: fill-box; transform-origin: center; animation: mfDiagStatusRing 3.8s ease-out infinite; }\n"
                "      @media (prefers-reduced-motion: reduce) { .mf-diag-status-ring { animation: none !important; opacity: 0 !important; } }\n"
                "    </style>\n"
            )
            status_ring = (
                f'    <circle class="mf-diag-status-ring" cx="44" cy="174" r="3.4" '
                f'fill="none" stroke="{status_color}" stroke-width="1.2"/>\n'
            )
        status_svg = (
            f'\n    <rect x="28" y="160" width="804" height="28" rx="8" fill="{p["card"]}" stroke="{p["border"]}"/>\n'
            f'{status_ring}    <circle cx="44" cy="174" r="3.2" fill="{status_color}"/>\n'
            f'    <text x="56" y="178" fill="{p["muted"]}" font-family="{MONO}" font-size="10.5">{esc(status_raw)}</text>'
        )

    nodes_joined = "\n\n".join(elements)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <linearGradient id="diagSpec" x1="0" y1="0" x2="860" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{p['cyan']}"/>
      <stop offset="50%" stop-color="{p['blue']}"/>
      <stop offset="100%" stop-color="{p['violet']}"/>
    </linearGradient>
    <radialGradient id="diagGlow" cx="50%" cy="40%" r="55%">
      <stop offset="0%" stop-color="{p['blue']}" stop-opacity="0.14"/>
      <stop offset="55%" stop-color="{p['violet']}" stop-opacity="0.05"/>
      <stop offset="100%" stop-color="{p['bg']}" stop-opacity="0"/>
    </radialGradient>
{pulse_defs}    <pattern id="diagDots" width="20" height="20" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="{p['border']}" fill-opacity="0.38"/>
    </pattern>
    <clipPath id="diagClip">
      <rect width="860" height="{height}" rx="14"/>
    </clipPath>
    <clipPath id="diagNodeClip">
      <rect width="{node_w}" height="84" rx="10"/>
    </clipPath>
  </defs>

  <g clip-path="url(#diagClip)">
    <rect width="860" height="{height}" fill="{p['bg']}"/>
    <rect width="860" height="{height}" fill="url(#diagGlow)"/>
    <rect width="860" height="{height}" fill="url(#diagDots)"/>
    <rect x="0" y="0" width="860" height="3" fill="url(#diagSpec)"/>

    <text x="28" y="29" fill="{p['cyan']}" font-family="{MONO}" font-size="10.5" font-weight="600" letter-spacing="1.4">{esc(title_raw)}</text>
{caption_svg}    <line x1="28" y1="41" x2="832" y2="41" stroke="{p['border']}" stroke-width="1"/>

{nodes_joined}{status_svg}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="14" stroke="{p['border']}"/>
</svg>
"""


def render_callout_boxed(
    callout: dict[str, Any],
    p: dict[str, str],
    auto_wrap: bool = False,
) -> str:
    if not isinstance(callout, dict):
        raise ValueError("callout must be an object")
    for field in ("title", "badge", "cta"):
        if _has_control_char(callout.get(field)):
            raise ValueError(f"callout.{field} contains XML-illegal control characters")
    raw_kind = callout.get("kind")
    if raw_kind is None:
        kind = "note"
    elif isinstance(raw_kind, str):
        kind = raw_kind.strip().lower()
    else:
        valid = ", ".join(sorted(CALLOUT_PRESETS))
        raise ValueError(f"unknown callout kind {raw_kind!r}; expected one of: {valid}")
    if kind not in CALLOUT_PRESETS:
        valid = ", ".join(sorted(CALLOUT_PRESETS))
        raise ValueError(f"unknown callout kind {kind!r}; expected one of: {valid}")
    preset_accent, preset_badge = CALLOUT_PRESETS[kind]
    accent = color_of(p, callout.get("accent"), preset_accent)
    badge = esc(_opt_str(callout.get("badge")) or preset_badge)
    title_raw = _opt_str(callout.get("title"))
    if not title_raw:
        raise ValueError("callout module requires a non-empty 'title'")
    raw_lines = callout.get("lines")
    if raw_lines is not None and not isinstance(raw_lines, (str, list)):
        raise ValueError("callout.lines must be a string or list of strings")
    if isinstance(raw_lines, list) and not all(isinstance(x, str) for x in raw_lines):
        raise ValueError("callout.lines items must be strings")
    if isinstance(raw_lines, str) and _has_control_char(raw_lines):
        raise ValueError("callout.lines contains XML-illegal control characters")
    if isinstance(raw_lines, list) and any(_has_control_char(x) for x in raw_lines):
        raise ValueError("callout.lines contains XML-illegal control characters")
    callout_wrap = callout["auto_wrap"] if isinstance(callout.get("auto_wrap"), bool) else auto_wrap
    lines = resolve_lines(raw_lines, 808, 2, 13.0, family="sans", auto_wrap=callout_wrap)
    height = 76 if len(lines) == 0 else (100 if len(lines) == 1 else 118)

    cta_raw = _opt_str(callout.get("cta"))
    cta_svg = ""
    if cta_raw:
        cta_w = feature_cta_width(cta_raw)
        cta_x = 832 - cta_w
        cta_cx = cta_x + cta_w // 2
        cta_svg = (
            f'\n    <rect x="{cta_x}" y="13" width="{cta_w}" height="24" rx="12" '
            f'fill="{p["subcard"]}" stroke="{p["border_light"]}"/>\n'
            f'    <text x="{cta_cx}" y="29" text-anchor="middle" fill="{accent}" '
            f'font-family="{MONO}" font-size="10" font-weight="600">{esc(cta_raw)}</text>'
        )

    body_svg = ""
    if lines:
        body_svg = "\n" + "\n".join(
            f'    <text x="24" y="{78 + li * 19}" fill="{p["muted"]}" '
            f'font-family="{SANS}" font-size="13">{esc(line)}</text>'
            for li, line in enumerate(lines)
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <clipPath id="calloutClip">
      <rect width="860" height="{height}" rx="12"/>
    </clipPath>
  </defs>

  <g clip-path="url(#calloutClip)">
    <rect width="860" height="{height}" fill="{p['card']}"/>
    <rect x="0" y="0" width="4" height="{height}" fill="{accent}"/>

    <circle cx="29" cy="24" r="3.5" fill="{accent}"/>
    <text x="41" y="28" fill="{accent}" font-family="{MONO}" font-size="10" font-weight="600" letter-spacing="1.3">{badge}</text>{cta_svg}

    <text x="24" y="55" fill="{p['fg']}" font-family="{SERIF}" font-size="17.5" font-weight="700">{esc(title_raw)}</text>{body_svg}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="12" stroke="{p['border']}"/>
</svg>
"""


def render_callout(
    callout: dict[str, Any],
    p: dict[str, str],
    auto_wrap: bool = False,
    *,
    surface: str | None = None,
) -> str:
    """Render an SVG callout (rule, monograph, notice, or legacy boxed)."""
    if not isinstance(callout, dict):
        raise ValueError("callout must be an object")
    variant = resolve_variant("callout", callout)
    effective_surface = resolve_surface(callout, default_surface=surface, field="callout.surface")
    if variant in ("rule", "monograph", "notice"):
        return render_callout_svg(
            callout,
            p,
            sans=SANS,
            mono=MONO,
            measure_fn=measure_text_px,
            resolve_lines_fn=resolve_lines,
            color_fn=color_of,
            esc_fn=esc,
            auto_wrap=auto_wrap,
            surface=effective_surface,
        )
    if variant == "boxed":
        return render_callout_boxed(callout, p, auto_wrap=auto_wrap)
    raise ValueError(f"render_callout supports SVG variants only, resolved {variant!r}")


def render_table(
    table: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render a Markdown-outwards SVG table (booktabs, spec, or matrix)."""
    return render_table_svg(
        table,
        p,
        sans=SANS,
        mono=MONO,
        measure_fn=measure_text_px,
        color_fn=color_of,
        esc_fn=esc,
        surface=surface,
    )


def render_diagram(
    diagram: dict[str, Any],
    p: dict[str, str],
    *,
    preference: str | None = None,
    surface: str | None = None,
) -> str:
    """Render an SVG diagram (schematic, layers, or boxed) via resolved variant."""
    effective = resolve_diagram_variant(diagram, preference=preference)
    effective_surface = resolve_surface(diagram, default_surface=surface, field="diagram.surface")
    if effective == "schematic":
        return render_diagram_schematic_svg(
            diagram,
            p,
            sans=SANS,
            mono=MONO,
            measure_fn=measure_text_px,
            color_fn=color_of,
            esc_fn=esc,
            surface=effective_surface,
        )
    if effective == "layers":
        return render_diagram_layers_svg(
            diagram,
            p,
            sans=SANS,
            mono=MONO,
            measure_fn=measure_text_px,
            color_fn=color_of,
            esc_fn=esc,
            surface=effective_surface,
        )
    if effective == "boxed":
        return render_diagram_boxed(diagram, p)
    raise ValueError(f"render_diagram supports SVG variants only, resolved {effective!r}")


def render_code(
    code: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render a Markdown-outwards SVG code block (listing, terminal, diff, or split)."""
    return render_code_svg(
        code,
        p,
        sans=SANS,
        mono=MONO,
        measure_fn=measure_text_px,
        color_fn=color_of,
        esc_fn=esc,
        surface=surface,
    )


def render_prose(
    prose: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render an editorial prose SVG (marginalia or editorial)."""
    return render_prose_svg(
        prose,
        p,
        sans=SANS,
        serif=SERIF,
        mono=MONO,
        measure_fn=measure_text_px,
        color_fn=color_of,
        esc_fn=esc,
        surface=surface,
    )


def render_list(
    elist: dict[str, Any],
    p: dict[str, str],
    *,
    surface: str | None = None,
) -> str:
    """Render an editorial numbered list SVG (grid or ruled)."""
    return render_list_svg(
        elist,
        p,
        sans=SANS,
        serif=SERIF,
        mono=MONO,
        measure_fn=measure_text_px,
        color_fn=color_of,
        esc_fn=esc,
        surface=surface,
    )

