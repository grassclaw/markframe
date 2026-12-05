"""Pure GitHub-Flavored Markdown ('native' variant) renderers for every markframe component.

Zero SVGs are emitted when a component selects variant='native'. Output stays
clean, copyable, searchable, and idiomatic on GitHub Markdown.
"""

from __future__ import annotations

import re
from typing import Any


def _clean_md_cell(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("|", "\\|")).strip()


def _md_link(label: str, url: str | None) -> str:
    clean_label = label.strip()
    if url and str(url).strip():
        return f"[{clean_label}]({str(url).strip()})"
    return clean_label


def _flatten_lines(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, str):
        return " ".join(raw.split())
    if isinstance(raw, (list, tuple)):
        return " ".join(str(x).strip() for x in raw if str(x).strip())
    return str(raw).strip()


def render_hero_native(hero: dict[str, Any]) -> str:
    wordmark = str(hero.get("wordmark", "")).strip()
    headline = _flatten_lines(hero.get("headline"))
    eyebrow = str(hero.get("eyebrow", "")).strip()
    subtitle = _flatten_lines(hero.get("subtitle"))
    chips = [c for c in (hero.get("chips") or []) if isinstance(c, dict) and str(c.get("label", "")).strip()]

    heading = wordmark or headline or "Project"
    lines: list[str] = [f"# {_md_link(heading, hero.get('url'))}"]
    if wordmark and headline:
        lines.append(f"**{headline}**")
    if eyebrow:
        lines.append(f"<sub>{eyebrow}</sub>")
    if subtitle:
        lines.append(subtitle)
    if chips:
        chip_text = " · ".join(f"`{str(c['label']).strip()}`" for c in chips)
        lines.append(chip_text)
    return "\n\n".join(lines)


def render_nav_native(nav_items: list[dict[str, Any]]) -> str:
    links = [
        _md_link(str(item.get("label", "")).strip(), item.get("url"))
        for item in nav_items
        if isinstance(item, dict) and str(item.get("label", "")).strip()
    ]
    if not links:
        return ""
    return " · ".join(links)


def render_stats_native(stats: dict[str, Any]) -> str:
    items = [it for it in (stats.get("items") or []) if isinstance(it, dict)]
    if not items:
        return ""
    headers = [_clean_md_cell(str(it.get("label", ""))) for it in items]
    seps = [":---" for _ in items]
    cells: list[str] = []
    for it in items:
        val = _clean_md_cell(str(it.get("value", "")))
        detail = _clean_md_cell(str(it.get("detail", "")))
        cells.append(f"**{val}** ({detail})" if detail else f"**{val}**")
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(seps) + " |",
        "| " + " | ".join(cells) + " |",
    ]
    eyebrow = str(stats.get("eyebrow", "")).strip()
    if eyebrow:
        lines.insert(0, f"<sub>{_md_link(eyebrow, stats.get('url'))}</sub>\n")
    return "\n".join(lines)


def render_section_native(section: dict[str, Any]) -> str:
    idx = str(section.get("index", "")).strip()
    title = str(section.get("title", "")).strip()
    eyebrow = str(section.get("eyebrow", "")).strip()
    meta = str(section.get("meta", "")).strip()
    heading_text = f"{idx} · {title}" if idx else title
    out = [f"## {_md_link(heading_text, section.get('url'))}"]
    sub_parts = [p for p in (eyebrow, meta) if p]
    if sub_parts:
        out.append(f"<sub>{' · '.join(sub_parts)}</sub>")
    return "\n\n".join(out)


def _mermaid_label(text: str) -> str:
    return text.replace("`", "'").replace('"', "'").replace("|", "/").replace("\n", " ").strip()


def render_diagram_native(diagram: dict[str, Any]) -> str:
    nodes = [n for n in (diagram.get("nodes") or []) if isinstance(n, dict)]
    if not nodes:
        return ""
    lines = ["```mermaid", "flowchart LR"]
    for idx, node in enumerate(nodes):
        nid = f"N{idx}"
        title = _mermaid_label(str(node.get("title", "")))
        sub1 = _mermaid_label(str(node.get("sub1", "")))
        sub2 = _mermaid_label(str(node.get("sub2", "")))
        sub = _mermaid_label(str(node.get("sub", "")))
        parts = [title]
        if sub1 or sub2:
            parts.extend(p for p in (sub1, sub2) if p)
        elif sub:
            parts.append(sub)
        label = "<br/>".join(parts)
        lines.append(f'  {nid}["{label}"]')
    for idx in range(len(nodes) - 1):
        edge = _mermaid_label(str(nodes[idx].get("arrow_label", "")))
        if edge:
            lines.append(f"  N{idx} -->|{edge}| N{idx + 1}")
        else:
            lines.append(f"  N{idx} --> N{idx + 1}")
    lines.append("```")

    caption_parts = [
        p
        for p in (
            str(diagram.get("title", "")).strip(),
            str(diagram.get("caption", "")).strip(),
            str(diagram.get("status", "")).strip(),
        )
        if p
    ]
    if caption_parts:
        lines.append("")
        lines.append(f"<sub>{_md_link(' · '.join(caption_parts), diagram.get('url'))}</sub>")
    return "\n".join(lines)


def render_callout_native(callout: dict[str, Any]) -> str:
    kind = str(callout.get("kind", "note")).strip().upper()
    if kind not in ("NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION"):
        kind = "NOTE"
    title = str(callout.get("title", "")).strip()
    body = _flatten_lines(callout.get("lines"))
    cta = str(callout.get("cta", "")).strip()
    url = callout.get("url")

    out = [f"> [!{kind}]"]
    if title:
        out.append(f"> **{_md_link(title, url if not cta else None)}**")
    if body:
        out.append(f"> {body}")
    if cta and url:
        out.append(f"> [{cta}]({str(url).strip()})")
    return "\n".join(out)


def render_feature_native(feature: dict[str, Any]) -> str:
    title = str(feature.get("title", "")).strip()
    lead = str(feature.get("lead", "")).strip()
    lead_em = str(feature.get("lead_emphasis", "")).strip()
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
            label = str(pillar.get("label", f"0{idx + 1}")).strip()
            body = _flatten_lines(pillar.get("lines"))
            bullets.append(f"- **{label}:** {body}" if body else f"- **{label}**")
        out.append("\n".join(bullets))
    return "\n\n".join(out)


def render_cards_native(cards: list[dict[str, Any]]) -> str:
    bullets: list[str] = []
    for card in cards:
        if not isinstance(card, dict):
            continue
        title = str(card.get("title", "")).strip()
        if not title:
            continue
        eyebrow = str(card.get("eyebrow", "")).strip()
        body = _flatten_lines(card.get("lines"))
        footer = str(card.get("footer", "")).strip()
        head = f"**{_md_link(title, card.get('url'))}**"
        prefix = f"`{eyebrow}` " if eyebrow else ""
        suffix = f" ({footer})" if footer else ""
        if body:
            bullets.append(f"- {prefix}{head} — {body}{suffix}")
        else:
            bullets.append(f"- {prefix}{head}{suffix}")
    return "\n".join(bullets)
