"""Top-band SVG component renderers: hero, navigation pills, feature panel, and bento cards."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from markframe.metrics import (
    MONO,
    SANS,
    SERIF,
    _has_control_char,
    _single_line_opt,
    chip_width,
    esc,
    feature_cta_width,
    nav_pill_width,
    resolve_lines,
)
from markframe.palettes import color_of
from markframe.validate import load_mark_artwork, load_mark_geometry

def render_hero(
    hero: dict[str, Any],
    p: dict[str, str],
    base_dir: Path | None = None,
    auto_wrap: bool = False,
    is_light: bool = False,
) -> str:
    for field in ("wordmark", "eyebrow"):
        val = hero.get(field)
        if val is not None and not isinstance(val, str):
            raise ValueError(f"hero.{field} must be a string")
        if _has_control_char(val):
            raise ValueError(f"hero.{field} contains XML-illegal control characters")
    eyebrow_raw = _single_line_opt(hero.get("eyebrow"))
    wordmark_raw = _single_line_opt(hero.get("wordmark"))
    eyebrow = esc(eyebrow_raw)
    wordmark = esc(wordmark_raw)
    mark = hero.get("mark")
    schematic = hero.get("schematic")
    hero_wrap = bool(hero.get("auto_wrap", auto_wrap))
    left_max_w = (516 if schematic else 824) - 36
    has_mark = bool(mark)
    has_wordmark = bool(wordmark_raw)
    has_lockup = has_mark or has_wordmark
    headline_size = 29 if has_lockup else 30

    headlines = resolve_lines(
        hero.get("headline", []),
        left_max_w,
        2,
        headline_size,
        family="serif",
        bold=True,
        auto_wrap=hero_wrap,
    )
    subtitles = resolve_lines(
        hero.get("subtitle", []),
        left_max_w,
        2,
        13.5,
        family="sans",
        auto_wrap=hero_wrap,
    )
    chips: list[dict[str, Any]] = hero.get("chips", [])
    headline_accent = hero.get("headline_second_accent")

    height = 238 if has_lockup else 220

    mark_defs = ""
    header_svg = ""
    if has_mark:
        tile_from = color_of(
            p, (mark.get("light_tile_from") if is_light else None) or mark.get("tile_from"), "border_light"
        )
        tile_to = color_of(
            p, (mark.get("light_tile_to") if is_light else None) or mark.get("tile_to"), "subcard"
        )
        tile_border = color_of(
            p, (mark.get("light_tile_border") if is_light else None) or mark.get("tile_border"), "border_light"
        )
        effective_mark = (
            {**mark, "svg_file": mark["light_svg_file"]}
            if (is_light and mark.get("light_svg_file"))
            else mark
        )
        tile_sheen = mark.get("tile_sheen")
        sheen_dur = str(mark.get("tile_sheen_dur", "7.5s"))
        if not re.fullmatch(r"\d+(?:\.\d+)?s", sheen_dur):
            raise ValueError(f"hero.mark.tile_sheen_dur must be seconds like '7.5s', got {sheen_dur!r}")
        full_bleed = bool(mark.get("full_bleed"))
        mark_defs = (
            f'    <linearGradient id="markTile" x1="0" y1="0" x2="1" y2="1">\n'
            f'      <stop offset="0%" stop-color="{tile_from}"/>\n'
            f'      <stop offset="100%" stop-color="{tile_to}"/>\n'
            f"    </linearGradient>\n"
            f'    <clipPath id="markTileClip">\n'
            f'      <rect x="36" y="22" width="40" height="42" rx="10"/>\n'
            f"    </clipPath>\n"
        )
        sheen_svg = ""
        if tile_sheen:
            sheen_color = color_of(p, tile_sheen if isinstance(tile_sheen, str) else None, "fg")
            mark_defs += (
                f'    <linearGradient id="markSheen" x1="0" y1="0" x2="1" y2="1">\n'
                f'      <stop offset="0%" stop-color="{sheen_color}" stop-opacity="0"/>\n'
                f'      <stop offset="50%" stop-color="{sheen_color}" stop-opacity="1"/>\n'
                f'      <stop offset="100%" stop-color="{sheen_color}" stop-opacity="0"/>\n'
                f"    </linearGradient>\n"
                f"    <style>\n"
                f"      @keyframes mfTileSheen {{ 0%, 26% {{ transform: translateX(-46px); opacity: 0; }} 48% {{ opacity: 0.22; }} 72%, 100% {{ transform: translateX(52px); opacity: 0; }} }}\n"
                f"      .mf-tile-sheen {{ opacity: 0; animation: mfTileSheen {sheen_dur} ease-in-out infinite; }}\n"
                f"      @media (prefers-reduced-motion: reduce) {{ .mf-tile-sheen {{ animation: none !important; opacity: 0 !important; }} }}\n"
                f"    </style>\n"
            )
            sheen_svg = (
                '      <rect class="mf-tile-sheen" x="30" y="20" width="22" height="46" '
                'transform="skewX(-18)" fill="url(#markSheen)"/>\n'
            )

        if mark.get("preserve_colors"):
            view_box, inner_svg = load_mark_artwork(effective_mark, base_dir=base_dir)
            if full_bleed:
                ix, iy, iw, ih = 36, 22, 40, 42
            else:
                ix, iy, iw, ih = 39, 25, 34, 36
            tile_svg = (
                f'    <g clip-path="url(#markTileClip)">\n'
                f'      <rect x="36" y="22" width="40" height="42" rx="10" fill="url(#markTile)"/>\n'
                f"{sheen_svg}"
                f'      <svg x="{ix}" y="{iy}" width="{iw}" height="{ih}" viewBox="{esc(view_box)}" '
                f'preserveAspectRatio="xMidYMid meet">\n'
                f"{inner_svg}\n"
                f"      </svg>\n"
                f"    </g>\n"
                f'    <rect x="36.5" y="22.5" width="39" height="41" rx="9.5" '
                f'stroke="{tile_border}" stroke-opacity="0.85" stroke-width="1"/>\n'
            )
        else:
            view_box, mark_paths = load_mark_geometry(effective_mark, base_dir=base_dir)
            mark_fill = color_of(
                p, (mark.get("light_fill") if is_light else None) or mark.get("fill"), "fg"
            )
            path_tags = "\n".join(
                f'        <path fill="{mark_fill}"'
                + (f' fill-rule="{rule}"' if rule else "")
                + f' d="{d_attr}"/>'
                for d_attr, rule in mark_paths
            )
            tile_svg = (
                f'    <g clip-path="url(#markTileClip)">\n'
                f'      <rect x="36" y="22" width="40" height="42" rx="10" fill="url(#markTile)"/>\n'
                f"{sheen_svg}"
                f'      <svg x="41" y="27" width="30" height="32" viewBox="{esc(view_box)}" '
                f'preserveAspectRatio="xMidYMid meet">\n'
                f"{path_tags}\n"
                f"      </svg>\n"
                f"    </g>\n"
                f'    <rect x="36.5" y="22.5" width="39" height="41" rx="9.5" '
                f'stroke="{tile_border}" stroke-opacity="0.85" stroke-width="1"/>\n'
            )
        if wordmark:
            lockup_text = (
                f'    <text x="86" y="40" fill="{p["fg"]}" font-family="{MONO}" '
                f'font-size="16" font-weight="700" letter-spacing="0.4">{wordmark}</text>\n'
                f'    <text x="86" y="57" fill="{p["cyan"]}" font-family="{MONO}" '
                f'font-size="10.5" font-weight="600" letter-spacing="1.4">{eyebrow}</text>'
            )
        else:
            lockup_text = (
                f'    <text x="86" y="47" fill="{p["cyan"]}" font-family="{MONO}" '
                f'font-size="11" font-weight="600" letter-spacing="1.5">{eyebrow}</text>'
            )
        header_svg = tile_svg + lockup_text
        headline_y0 = 98
        headline_step = 33
        headline_size = 29
        sub_start_y = 159 if len(headlines) >= 2 else 128
        chips_y = 196 if len(headlines) >= 2 else 174
        schematic_y = 38
    elif has_wordmark:
        bar_fill = color_of(p, headline_accent, "cyan")
        if eyebrow:
            header_svg = (
                f'    <rect x="36" y="22" width="3.5" height="38" rx="1.75" fill="{bar_fill}"/>\n'
                f'    <text x="49" y="42" fill="{p["fg"]}" font-family="{SANS}" '
                f'font-size="22" font-weight="700" letter-spacing="-0.3">{wordmark}</text>\n'
                f'    <text x="49" y="58" fill="{p["cyan"]}" font-family="{MONO}" '
                f'font-size="10.5" font-weight="600" letter-spacing="1.3">{eyebrow}</text>'
            )
        else:
            header_svg = (
                f'    <rect x="36" y="26" width="3.5" height="26" rx="1.75" fill="{bar_fill}"/>\n'
                f'    <text x="49" y="47" fill="{p["fg"]}" font-family="{SANS}" '
                f'font-size="24" font-weight="700" letter-spacing="-0.3">{wordmark}</text>'
            )
        headline_y0 = 98
        headline_step = 33
        headline_size = 29
        sub_start_y = 159 if len(headlines) >= 2 else 128
        chips_y = 196 if len(headlines) >= 2 else 174
        schematic_y = 38
    else:
        header_svg = (
            f'    <text x="36" y="42" fill="{p["cyan"]}" font-family="{MONO}" '
            f'font-size="11" font-weight="600" letter-spacing="1.5">{eyebrow}</text>'
        )
        headline_y0 = 84
        headline_step = 34
        headline_size = 30
        sub_start_y = 148 if len(headlines) >= 2 else 118
        chips_y = 182
        schematic_y = 30

    headline_svg: list[str] = []
    for idx, line in enumerate(headlines[:2]):
        y = headline_y0 + idx * headline_step
        fill = color_of(p, headline_accent) if (idx == 1 and headline_accent) else p["fg"]
        headline_svg.append(
            f'    <text x="36" y="{y}" fill="{fill}" font-family="{SERIF}" '
            f'font-size="{headline_size}" font-weight="700">{esc(line)}</text>'
        )

    subtitle_svg = [
        f'    <text x="36" y="{sub_start_y + idx * 19}" fill="{p["muted"]}" '
        f'font-family="{SANS}" font-size="13.5">{esc(line)}</text>'
        for idx, line in enumerate(subtitles[:2])
    ]

    chip_svg: list[str] = []
    cx = 0
    for chip in chips[:4]:
        label = str(chip["label"])
        dot = color_of(p, chip.get("accent"), "cyan")
        w = chip_width(chip)
        chip_svg.append(
            f'      <rect x="{cx}" y="0" width="{w}" height="24" rx="12" '
            f'fill="{p["chip"]}" stroke="{p["border"]}"/>\n'
            f'      <circle cx="{cx + 14}" cy="12" r="3.5" fill="{dot}"/>\n'
            f'      <text x="{cx + 25}" y="16" fill="{p["fg"]}" font-family="{SANS}" '
            f'font-size="11.5" font-weight="500">{esc(label)}</text>'
        )
        cx += w + 10

    schematic_svg = ""
    if schematic:
        s_title = esc(schematic.get("title", "ARCHITECTURE"))
        left = schematic.get("left", {"title": "INPUT", "sub": "parsed"})
        center = schematic.get("center", {"title": "CORE", "sub1": "policy", "sub2": "gate"})
        right = schematic.get("right", {"title": "OUT", "sub": "verified"})
        status = esc(schematic.get("status", "status: nominal"))
        status_color = color_of(p, schematic.get("status_accent"), "teal")
        status_pulse = bool(schematic.get("status_pulse"))
        status_ring_svg = ""
        if status_pulse:
            mark_defs += (
                "    <style>\n"
                "      @keyframes mfStatusRing { 0%, 100% { transform: scale(1); opacity: 0.55; } 50% { transform: scale(2.0); opacity: 0; } }\n"
                "      .mf-status-ring { transform-box: fill-box; transform-origin: center; animation: mfStatusRing 3.8s ease-out infinite; }\n"
                "      @media (prefers-reduced-motion: reduce) { .mf-status-ring { animation: none !important; opacity: 0 !important; } }\n"
                "    </style>\n"
            )
            status_ring_svg = (
                f'      <circle class="mf-status-ring" cx="30" cy="133" r="3.2" fill="none" stroke="{status_color}" stroke-width="1.2"/>\n'
            )
        schematic_svg = f"""
    <g transform="translate(528, {schematic_y})">
      <rect x="0" y="0" width="296" height="162" rx="12" fill="{p['card']}" fill-opacity="0.92" stroke="{p['border']}"/>
      <text x="16" y="24" fill="{p['dim']}" font-family="{MONO}" font-size="10" letter-spacing="1.2">{s_title}</text>
      <line x1="16" y1="34" x2="280" y2="34" stroke="{p['border']}" stroke-width="1"/>

      <rect x="16" y="54" width="76" height="44" rx="8" fill="{p['subcard']}" stroke="{p['border_light']}"/>
      <text x="54" y="73" text-anchor="middle" fill="{p['cyan']}" font-family="{MONO}" font-size="10.5" font-weight="600">{esc(left.get('title', ''))}</text>
      <text x="54" y="88" text-anchor="middle" fill="{p['muted']}" font-family="{SANS}" font-size="10">{esc(left.get('sub', ''))}</text>

      <line x1="92" y1="76" x2="112" y2="76" stroke="{p['cyan']}" stroke-width="1.5"/>
      <polygon points="112,72 119,76 112,80" fill="{p['cyan']}"/>

      <rect x="120" y="46" width="80" height="60" rx="8" fill="{p['subcard']}" stroke="url(#spec)" stroke-width="1.5"/>
      <text x="160" y="70" text-anchor="middle" fill="{p['fg']}" font-family="{MONO}" font-size="10.5" font-weight="700">{esc(center.get('title', ''))}</text>
      <text x="160" y="85" text-anchor="middle" fill="{p['blue']}" font-family="{SANS}" font-size="10">{esc(center.get('sub1', ''))}</text>
      <text x="160" y="97" text-anchor="middle" fill="{p['violet']}" font-family="{SANS}" font-size="10">{esc(center.get('sub2', ''))}</text>

      <line x1="200" y1="76" x2="218" y2="76" stroke="{p['violet']}" stroke-width="1.5"/>
      <polygon points="218,72 225,76 218,80" fill="{p['violet']}"/>

      <rect x="226" y="54" width="54" height="44" rx="8" fill="{p['subcard']}" stroke="{p['border_light']}"/>
      <text x="253" y="73" text-anchor="middle" fill="{p['teal']}" font-family="{MONO}" font-size="10" font-weight="600">{esc(right.get('title', ''))}</text>
      <text x="253" y="88" text-anchor="middle" fill="{p['muted']}" font-family="{SANS}" font-size="10">{esc(right.get('sub', ''))}</text>

      <rect x="16" y="120" width="264" height="26" rx="6" fill="{p['bg']}" stroke="{p['border']}"/>
{status_ring_svg}      <circle cx="30" cy="133" r="3" fill="{status_color}"/>
      <text x="41" y="137" fill="{p['muted']}" font-family="{MONO}" font-size="10">{status}</text>
    </g>"""

    dots_layer = (
        f'    <rect x="490" y="0" width="370" height="{height}" fill="url(#dots)"/>\n'
        if schematic
        else ""
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" fill="none">
  <defs>
    <linearGradient id="spec" x1="0" y1="0" x2="860" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{p['cyan']}"/>
      <stop offset="50%" stop-color="{p['blue']}"/>
      <stop offset="100%" stop-color="{p['violet']}"/>
    </linearGradient>
    <radialGradient id="glow" cx="82%" cy="35%" r="50%">
      <stop offset="0%" stop-color="{p['blue']}" stop-opacity="0.20"/>
      <stop offset="55%" stop-color="{p['violet']}" stop-opacity="0.07"/>
      <stop offset="100%" stop-color="{p['bg']}" stop-opacity="0"/>
    </radialGradient>
{mark_defs}    <pattern id="dots" width="20" height="20" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="{p['border']}" fill-opacity="0.45"/>
    </pattern>
    <clipPath id="heroClip">
      <rect width="860" height="{height}" rx="14"/>
    </clipPath>
  </defs>

  <g clip-path="url(#heroClip)">
    <rect width="860" height="{height}" fill="{p['bg']}"/>
    <rect width="860" height="{height}" fill="url(#glow)"/>
{dots_layer}    <rect x="0" y="0" width="860" height="3" fill="url(#spec)"/>

{header_svg}
{chr(10).join(headline_svg)}
{chr(10).join(subtitle_svg)}

    <g transform="translate(36, {chips_y})">
{chr(10).join(chip_svg)}
    </g>{schematic_svg}
  </g>
  <rect x="0.5" y="0.5" width="859" height="{height - 1}" rx="14" stroke="{p['border']}"/>
</svg>
"""


def render_nav_pill(item: dict[str, Any], p: dict[str, str]) -> str:
    label = str(item["label"])
    dot = color_of(p, item.get("accent"), "cyan")
    w = nav_pill_width(item)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="28" viewBox="0 0 {w} 28" fill="none">
  <rect x="0.5" y="0.5" width="{w - 1}" height="27" rx="8" fill="{p['card']}" stroke="{p['border']}"/>
  <circle cx="15" cy="14" r="3.5" fill="{dot}"/>
  <text x="26" y="18" fill="{p['fg']}" font-family="{SANS}" font-size="12" font-weight="500">{esc(label)}</text>
</svg>
"""


def render_feature(
    feature: dict[str, Any],
    p: dict[str, str],
    auto_wrap: bool = False,
) -> str:
    eyebrow = esc(feature.get("eyebrow", ""))
    cta_raw = str(feature.get("cta", "OPEN ↗"))
    cta = esc(cta_raw)
    title = esc(feature.get("title", ""))
    lead = esc(feature.get("lead", ""))
    lead_emphasis = esc(feature.get("lead_emphasis", ""))
    feat_wrap = bool(feature.get("auto_wrap", auto_wrap))
    pillars: list[dict[str, Any]] = feature.get("pillars", [])[:4]
    if not pillars:
        raise ValueError("feature block requires 1 to 4 pillars")

    n = len(pillars)
    gap = 12
    total_w = 804
    card_w = (total_w - gap * (n - 1)) // n
    inner_w = card_w - 28
    default_accents = ["cyan", "coral", "blue", "violet"]

    pillar_blocks: list[str] = []
    for idx, pillar in enumerate(pillars):
        x = 28 + idx * (card_w + gap)
        accent = color_of(p, pillar.get("accent"), default_accents[idx % len(default_accents)])
        p_label = esc(pillar.get("label", f"0{idx + 1}"))
        p_lines = resolve_lines(
            pillar.get("lines", []),
            inner_w,
            3,
            12.0,
            family="sans",
            auto_wrap=feat_wrap,
        )
        lines_svg = "\n".join(
            f'      <text x="14" y="{47 + li * 16}" fill="{p["muted"]}" '
            f'font-family="{SANS}" font-size="12">{esc(line)}</text>'
            for li, line in enumerate(p_lines)
        )
        pillar_blocks.append(
            f"""    <g transform="translate({x}, 128)">
      <rect width="{card_w}" height="94" rx="10" fill="{p['subcard']}" stroke="{p['border']}"/>
      <rect x="1" y="1" width="{card_w - 2}" height="3" rx="1.5" fill="{accent}"/>
      <text x="14" y="25" fill="{accent}" font-family="{MONO}" font-size="10" font-weight="600">{p_label}</text>
{lines_svg}
    </g>"""
        )

    cta_w = feature_cta_width(cta_raw)
    cta_x = 832 - cta_w
    cta_cx = cta_x + cta_w // 2

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="244" viewBox="0 0 860 244" fill="none">
  <defs>
    <linearGradient id="leftBar" x1="0" y1="0" x2="0" y2="244" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{p['cyan']}"/>
      <stop offset="50%" stop-color="{p['blue']}"/>
      <stop offset="100%" stop-color="{p['violet']}"/>
    </linearGradient>
    <clipPath id="featureClip">
      <rect width="860" height="244" rx="14"/>
    </clipPath>
  </defs>

  <g clip-path="url(#featureClip)">
    <rect width="860" height="244" fill="{p['card']}"/>
    <rect x="0" y="0" width="4" height="244" fill="url(#leftBar)"/>

    <text x="28" y="34" fill="{p['cyan']}" font-family="{MONO}" font-size="10.5" font-weight="600" letter-spacing="1.4">{eyebrow}</text>

    <rect x="{cta_x}" y="16" width="{cta_w}" height="26" rx="13" fill="{p['subcard']}" stroke="{p['border_light']}"/>
    <text x="{cta_cx}" y="33" text-anchor="middle" fill="{p['cyan']}" font-family="{MONO}" font-size="10.5" font-weight="600">{cta}</text>

    <text x="28" y="66" fill="{p['fg']}" font-family="{SERIF}" font-size="20.5" font-weight="700">{title}</text>
    <text x="28" y="92" fill="{p['muted']}" font-family="{SANS}" font-size="13">{lead}</text>
    <text x="28" y="110" fill="{p['fg']}" font-family="{SANS}" font-size="13" font-weight="500">{lead_emphasis}</text>

{chr(10).join(pillar_blocks)}
  </g>
  <rect x="0.5" y="0.5" width="859" height="243" rx="14" stroke="{p['border']}"/>
</svg>
"""


def render_card(
    card: dict[str, Any],
    p: dict[str, str],
    auto_wrap: bool = False,
) -> str:
    accent = color_of(p, card.get("accent"), "cyan")
    eyebrow = esc(card.get("eyebrow", ""))
    title = esc(card.get("title", ""))
    card_wrap = bool(card.get("auto_wrap", auto_wrap))
    lines = resolve_lines(
        card.get("lines", []),
        378,
        2,
        12.5,
        family="sans",
        auto_wrap=card_wrap,
    )
    footer = esc(card.get("footer", ""))

    body_svg = "\n".join(
        f'  <text x="22" y="{80 + idx * 18}" fill="{p["muted"]}" '
        f'font-family="{SANS}" font-size="12.5">{esc(line)}</text>'
        for idx, line in enumerate(lines)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="422" height="158" viewBox="0 0 422 158" fill="none">
  <rect x="0.5" y="0.5" width="421" height="157" rx="12" fill="{p['card']}" stroke="{p['border']}"/>
  <circle cx="27" cy="26" r="4" fill="{accent}"/>
  <text x="39" y="30" fill="{accent}" font-family="{MONO}" font-size="10" font-weight="600" letter-spacing="1.2">{eyebrow}</text>
  <text x="398" y="31" text-anchor="end" fill="{p['dim']}" font-family="{MONO}" font-size="13">↗</text>

  <text x="22" y="57" fill="{p['fg']}" font-family="{SERIF}" font-size="19" font-weight="700">{title}</text>
{body_svg}

  <line x1="22" y1="126" x2="400" y2="126" stroke="{p['border']}" stroke-width="1"/>
  <text x="22" y="144" fill="{p['dim']}" font-family="{MONO}" font-size="10.5">{footer}</text>
</svg>
"""

