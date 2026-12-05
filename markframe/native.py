"""Pure GitHub-Flavored Markdown ('native' variant) renderers for every markframe component.

Zero SVGs are emitted when a component selects variant='native'. Output stays
clean, copyable, searchable, and idiomatic on GitHub Markdown.
"""

from __future__ import annotations

import re
from typing import Any


def _flatten_single_line(text: Any) -> str:
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text)).strip()


def _safe_md_url(url: Any) -> str:
    """Sanitize a URL for safe placement inside Markdown [label](url) syntax."""
    raw = _flatten_single_line(url)
    if not raw:
        return ""
    return (
        raw.replace(" ", "%20")
        .replace("(", "%28")
        .replace(")", "%29")
        .replace("|", "%7C")
        .replace("<", "%3C")
        .replace(">", "%3E")
    )


def _escape_md_label(text: str) -> str:
    return text.replace("[", "\\[").replace("]", "\\]")


def _escape_sub_text(text: str) -> str:
    return _flatten_single_line(text).replace("<", "&lt;").replace(">", "&gt;")


def _md_code_span(text: str) -> str:
    """Wrap text in a CommonMark §6.1 backtick code span safe for embedded backticks."""
    clean = _flatten_single_line(text)
    runs = [len(m.group(0)) for m in re.finditer(r"`+", clean)]
    fence = "`" * (max(runs, default=0) + 1)
    if clean.startswith("`") or clean.endswith("`") or (clean.startswith(" ") and clean.endswith(" ") and clean.strip()):
        return f"{fence} {clean} {fence}"
    return f"{fence}{clean}{fence}"


def _md_table_code_span(text: Any) -> str:
    """Wrap text in a CommonMark §6.1 backtick code span safe inside GFM §4.10 table cells."""
    clean = _flatten_single_line(text).replace("|", "\\|")
    return _md_code_span(clean)


def _clean_md_cell(text: Any) -> str:
    # Escape pipes as HTML entities for non-code GFM cells; encode preceding '\' as '&#92;'
    # so '\&' never suppresses HTML entity decoding on literal backslashes before '|'.
    clean = _flatten_single_line(text)
    clean = re.sub(r"(\\+)\|", lambda m: "&#92;" * len(m.group(1)) + "&#124;", clean)
    return clean.replace("|", "&#124;")


def _md_link(label: str, url: Any) -> str:
    clean_label = _flatten_single_line(label)
    safe_url = _safe_md_url(url)
    if safe_url and clean_label:
        return f"[{_escape_md_label(clean_label)}]({safe_url})"
    return clean_label


def _flatten_lines(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, str):
        return _flatten_single_line(raw)
    if isinstance(raw, (list, tuple)):
        return " ".join(_flatten_single_line(x) for x in raw if _flatten_single_line(x))
    return _flatten_single_line(raw)


def render_hero_native(hero: dict[str, Any]) -> str:
    wordmark = _flatten_single_line(hero.get("wordmark"))
    headline = _flatten_lines(hero.get("headline"))
    eyebrow = _escape_sub_text(hero.get("eyebrow"))
    subtitle = _flatten_lines(hero.get("subtitle"))
    chips = [c for c in (hero.get("chips") or []) if isinstance(c, dict) and _flatten_single_line(c.get("label"))]

    heading = wordmark or headline or "Project"
    lines: list[str] = [f"# {_md_link(heading, hero.get('url'))}"]
    if wordmark and headline:
        lines.append(f"**{headline}**")
    if eyebrow:
        lines.append(f"<sub>{eyebrow}</sub>")
    if subtitle:
        lines.append(subtitle)
    if chips:
        chip_text = " · ".join(_md_code_span(str(c["label"])) for c in chips)
        lines.append(chip_text)
    return "\n\n".join(lines)


def render_nav_native(nav_items: list[dict[str, Any]]) -> str:
    links = [
        _md_link(str(item.get("label") or ""), item.get("url"))
        for item in nav_items
        if isinstance(item, dict) and _flatten_single_line(item.get("label"))
    ]
    if not links:
        return ""
    return " · ".join(links)


def render_stats_native(stats: dict[str, Any]) -> str:
    items = [it for it in (stats.get("items") or []) if isinstance(it, dict)]
    if not items:
        return ""
    headers = [_clean_md_cell(it.get("label")) for it in items]
    seps = [":---" for _ in items]
    cells: list[str] = []
    for it in items:
        val = _clean_md_cell(it.get("value"))
        detail = _clean_md_cell(it.get("detail"))
        cells.append(f"**{val}** ({detail})" if detail else f"**{val}**")
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(seps) + " |",
        "| " + " | ".join(cells) + " |",
    ]
    eyebrow = _escape_sub_text(stats.get("eyebrow"))
    if eyebrow:
        lines.insert(0, f"<sub>{_md_link(eyebrow, stats.get('url'))}</sub>\n")
    return "\n".join(lines)


def render_section_native(section: dict[str, Any]) -> str:
    idx = _flatten_single_line(section.get("index"))
    title = _flatten_single_line(section.get("title"))
    eyebrow = _escape_sub_text(section.get("eyebrow"))
    meta = _escape_sub_text(section.get("meta"))
    heading_text = f"{idx} · {title}" if idx else title
    out = [f"## {_md_link(heading_text, section.get('url'))}"]
    sub_parts = [p for p in (eyebrow, meta) if p]
    if sub_parts:
        out.append(f"<sub>{' · '.join(sub_parts)}</sub>")
    return "\n\n".join(out)


def _mermaid_label(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).replace("`", "'").replace('"', "'").replace("|", "/").strip()


def render_diagram_native(diagram: dict[str, Any]) -> str:
    nodes = [n for n in (diagram.get("nodes") or []) if isinstance(n, dict)]
    if not nodes:
        return ""
    lines = ["```mermaid", "flowchart LR"]
    for idx, node in enumerate(nodes):
        nid = f"N{idx}"
        title = _mermaid_label(node.get("title"))
        sub1 = _mermaid_label(node.get("sub1"))
        sub2 = _mermaid_label(node.get("sub2"))
        sub = _mermaid_label(node.get("sub"))
        parts = [title]
        if sub1 or sub2:
            parts.extend(p for p in (sub1, sub2) if p)
        elif sub:
            parts.append(sub)
        label = "<br/>".join(parts)
        lines.append(f'  {nid}["{label}"]')
    for idx in range(len(nodes) - 1):
        edge = _mermaid_label(nodes[idx].get("arrow_label"))
        if edge:
            lines.append(f"  N{idx} -->|{edge}| N{idx + 1}")
        else:
            lines.append(f"  N{idx} --> N{idx + 1}")
    lines.append("```")

    caption_parts = [
        p
        for p in (
            _escape_sub_text(diagram.get("title")),
            _escape_sub_text(diagram.get("caption")),
            _escape_sub_text(diagram.get("status")),
        )
        if p
    ]
    if caption_parts:
        lines.append("")
        lines.append(f"<sub>{_md_link(' · '.join(caption_parts), diagram.get('url'))}</sub>")
    return "\n".join(lines)


def render_callout_native(callout: dict[str, Any]) -> str:
    kind = _flatten_single_line(callout.get("kind") or "note").upper()
    if kind not in ("NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION"):
        kind = "NOTE"
    title = _flatten_single_line(callout.get("title"))
    body = _flatten_lines(callout.get("lines"))
    cta = _flatten_single_line(callout.get("cta"))
    safe_url = _safe_md_url(callout.get("url"))

    out = [f"> [!{kind}]"]
    if title:
        out.append(f"> **{_md_link(title, safe_url if not cta else None)}**")
    if body:
        out.append(f"> {body}")
    if cta and safe_url:
        out.append(f"> [{_escape_md_label(cta)}]({safe_url})")
    return "\n".join(out)


def render_feature_native(feature: dict[str, Any]) -> str:
    title = _flatten_single_line(feature.get("title"))
    lead = _flatten_single_line(feature.get("lead"))
    lead_em = _flatten_single_line(feature.get("lead_emphasis"))
    pillars = [p for p in (feature.get("pillars") or []) if isinstance(p, dict)]

    out: list[str] = []
    if title:
        out.append(f"### {_md_link(title, feature.get('url'))}")
    lead_parts = [p for p in (lead, f"**{lead_em}**" if lead_em else "") if p]
    if lead_parts:
        out.append(" ".join(lead_parts))
    if pillars:
        bullets = []
        for idx, pillar in enumerate(pillars):
            label = _flatten_single_line(pillar.get("label") or f"0{idx + 1}")
            body = _flatten_lines(pillar.get("lines"))
            bullets.append(f"- **{label}:** {body}" if body else f"- **{label}**")
        out.append("\n".join(bullets))
    return "\n\n".join(out)


def render_cards_native(cards: list[dict[str, Any]]) -> str:
    bullets: list[str] = []
    for card in cards:
        if not isinstance(card, dict):
            continue
        title = _flatten_single_line(card.get("title"))
        if not title:
            continue
        eyebrow = _flatten_single_line(card.get("eyebrow"))
        body = _flatten_lines(card.get("lines"))
        footer = _flatten_single_line(card.get("footer"))
        head = f"**{_md_link(title, card.get('url'))}**"
        prefix = f"{_md_code_span(eyebrow)} " if eyebrow else ""
        suffix = f" ({footer})" if footer else ""
        if body:
            bullets.append(f"- {prefix}{head} — {body}{suffix}")
        else:
            bullets.append(f"- {prefix}{head}{suffix}")
    return "\n".join(bullets)
