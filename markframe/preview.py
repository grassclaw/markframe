"""Live-reloading GitHub-styled local preview server and standalone HTML exporter."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from markframe.components.callout import derive_callout_alt, render_callout_native
from markframe.components.code import derive_code_alt, render_code_native
from markframe.components.diagram import (
    derive_diagram_alt,
    render_diagram_native,
    resolve_diagram_variant,
    validate_diagram_preference,
)
from markframe.components.elist import derive_list_alt, render_list_native, resolve_list_anchor
from markframe.components.prose import derive_prose_alt, render_prose_native, resolve_prose_anchor
from markframe.components.section import (
    derive_section_alt,
    render_section_native,
    resolve_section_anchor,
    resolve_section_level,
)
from markframe.components.stats import derive_stats_alt, render_stats_native
from markframe.components.table import derive_table_alt, render_table_native
from markframe.metrics import (
    BLOCK_ANY_MARKER_RE,
    BLOCK_ID_RE,
    FOOTER_MARKER_RE,
    TOP_MARKER_RE,
    _opt_str,
    derive_hero_alt,
    esc,
    github_heading_slug,
    is_safe_url,
    slugify,
)
from markframe.native import (
    render_cards_native,
    render_feature_native,
    render_hero_native,
    render_nav_native,
)
from markframe.palettes import load_spec, load_spec_with_deps, resolve_palette
from markframe.registry import resolve_variant
from markframe.splicer import (
    ATTRIBUTION_LINE,
    _has_light_mode,
    _light_svg_name,
    _scan_markdown_markers,
    render_bundle,
    resolve_attribution_mode,
)
from markframe.validate import validate_layout, validate_svg

def _spec_watch_paths(spec_path: Path, readme_path: Path | None = None) -> list[Path]:
    paths: list[Path] = [spec_path.resolve()]
    try:
        spec, deps = load_spec_with_deps(spec_path)
        paths = list(deps)
        hero = spec.get("hero")
        if isinstance(hero, dict) and isinstance(hero.get("mark"), dict):
            for key in ("svg_file", "light_svg_file"):
                svg_file = hero["mark"].get(key)
                if svg_file:
                    p = Path(str(svg_file))
                    if not p.is_absolute():
                        p = (spec_path.resolve().parent / p).resolve()
                    paths.append(p)
    except (ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError, OSError):
        pass
    if readme_path is not None:
        paths.append(readme_path.resolve())
    return paths


def _watch_fingerprint(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted({str(x) for x in paths}):
        path = Path(p)
        try:
            st = path.stat()
            h.update(f"{p}:{st.st_mtime_ns}:{st.st_size}\n".encode("utf-8"))
        except OSError:
            h.update(f"{p}:missing\n".encode("utf-8"))
    return h.hexdigest()[:16]


def _render_preview_footer_line(line: str) -> str:
    """Safely render a single Markdown footer line to escaped HTML for preview."""
    stripped = line.strip()
    is_sub = False
    m_sub = re.fullmatch(r"<sub>(.*)</sub>", stripped, flags=re.IGNORECASE | re.DOTALL)
    if m_sub:
        is_sub = True
        stripped = m_sub.group(1)

    escaped = esc(stripped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)

    def _safe_md_link(match: re.Match[str]) -> str:
        label_html = match.group(1)
        raw_url = match.group(2).replace("&amp;", "&").replace("&quot;", '"')
        if not is_safe_url(raw_url):
            return label_html
        return f'<a href="{esc(raw_url)}">{label_html}</a>'

    escaped = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _safe_md_link, escaped)
    if is_sub:
        return f"<sub>{escaped}</sub>"
    return escaped


def _render_preview_bold_and_links(text: str) -> str:
    """Safely render Markdown links and **bold** without corrupting href attributes."""
    link_re = re.compile(r"\[((?:\\.|[^\]\\])+)\]\(([^)\s]+)\)")
    sentinel = "\x00MFLINK"
    while sentinel in text:
        sentinel += "_"
    links: list[str] = []

    def _decode_cell_entities(seg: str) -> str:
        return (
            seg.replace("&#92;", "\\")
            .replace("&#124;", "|")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
        )

    def _stash_link(match: re.Match[str]) -> str:
        raw_label = _decode_cell_entities(re.sub(r"\\([\\\[\]])", r"\1", match.group(1)))
        label_html = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", esc(raw_label))
        raw_url = match.group(2)
        idx = len(links)
        if is_safe_url(raw_url):
            links.append(f'<a href="{esc(raw_url)}">{label_html}</a>')
        else:
            links.append(label_html)
        return f"{sentinel}{idx}\x00"

    work = link_re.sub(_stash_link, text)
    escaped = esc(_decode_cell_entities(work))
    bolded = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    if not links:
        return bolded
    token_re = re.compile(re.escape(sentinel) + r"(\d+)\x00")
    return token_re.sub(lambda m: links[int(m.group(1))], bolded)


def _render_preview_inline_md(text: str) -> str:
    """Safely render inline Markdown (CommonMark code spans, **bold**, [label](url)) to HTML."""
    runs = [(m.start(), m.end() - m.start()) for m in re.finditer(r"`+", text)]
    spans: list[tuple[int, int, int]] = []
    idx = 0
    while idx < len(runs):
        start_pos, run_len = runs[idx]
        close_idx = idx + 1
        while close_idx < len(runs) and runs[close_idx][1] != run_len:
            close_idx += 1
        if close_idx < len(runs):
            end_pos = runs[close_idx][0] + runs[close_idx][1]
            spans.append((start_pos, end_pos, run_len))
            idx = close_idx + 1
        else:
            idx += 1

    if not spans:
        return _render_preview_bold_and_links(text)

    sentinel = "\x00MFCODE"
    while sentinel in text:
        sentinel += "_"
    codes: list[str] = []
    parts: list[str] = []
    cursor = 0
    for start_pos, end_pos, run_len in spans:
        if start_pos > cursor:
            parts.append(text[cursor:start_pos])
        inner = text[start_pos + run_len : end_pos - run_len]
        if len(inner) >= 2 and inner.startswith(" ") and inner.endswith(" ") and inner.strip():
            inner = inner[1:-1]
        c_idx = len(codes)
        codes.append(f"<code>{esc(inner)}</code>")
        parts.append(f"{sentinel}{c_idx}\x00")
        cursor = end_pos
    if cursor < len(text):
        parts.append(text[cursor:])

    rendered = _render_preview_bold_and_links("".join(parts))
    token_re = re.compile(re.escape(sentinel) + r"(\d+)\x00")
    return token_re.sub(lambda m: codes[int(m.group(1))], rendered)


def _split_gfm_row(line: str) -> list[str]:
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    cells: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(inner)
    while i < n:
        if inner[i] == "\\" and i + 1 < n and inner[i + 1] == "|":
            buf.append("|")
            i += 2
        elif inner[i] == "|":
            cells.append("".join(buf).strip())
            buf = []
            i += 1
        else:
            buf.append(inner[i])
            i += 1
    cells.append("".join(buf).strip())
    return cells


def _render_preview_native_md(md_text: str) -> str:
    """Safely render native GFM component output into GitHub-styled preview HTML."""
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if not stripped:
            i += 1
            continue
        m_fence = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", raw)
        if m_fence and not (m_fence.group(1)[0] == "`" and "`" in m_fence.group(2)):
            fence_char = m_fence.group(1)[0]
            fence_len = len(m_fence.group(1))
            lang = m_fence.group(2).strip()
            code_lines: list[str] = []
            i += 1
            close_re = re.compile(r"^ {0,3}" + re.escape(fence_char) + r"{" + str(fence_len) + r",}[ \t]*$")
            while i < len(lines) and not close_re.fullmatch(lines[i]):
                code_lines.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1
            lang_badge = f'<div class="mf-code-lang">{esc(lang)}</div>' if lang else ""
            out.append(f'<div class="mf-code-wrap">{lang_badge}<pre><code>{esc(chr(10).join(code_lines))}</code></pre></div>')
            continue
        m_anchor = re.fullmatch(r'<a id="([a-z0-9][a-z0-9_-]*)"></a>', stripped)
        if m_anchor:
            out.append(f'<a id="{m_anchor.group(1)}"></a>')
            i += 1
            continue
        m_sub = re.fullmatch(r"<sub>(.*)</sub>", stripped, flags=re.IGNORECASE)
        if m_sub:
            sub_inner = m_sub.group(1).replace("&lt;", "<").replace("&gt;", ">")
            out.append(f"<p><sub>{_render_preview_inline_md(sub_inner)}</sub></p>")
            i += 1
            continue
        m_hdr = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", stripped)
        if m_hdr:
            lvl = len(m_hdr.group(1))
            slug = github_heading_slug(m_hdr.group(2))
            id_attr = f' id="{esc(slug)}"' if slug else ""
            out.append(f"<h{lvl}{id_attr}>{_render_preview_inline_md(m_hdr.group(2))}</h{lvl}>")
            i += 1
            continue
        if re.fullmatch(r"(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,}", stripped):
            out.append("<hr/>")
            i += 1
            continue
        if stripped.startswith(">"):
            q_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip()[1:].lstrip())
                i += 1
            alert_kind = ""
            if q_lines:
                m_alert = re.fullmatch(r"\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]", q_lines[0], flags=re.IGNORECASE)
                if m_alert:
                    alert_kind = m_alert.group(1).lower()
                    q_lines = q_lines[1:]
            body_html = "".join(f"<p>{_render_preview_inline_md(ql)}</p>" for ql in q_lines if ql)
            if alert_kind:
                out.append(
                    f'<div class="mf-alert mf-alert-{alert_kind}">'
                    f'<div class="mf-alert-title">{esc(alert_kind.upper())}</div>{body_html}</div>'
                )
            else:
                out.append(f"<blockquote>{body_html}</blockquote>")
            continue
        if (
            stripped.startswith("|")
            and i + 1 < len(lines)
            and "-" in lines[i + 1]
            and re.fullmatch(r"\|?[\s:\-|]+\|?", lines[i + 1].strip())
        ):
            hdr_cells = _split_gfm_row(lines[i])
            sep_cells = _split_gfm_row(lines[i + 1])
            aligns: list[str] = []
            for sc in sep_cells:
                s = sc.strip()
                if s.startswith(":") and s.endswith(":"):
                    aligns.append("center")
                elif s.endswith(":"):
                    aligns.append("right")
                else:
                    aligns.append("left")
            i += 2
            body_rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                body_rows.append(_split_gfm_row(lines[i]))
                i += 1
            th_html = "".join(
                f'<th style="text-align:{aligns[ci] if ci < len(aligns) else "left"}">{_render_preview_inline_md(hc)}</th>'
                for ci, hc in enumerate(hdr_cells)
            )
            tr_html_list: list[str] = []
            for rcells in body_rows:
                tds = "".join(
                    f'<td style="text-align:{aligns[ci] if ci < len(aligns) else "left"}">{_render_preview_inline_md(c)}</td>'
                    for ci, c in enumerate(rcells)
                )
                tr_html_list.append(f"<tr>{tds}</tr>")
            out.append(f'<table><thead><tr>{th_html}</tr></thead><tbody>{"".join(tr_html_list)}</tbody></table>')
            continue
        if stripped.startswith("- ") or stripped.startswith("* "):
            items: list[str] = []
            while i < len(lines) and (lines[i].strip().startswith("- ") or lines[i].strip().startswith("* ")):
                items.append(f"<li>{_render_preview_inline_md(lines[i].strip()[2:])}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_txt = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{_render_preview_inline_md(item_txt)}</li>")
                i += 1
            out.append(f"<ol>{''.join(items)}</ol>")
            continue
        out.append(f"<p>{_render_preview_inline_md(stripped)}</p>")
        i += 1
    return "\n".join(out)


def _render_preview_parts(
    spec: dict[str, Any],
    svgs: dict[str, str],
    standalone: bool,
    version_token: str,
) -> tuple[str, dict[str, str], str]:
    """Build sanitized HTML parts: (top_html, named_block_html_map, footer_html)."""
    has_light = _has_light_mode(spec)

    def asset_uri(fname: str) -> str | None:
        if fname not in svgs:
            return None
        if standalone:
            b64 = base64.b64encode(svgs[fname].encode("utf-8")).decode("ascii")
            return f"data:image/svg+xml;base64,{b64}"
        return f"/assets/{esc(fname)}?v={esc(version_token)}"

    def preview_img(fname: str, alt: str, width: str | None = None) -> str:
        dark_uri = asset_uri(fname)
        if dark_uri is None:
            return f'<span class="mf-missing">[blocked invalid SVG: {esc(fname)}]</span>'
        w_attr = f' width="{width}"' if width else ""
        img = f'<img src="{dark_uri}"{w_attr} alt="{esc(alt)}"/>'
        if not has_light:
            return img
        light_uri = asset_uri(_light_svg_name(fname))
        if light_uri is None:
            return img
        return (
            "<picture>"
            f'<source data-mf-theme="dark" media="(prefers-color-scheme: dark)" srcset="{dark_uri}"/>'
            f'<source data-mf-theme="light" media="(prefers-color-scheme: light)" srcset="{light_uri}"/>'
            f"{img}"
            "</picture>"
        )

    def wrap_link(html_inner: str, url: Any) -> str:
        if url and is_safe_url(str(url)):
            return f'<a href="{esc(str(url))}">{html_inner}</a>'
        return html_inner

    def preview_table(table: dict[str, Any], fname: str) -> str:
        if resolve_variant("table", table) == "native":
            return _render_preview_native_md(render_table_native(table))
        img = preview_img(fname, derive_table_alt(table), width="100%")
        html = f'<p align="center">\n  {wrap_link(img, table.get("url"))}\n</p>'
        if table.get("copy_fallback"):
            fallback_html = _render_preview_native_md(render_table_native(table))
            html += f"\n<details><summary>Copy as Markdown</summary>{fallback_html}</details>"
        return html

    try:
        diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))
    except ValueError:
        diagram_pref = None

    def preview_diagram(diag: dict[str, Any], fname: str) -> str:
        effective = resolve_diagram_variant(diag, preference=diagram_pref)
        if effective == "native":
            return _render_preview_native_md(render_diagram_native(diag))
        img = preview_img(fname, derive_diagram_alt(diag), width="100%")
        html = f'<p align="center">\n  {wrap_link(img, diag.get("url"))}\n</p>'
        if diag.get("interactive"):
            shape_hint = "layers" if effective == "layers" else "nodes"
            fallback_html = _render_preview_native_md(
                render_diagram_native(diag, include_caption=False, shape_hint=shape_hint)
            )
            html += f"\n<details><summary>Interactive diagram (Mermaid)</summary>{fallback_html}</details>"
        return html

    def preview_code(code: dict[str, Any], fname: str) -> str:
        variant = resolve_variant("code", code)
        if variant == "native":
            return _render_preview_native_md(render_code_native(code))
        img = preview_img(fname, derive_code_alt(code), width="100%")
        html = f'<p align="center">\n  {wrap_link(img, code.get("url"))}\n</p>'
        if code.get("copy_fallback"):
            if variant == "terminal":
                fallback_html = _render_preview_native_md(render_code_native(code, commands_only=True))
                summary = "Copy runnable commands"
            else:
                fallback_html = _render_preview_native_md(render_code_native(code))
                summary = "Copy code"
            html += f"\n<details><summary>{summary}</summary>{fallback_html}</details>"
        return html

    def preview_section(sec: dict[str, Any], fname: str) -> str:
        variant = resolve_variant("section", sec)
        if variant == "native":
            return _render_preview_native_md(render_section_native(sec))
        if variant == "inline":
            lvl = resolve_section_level(sec)
            sec_anchor = resolve_section_anchor(sec)
            title = str(sec.get("title") or "Section").strip()
            slug = sec_anchor or github_heading_slug(title)
            id_attr = f' id="{esc(slug)}"' if slug else ""
            parts: list[str] = []
            eb = str(sec.get("eyebrow") or "").strip()
            meta = str(sec.get("meta") or "").strip()
            kicker_parts = [f"<strong>{esc(eb.upper())}</strong>" if eb else "", esc(meta) if meta else ""]
            kicker_line = " &nbsp;·&nbsp; ".join(pt for pt in kicker_parts if pt)
            if kicker_line:
                parts.append(f"<p><sub>{kicker_line}</sub></p>")
            badge = preview_img(fname, "")
            title_html = wrap_link(esc(title), sec.get("url"))
            parts.append(f'<h{lvl}{id_attr} class="mf-inline-hdr">{badge} {title_html}</h{lvl}>')
            raw_lead = sec.get("lead")
            if isinstance(raw_lead, str) and raw_lead.strip():
                parts.append(f"<p>{esc(raw_lead.strip())}</p>")
            elif isinstance(raw_lead, list):
                joined = " ".join(str(x).strip() for x in raw_lead if str(x).strip())
                if joined:
                    parts.append(f"<p>{esc(joined)}</p>")
            return "\n".join(parts)
        img = preview_img(fname, derive_section_alt(sec), width="100%")
        sec_anchor = resolve_section_anchor(sec)
        prefix_anchor = f'<a id="{sec_anchor}"></a>\n' if sec_anchor else ""
        return f'{prefix_anchor}<p align="center">\n  {wrap_link(img, sec.get("url"))}\n</p>'

    def preview_prose(prose: dict[str, Any], fname: str) -> str:
        if resolve_variant("prose", prose) == "native":
            return _render_preview_native_md(render_prose_native(prose))
        img = preview_img(fname, derive_prose_alt(prose), width="100%")
        anchor = resolve_prose_anchor(prose)
        prefix_anchor = f'<a id="{anchor}"></a>\n' if anchor else ""
        html = f'{prefix_anchor}<p align="center">\n  {wrap_link(img, prose.get("url"))}\n</p>'
        if prose.get("copy_fallback"):
            fallback_html = _render_preview_native_md(render_prose_native(prose, include_anchor=False))
            html += f"\n<details><summary>Copy text</summary>{fallback_html}</details>"
        return html

    def preview_list(elist: dict[str, Any], fname: str) -> str:
        if resolve_variant("list", elist) == "native":
            return _render_preview_native_md(render_list_native(elist))
        img = preview_img(fname, derive_list_alt(elist), width="100%")
        anchor = resolve_list_anchor(elist)
        prefix_anchor = f'<a id="{anchor}"></a>\n' if anchor else ""
        html = f'{prefix_anchor}<p align="center">\n  {wrap_link(img, elist.get("url"))}\n</p>'
        if elist.get("copy_fallback"):
            fallback_html = _render_preview_native_md(render_list_native(elist, include_anchor=False))
            html += f"\n<details><summary>Copy list</summary>{fallback_html}</details>"
        return html

    def preview_cards(cards_list: list[Any], block_prefix: str = "", variant: str = "boxed") -> str:
        valid_cards = [c for c in cards_list if isinstance(c, dict)]
        if variant == "native":
            return _render_preview_native_md(render_cards_native(valid_cards))
        rows: list[str] = []
        for idx in range(0, len(valid_cards), 2):
            pair = valid_cards[idx : idx + 2]
            cells = []
            for card in pair:
                slug = slugify(card.get("slug") or str(card.get("title", "card")))
                fname = f"card-{block_prefix}{slug}.svg"
                alt = str(card.get("alt") or card.get("title", "Card"))
                cells.append("  " + wrap_link(preview_img(fname, alt, width="48.8%"), card.get("url")))
            rows.append("&nbsp;\n".join(cells))
        return '<p align="center">\n' + "\n  <br/>\n".join(rows) + "\n</p>"

    sections: list[str] = []
    if "hero" in spec and isinstance(spec["hero"], dict):
        hero = spec["hero"]
        if resolve_variant("hero", hero) == "native":
            sections.append(_render_preview_native_md(render_hero_native(hero)))
        else:
            img = preview_img("hero.svg", derive_hero_alt(hero), width="100%")
            sections.append(f'<p align="center">\n  {wrap_link(img, hero.get("url"))}\n</p>')

    nav_items = spec.get("nav", [])
    nav_variant = resolve_variant("nav", None, explicit=spec.get("nav_variant"))
    if isinstance(nav_items, list) and nav_items:
        if nav_variant == "native":
            sections.append(f'<p align="center">{_render_preview_inline_md(render_nav_native(nav_items))}</p>')
        else:
            pills = []
            for item in nav_items:
                if not isinstance(item, dict) or not str(item.get("label", "")).strip():
                    continue
                fname = f"nav-{slugify(item.get('slug') or str(item['label']))}.svg"
                pills.append("  " + wrap_link(preview_img(fname, str(item["label"])), item.get("url")))
            if pills:
                sections.append('<p align="center">\n' + "&nbsp;\n".join(pills) + "\n</p>")

    if "stats" in spec and isinstance(spec["stats"], dict):
        stats = spec["stats"]
        if resolve_variant("stats", stats) == "native":
            sections.append(_render_preview_native_md(render_stats_native(stats)))
        else:
            img = preview_img("stats.svg", derive_stats_alt(stats), width="100%")
            sections.append(f'<p align="center">\n  {wrap_link(img, stats.get("url"))}\n</p>')

    if "feature" in spec and isinstance(spec["feature"], dict):
        feat = spec["feature"]
        if resolve_variant("feature", feat) == "native":
            sections.append(_render_preview_native_md(render_feature_native(feat)))
        else:
            alt = str(feat.get("alt") or feat.get("title", "Featured work"))
            img = preview_img("feature.svg", alt, width="100%")
            sections.append(f'<p align="center">\n  {wrap_link(img, feat.get("url"))}\n</p>')

    if "diagram" in spec and isinstance(spec["diagram"], dict):
        sections.append(preview_diagram(spec["diagram"], "diagram.svg"))

    if "callout" in spec and isinstance(spec["callout"], dict):
        callout = spec["callout"]
        if resolve_variant("callout", callout) == "native":
            sections.append(_render_preview_native_md(render_callout_native(callout)))
        else:
            img = preview_img("callout.svg", derive_callout_alt(callout), width="100%")
            sections.append(f'<p align="center">\n  {wrap_link(img, callout.get("url"))}\n</p>')

    if "table" in spec and isinstance(spec["table"], dict):
        sections.append(preview_table(spec["table"], "table.svg"))

    if "code" in spec and isinstance(spec["code"], dict):
        sections.append(preview_code(spec["code"], "code.svg"))

    if "prose" in spec and isinstance(spec["prose"], dict):
        sections.append(preview_prose(spec["prose"], "prose.svg"))

    if "list" in spec and isinstance(spec["list"], dict):
        sections.append(preview_list(spec["list"], "list.svg"))

    sec_items = spec.get("sections", [])
    if isinstance(sec_items, list):
        for sec in sec_items:
            if not isinstance(sec, dict):
                continue
            slug_raw = sec.get("slug")
            slug_src = slug_raw if (isinstance(slug_raw, str) and slug_raw.strip()) else (_opt_str(sec.get("title")) or "section")
            fname = f"section-{slugify(slug_src)}.svg"
            sections.append(preview_section(sec, fname))

    cards = spec.get("cards", [])
    cards_variant = resolve_variant("cards", None, explicit=spec.get("cards_variant"))
    if isinstance(cards, list) and cards:
        sections.append(preview_cards(cards, variant=cards_variant))

    try:
        attr_mode = resolve_attribution_mode(spec)
    except ValueError:
        attr_mode = "none"

    top_footer_lines: list[str] = [str(line) for line in (spec.get("footer_lines") or [])]
    if attr_mode == "top":
        top_footer_lines.append(ATTRIBUTION_LINE)

    if top_footer_lines:
        rendered_footer = "\n".join(f"<p>{_render_preview_footer_line(line)}</p>" for line in top_footer_lines)
        sections.append(f'<hr/>\n<div align="center">\n{rendered_footer}\n</div>')
    elif spec.get("divider", False):
        sections.append("<hr/>")

    top_html = "\n\n".join(sections)

    block_html_map: dict[str, str] = {}
    blocks = spec.get("blocks")
    if isinstance(blocks, dict) and blocks:
        for bid, block in blocks.items():
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            b_html = ""
            if btype == "stats":
                if resolve_variant("stats", block) == "native":
                    b_html = _render_preview_native_md(render_stats_native(block))
                else:
                    img = preview_img(f"stats-{bid}.svg", derive_stats_alt(block), width="100%")
                    b_html = f'<p align="center">\n  {wrap_link(img, block.get("url"))}\n</p>'
            elif btype == "section":
                b_html = preview_section(block, f"section-{bid}.svg")
            elif btype == "diagram":
                b_html = preview_diagram(block, f"diagram-{bid}.svg")
            elif btype == "callout":
                if resolve_variant("callout", block) == "native":
                    b_html = _render_preview_native_md(render_callout_native(block))
                else:
                    img = preview_img(f"callout-{bid}.svg", derive_callout_alt(block), width="100%")
                    b_html = f'<p align="center">\n  {wrap_link(img, block.get("url"))}\n</p>'
            elif btype == "table":
                b_html = preview_table(block, f"table-{bid}.svg")
            elif btype == "code":
                b_html = preview_code(block, f"code-{bid}.svg")
            elif btype == "prose":
                b_html = preview_prose(block, f"prose-{bid}.svg")
            elif btype == "list":
                b_html = preview_list(block, f"list-{bid}.svg")
            elif btype == "feature":
                if resolve_variant("feature", block) == "native":
                    b_html = _render_preview_native_md(render_feature_native(block))
                else:
                    alt = str(block.get("alt") or block.get("title", "Featured work"))
                    img = preview_img(f"feature-{bid}.svg", alt, width="100%")
                    b_html = f'<p align="center">\n  {wrap_link(img, block.get("url"))}\n</p>'
            elif btype == "cards" and isinstance(block.get("cards"), list):
                bvar = resolve_variant("cards", block)
                b_html = preview_cards(block["cards"], block_prefix=f"{bid}-", variant=bvar)
            if b_html:
                block_html_map[str(bid)] = b_html

    footer_html = ""
    if attr_mode == "footer":
        footer_html = f'<hr/>\n<div align="center">\n<p>{_render_preview_footer_line(ATTRIBUTION_LINE)}</p>\n</div>'

    return top_html, block_html_map, footer_html


def _render_preview_body(
    spec: dict[str, Any],
    svgs: dict[str, str],
    standalone: bool,
    version_token: str,
) -> str:
    """Build sanitized HTML preview sections directly from validated SVGs and spec."""
    top_html, block_html_map, footer_html = _render_preview_parts(
        spec, svgs, standalone=standalone, version_token=version_token
    )
    parts: list[str] = []
    if top_html:
        parts.append(top_html)
    if block_html_map:
        parts.append('<div class="mf-blocks-hdr">Named mid-README blocks</div>')
        for bid, b_html in block_html_map.items():
            parts.append(f'<div class="mf-slot-tag">&lt;!-- markframe:block:{esc(bid)} --&gt;</div>')
            parts.append(b_html)
    if footer_html:
        parts.append(footer_html)
    return "\n\n".join(parts)


def _collect_preview_spans(
    readme_text: str,
    top_html: str,
    block_html_map: dict[str, str],
    footer_html: str,
) -> tuple[list[tuple[int, int, str]], bool, bool]:
    """Locate Markframe marker regions in README text outside code blocks/spans."""
    spans: list[tuple[int, int, str]] = []
    has_top = False
    has_footer = False

    top_markers = _scan_markdown_markers(readme_text, TOP_MARKER_RE)
    if len(top_markers) == 2 and top_markers[0][2] == "start" and top_markers[1][2] == "end":
        spans.append((top_markers[0][0], top_markers[1][1], top_html))
        has_top = True

    footer_markers = _scan_markdown_markers(readme_text, FOOTER_MARKER_RE)
    if len(footer_markers) == 2 and footer_markers[0][2] == "start" and footer_markers[1][2] == "end":
        spans.append((footer_markers[0][0], footer_markers[1][1], footer_html))
        has_footer = True

    block_markers = _scan_markdown_markers(readme_text, BLOCK_ANY_MARKER_RE)
    open_bid: str | None = None
    open_start = 0
    for start, end, token, _ in block_markers:
        if token.endswith(":start"):
            bid = token[:-6]
            if BLOCK_ID_RE.fullmatch(bid) and open_bid is None:
                open_bid = bid
                open_start = start
        elif token.endswith(":end"):
            bid = token[:-4]
            if open_bid == bid:
                repl = block_html_map.get(bid) or f'<span class="mf-missing">[unknown block: {esc(bid)}]</span>'
                spans.append((open_start, end, repl))
                open_bid = None
        else:
            bid = token
            if BLOCK_ID_RE.fullmatch(bid) and open_bid is None:
                repl = block_html_map.get(bid) or f'<span class="mf-missing">[unknown block: {esc(bid)}]</span>'
                spans.append((start, end, repl))

    spans.sort(key=lambda item: item[0])
    non_overlapping: list[tuple[int, int, str]] = []
    last_end = 0
    for start, end, html in spans:
        if start >= last_end:
            non_overlapping.append((start, end, html))
            last_end = end
    return non_overlapping, has_top, has_footer


def _render_preview_readme(
    readme_text: str,
    spec: dict[str, Any],
    svgs: dict[str, str],
    standalone: bool,
    version_token: str,
) -> str:
    """Weave sanitized Markdown prose from README.md around live Markframe SVG modules."""
    top_html, block_html_map, footer_html = _render_preview_parts(
        spec, svgs, standalone=standalone, version_token=version_token
    )
    spans, has_top, has_footer = _collect_preview_spans(
        readme_text, top_html, block_html_map, footer_html
    )
    out: list[str] = []
    if not has_top and top_html:
        out.append(top_html)
    cursor = 0
    for start, end, replacement_html in spans:
        prose_chunk = readme_text[cursor:start]
        if prose_chunk.strip():
            out.append(_render_preview_native_md(prose_chunk))
        if replacement_html:
            out.append(replacement_html)
        cursor = end
    tail = readme_text[cursor:]
    if tail.strip():
        out.append(_render_preview_native_md(tail))
    if not has_footer and footer_html:
        out.append(footer_html)
    return "\n\n".join(out)


def build_preview_html(
    spec_path: Path,
    standalone: bool = False,
    version_token: str = "0",
    readme_path: Path | None = None,
) -> tuple[str, dict[str, str]]:
    """Build a GitHub-styled HTML preview page and validated in-memory SVG map."""
    safe_svgs: dict[str, str] = {}
    diagnostics: list[str] = []
    body_html = ""
    title_label = f"{spec_path.name} + {readme_path.name}" if readme_path is not None else spec_path.name
    has_light = False

    try:
        spec = load_spec(spec_path)
        diagnostics = validate_layout(spec)
        raw_svgs, _ = render_bundle(
            spec,
            asset_prefix="/assets",
            check=False,
            base_dir=spec_path.resolve().parent,
        )
        has_light = _has_light_mode(spec)
        for fname, svg_text in raw_svgs.items():
            try:
                validate_svg(svg_text, fname)
                safe_svgs[fname] = svg_text
            except ValueError as exc:
                diagnostics.append(str(exc))

        if readme_path is not None:
            if not readme_path.is_file():
                diagnostics.append(f"README file not found: {readme_path}")
                body_html = _render_preview_body(spec, safe_svgs, standalone=standalone, version_token=version_token)
            else:
                readme_text = readme_path.read_text(encoding="utf-8")
                body_html = _render_preview_readme(
                    readme_text, spec, safe_svgs, standalone=standalone, version_token=version_token
                )
        else:
            body_html = _render_preview_body(spec, safe_svgs, standalone=standalone, version_token=version_token)
    except (ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError, OSError) as exc:
        diagnostics.append(f"{type(exc).__name__}: {exc}")

    if diagnostics:
        items = "".join(f"<li>{esc(err)}</li>" for err in diagnostics)
        diag_html = f'<div class="mf-diag mf-diag-err"><strong>Layout / Validation Issues ({len(diagnostics)})</strong><ul>{items}</ul></div>'
    else:
        diag_html = f'<div class="mf-diag mf-diag-ok"><strong>All checks passing</strong> &middot; {len(safe_svgs)} SVG module(s) &middot; GitHub-safe XML &amp; pixel bounds verified</div>'

    safe_ver_json = json.dumps(version_token).replace("<", "\\u003c")
    poll_script = (
        ""
        if standalone
        else f"""<script>
let currentVersion = {safe_ver_json};
setInterval(async () => {{
  try {{
    const res = await fetch('/api/version', {{ cache: 'no-store' }});
    if (!res.ok) return;
    const data = await res.json();
    if (data.version && data.version !== currentVersion) location.reload();
  }} catch (_) {{}}
}}, 600);
</script>"""
    )

    light_badge = ' <span style="color:var(--muted)">(dark + light)</span>' if has_light else ""
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>markframe preview -- {esc(title_label)}</title>
<style>
  :root {{ --canvas: #0d1117; --chrome: #161b22; --line: #30363d; --ink: #e6edf3; --muted: #8b949e; }}
  body[data-theme="dimmed"] {{ --canvas: #22272e; --chrome: #2d333b; --line: #444c56; --ink: #adbac7; --muted: #768390; }}
  body[data-theme="light"] {{ --canvas: #ffffff; --chrome: #f6f8fa; --line: #d0d7de; --ink: #1f2328; --muted: #656d76; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--canvas); color: var(--ink); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
  .mf-bar {{ position: sticky; top: 0; z-index: 10; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; padding: 10px 16px; background: var(--chrome); border-bottom: 1px solid var(--line); font-size: 12px; }}
  .mf-group {{ display: flex; gap: 6px; align-items: center; }}
  .mf-bar button {{ background: transparent; color: var(--ink); border: 1px solid var(--line); border-radius: 6px; padding: 4px 10px; cursor: pointer; font-size: 12px; }}
  .mf-bar button.active {{ border-color: #58a6ff; color: #58a6ff; }}
  .mf-wrap {{ margin: 24px auto; padding: 0 16px 48px; max-width: 928px; transition: max-width 0.15s ease; }}
  .mf-wrap[data-width="640"] {{ max-width: 672px; }}
  .mf-wrap[data-width="390"] {{ max-width: 422px; }}
  .markdown-body {{ border: 1px solid var(--line); border-radius: 8px; padding: 24px 32px; background: var(--canvas); }}
  .markdown-body p {{ margin: 0 0 16px; }}
  .markdown-body img {{ max-width: 100%; height: auto; vertical-align: middle; }}
  .markdown-body hr {{ border: 0; border-top: 1px solid var(--line); margin: 20px 0; }}
  .markdown-body a {{ color: #58a6ff; text-decoration: none; }}
  .markdown-body h1, .markdown-body h2, .markdown-body h3 {{ margin: 18px 0 10px; line-height: 1.3; }}
  .markdown-body h1 img, .markdown-body h2 img, .markdown-body h3 img {{ vertical-align: -3px; margin-right: 6px; }}
  .markdown-body h1 {{ font-size: 1.75em; padding-bottom: 6px; border-bottom: 1px solid var(--line); }}
  .markdown-body h2 {{ font-size: 1.35em; padding-bottom: 5px; border-bottom: 1px solid var(--line); }}
  .markdown-body table {{ width: 100%; border-collapse: collapse; margin: 12px 0 16px; font-size: 13.5px; }}
  .markdown-body th, .markdown-body td {{ border: 1px solid var(--line); padding: 6px 12px; }}
  .markdown-body tbody tr:nth-child(2n) {{ background: var(--chrome); }}
  .markdown-body code {{ background: var(--chrome); padding: 2px 5px; border-radius: 4px; font-size: 86%; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
  .markdown-body pre {{ background: var(--chrome); border: 1px solid var(--line); border-radius: 6px; padding: 12px 14px; overflow-x: auto; margin: 0 0 14px; }}
  .markdown-body pre code {{ background: transparent; padding: 0; font-size: 12.5px; }}
  .mf-code-lang {{ font-size: 10.5px; color: var(--muted); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; margin-bottom: 4px; text-transform: uppercase; }}
  .mf-alert {{ border-left: 3.5px solid #58a6ff; padding: 8px 14px; margin: 12px 0 16px; background: var(--chrome); border-radius: 0 6px 6px 0; }}
  .mf-alert-tip {{ border-left-color: #3fb950; }}
  .mf-alert-important {{ border-left-color: #a371f7; }}
  .mf-alert-warning {{ border-left-color: #d29922; }}
  .mf-alert-caution {{ border-left-color: #f85149; }}
  .mf-alert-title {{ font-size: 11.5px; font-weight: 700; letter-spacing: 0.06em; margin-bottom: 4px; }}
  .markdown-body details {{ margin: 8px 0 16px; border: 1px solid var(--line); border-radius: 6px; padding: 8px 12px; overflow-x: auto; }}
  .markdown-body summary {{ cursor: pointer; font-size: 12.5px; color: var(--muted); }}
  .mf-missing {{ display: inline-block; padding: 8px 12px; border: 1px dashed #f85149; border-radius: 6px; color: #f85149; font-size: 12px; }}
  .mf-blocks-hdr {{ margin: 24px 0 10px; padding-top: 16px; border-top: 1px dashed var(--line); color: var(--muted); font-size: 11px; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; }}
  .mf-slot-tag {{ margin: 12px 0 6px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11px; color: var(--muted); }}
  .mf-diag {{ margin-bottom: 16px; padding: 10px 14px; border-radius: 8px; font-size: 12.5px; line-height: 1.45; }}
  .mf-diag-ok {{ background: rgba(63, 185, 80, 0.12); border: 1px solid rgba(63, 185, 80, 0.45); }}
  .mf-diag-err {{ background: rgba(248, 81, 73, 0.14); border: 1px solid rgba(248, 81, 73, 0.55); }}
  .mf-diag ul {{ margin: 6px 0 0; padding-left: 18px; }}
</style>
</head>
<body data-theme="dark">
  <div class="mf-bar">
    <div class="mf-group"><strong>markframe</strong> <span style="color:var(--muted)">{esc(title_label)}</span>{light_badge}</div>
    <div class="mf-group">
      <button class="active" data-set-width="896">Desktop 896px</button>
      <button data-set-width="640">Split 640px</button>
      <button data-set-width="390">Mobile 390px</button>
    </div>
    <div class="mf-group">
      <button class="active" data-set-theme="dark">GitHub Dark</button>
      <button data-set-theme="dimmed">Dimmed</button>
      <button data-set-theme="light">Light</button>
    </div>
  </div>
  <div class="mf-wrap" id="mfWrap" data-width="896">
    {diag_html}
    <article class="markdown-body">
{body_html}
    </article>
  </div>
<script>
function applyWidth(w) {{
  document.querySelectorAll('[data-set-width]').forEach((b) => {{
    b.classList.toggle('active', b.dataset.setWidth === w);
  }});
  document.getElementById('mfWrap').setAttribute('data-width', w);
  try {{ sessionStorage.setItem('mfWidth', w); }} catch (_) {{}}
}}
function applyTheme(mode) {{
  document.querySelectorAll('[data-set-theme]').forEach((b) => {{
    b.classList.toggle('active', b.dataset.setTheme === mode);
  }});
  document.body.setAttribute('data-theme', mode);
  document.querySelectorAll('picture').forEach((pic) => {{
    pic.querySelectorAll('source').forEach((src) => {{
      const theme = src.dataset.mfTheme;
      if (theme === 'light') src.setAttribute('media', mode === 'light' ? 'all' : 'not all');
      else if (theme === 'dark') src.setAttribute('media', mode === 'light' ? 'not all' : 'all');
    }});
  }});
  try {{ sessionStorage.setItem('mfTheme', mode); }} catch (_) {{}}
}}
document.querySelectorAll('[data-set-width]').forEach((btn) => {{
  btn.addEventListener('click', () => applyWidth(btn.dataset.setWidth));
}});
document.querySelectorAll('[data-set-theme]').forEach((btn) => {{
  btn.addEventListener('click', () => applyTheme(btn.dataset.setTheme));
}});
let initialWidth = '896';
let initialTheme = 'dark';
try {{
  initialWidth = sessionStorage.getItem('mfWidth') || initialWidth;
  initialTheme = sessionStorage.getItem('mfTheme') || initialTheme;
}} catch (_) {{}}
applyWidth(initialWidth);
applyTheme(initialTheme);
</script>
{poll_script}
</body>
</html>
"""
    return page, safe_svgs


def handle_preview_request(
    spec_path: Path,
    raw_path: str,
    cache: dict[str, Any],
    cache_lock: threading.Lock,
    readme_path: Path | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """Handle a preview HTTP GET request cleanly (testable without sockets)."""
    parsed = urlparse(raw_path)
    version = _watch_fingerprint(_spec_watch_paths(spec_path, readme_path=readme_path))
    if parsed.path == "/api/version":
        payload = json.dumps({"version": version}).encode("utf-8")
        return 200, {"Content-Type": "application/json", "Cache-Control": "no-store"}, payload

    with cache_lock:
        if cache.get("version") != version:
            html_doc, svgs = build_preview_html(
                spec_path,
                standalone=False,
                version_token=version,
                readme_path=readme_path,
            )
            cache["version"] = version
            cache["html"] = html_doc
            cache["svgs"] = svgs
        html_doc = cache["html"]
        svgs = cache["svgs"]

    if parsed.path == "/":
        return (
            200,
            {
                "Content-Type": "text/html; charset=utf-8",
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
            html_doc.encode("utf-8"),
        )

    if parsed.path.startswith("/assets/"):
        fname = parsed.path[len("/assets/") :]
        if fname in svgs:
            return (
                200,
                {
                    "Content-Type": "image/svg+xml; charset=utf-8",
                    "Content-Security-Policy": "sandbox",
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "no-store",
                },
                svgs[fname].encode("utf-8"),
            )

    return 404, {"Content-Type": "text/plain; charset=utf-8"}, b"not found"


def create_preview_server(
    spec_path: Path,
    host: str = "127.0.0.1",
    port: int = 4173,
    readme_path: Path | None = None,
) -> ThreadingHTTPServer:
    """Create a cached, sandboxed loopback HTTP preview server for a spec."""
    cache: dict[str, Any] = {"version": None, "html": "", "svgs": {}}
    cache_lock = threading.Lock()

    class PreviewServer(ThreadingHTTPServer):
        allow_reuse_address = True

    class PreviewHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *log_args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            status, headers, payload = handle_preview_request(
                spec_path, self.path, cache, cache_lock, readme_path=readme_path
            )
            self.send_response(status)
            for key, val in headers.items():
                self.send_header(key, val)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return PreviewServer((host, port), PreviewHandler)

