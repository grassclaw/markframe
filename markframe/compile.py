"""Dual-mode Markdown compiler (`markframe compile <source.md> --mode hybrid|editorial`).

Write normal Markdown once in a source file (for example `README.src.md`) and
compile it deterministically into GitHub-safe dark + light SVG modules and a
rendered `README.md`:

- `hybrid` (default, for engineering & open-source repositories):
  Promotes headings (default `inline` real-Markdown heading + tiny dark/light
  SVG accent pill preserving GitHub's TOC and Cmd+F), GFM tables (`booktabs`),
  and GFM alerts (`callout`), plus explicit `<!-- markframe:prose -->`,
  `<!-- markframe:list -->`, `<!-- markframe:code -->`, and `<!-- markframe:block:<id> -->`
  opt-ins, while keeping normal prose, inline links, and copyable code fences
  as native GitHub Markdown.
- `editorial` (full visual mode, for profiles, org homepages, and showcases):
  Compiles headings (default `monograph` with HTML jump anchors), paragraphs,
  blockquotes, lists, tables, code fences, and alerts into unified dark/light
  SVG bands with styled inline code chips, bold/italic typography, automatic
  link extraction below `<img>` (or `--link-mode native` fallback), optional
  `<details>` copy drawers, and `<!-- markframe:raw -->` escape hatches.
"""

from __future__ import annotations

import copy
import html
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from markframe.components.boxed import (
    render_callout,
    render_code,
    render_list,
    render_prose,
    render_section,
    render_table,
)
from markframe.components.callout import CALLOUT_PRESETS, derive_callout_alt
from markframe.components.richtext import (
    parse_inline_spans,
    render_richtext_list_svg,
    render_richtext_paragraph_svg,
)
from markframe.metrics import (
    BLOCK_ID_RE,
    MONO,
    SANS,
    _strip_inline_code_spans,
    esc,
    extract_markdown_anchors,
    github_heading_slug,
    is_safe_url,
    measure_text_px,
    slugify,
)
from markframe.native import _escape_md_label, _escape_sub_text, _flatten_single_line, _safe_md_url
from markframe.palettes import (
    PALETTES,
    color_of,
    has_light_mode,
    resolve_palette,
    validate_spec_contrast,
)
from markframe.splicer import (
    _is_orphan_candidate,
    _light_svg_name,
    _protected_mark_paths,
    _render_bundle_full,
    _render_code_html,
    _render_fullwidth_html,
    _render_list_html,
    _render_prose_html,
    _render_section_html,
    _render_table_html,
    _write_if_changed,
    render_footer_block,
)
from markframe.surface import resolve_surface, validate_surface
from markframe.validate import validate_layout, validate_links, validate_svg, warn_mobile_readability

COMPILE_MODES = ("hybrid", "editorial")
COMPILE_LINK_MODES = ("extract", "native")
COMPILE_HEADING_VARIANTS = ("inline", "monograph", "split", "kicker", "ledger", "strip", "native")

_VALID_PRAGMA_VARIANTS: dict[str, frozenset[str]] = {
    "prose": frozenset({"editorial", "marginalia"}),
    "list": frozenset({"grid", "ruled"}),
    "code": frozenset({"listing", "terminal"}),
}

_PRAGMA_RAW_START_RE = re.compile(r"^<!--\s*markframe:raw:start\s*-->$")
_PRAGMA_RAW_END_RE = re.compile(r"^<!--\s*markframe:raw:end\s*-->$")
_PRAGMA_SINGLE_RE = re.compile(
    r"^<!--\s*markframe:(?:(raw)|(prose|list|code)(?::([a-z0-9-]+))?)\s*-->$"
)
_SPEC_BLOCK_SINGLE_RE = re.compile(r"^<!--\s*markframe:block:([^\s:>]+)\s*-->$")
_SPEC_BLOCK_START_RE = re.compile(r"^<!--\s*markframe:block:([^\s:>]+):start\s*-->$")
_SPEC_BLOCK_END_RE = re.compile(r"^<!--\s*markframe:block:([^\s:>]+):end\s*-->$")
_TOP_START_RE = re.compile(r"^<!--\s*markframe:start\s*-->$")
_TOP_END_RE = re.compile(r"^<!--\s*markframe:end\s*-->$")
_FOOTER_START_RE = re.compile(r"^<!--\s*markframe:footer:start\s*-->$")
_FOOTER_END_RE = re.compile(r"^<!--\s*markframe:footer:end\s*-->$")

_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_HR_RE = re.compile(r"^ {0,3}(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$")
_UL_RE = re.compile(r"^ {0,3}[-*+]\s+(.*)$")
_OL_RE = re.compile(r"^ {0,3}\d+[.)]\s+(.*)$")
_ALERT_HEAD_RE = re.compile(r"^ {0,3}>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$", re.IGNORECASE)
_IMAGE_ONLY_LINE_RE = re.compile(
    r"^\s*(?:!\[[^\]]*\]\([^)]+\)|\[!\[[^\]]*\]\([^)]+\)\]\([^)]+\))\s*$"
)
_HTML_BLOCK_OPEN_RE = re.compile(
    r"^ {0,3}<(details|p|div|table|picture|figure|section|header|footer|nav|img|a|hr|br|sub|sup|kbd)\b",
    re.IGNORECASE,
)
_INLINE_HTML_TAGS = frozenset({"a", "sub", "sup", "kbd"})
_VOID_HTML_TAGS = frozenset({"img", "hr", "br"})
_MD_LINK_RE = re.compile(
    r"(?<!!)\[((?:`[^`]*`|[^\[\]])+)\]\(((?:[^()\s]+|\([^()\s]*\))+)(?:\s+\"[^\"]*\")?\)"
)
_HTML_HREF_RE = re.compile(
    r"""<a\b[^>]*\bhref\s*=\s*(?:"([^"]*)"|'([^']*)')""",
    re.IGNORECASE,
)
_RAW_HTML_TAG_RE = re.compile(r"<[A-Za-z/!][^>]*>")

_SHELL_LANGS = frozenset({"sh", "bash", "zsh", "shell", "console", "shellsession"})
_ACCENT_CYCLE = ("cyan", "teal", "blue", "violet")

_TOP_LEVEL_SPEC_KEYS = frozenset(
    {
        "hero",
        "nav",
        "feature",
        "cards",
        "stats",
        "section",
        "sections",
        "diagram",
        "callout",
        "table",
        "code",
        "prose",
        "list",
        "footer_lines",
    }
)
_SECTION_ANCHOR_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def _is_same_file(a: Path, b: Path) -> bool:
    """Return True if a and b refer to the same file (handling symlinks, hardlinks, and case-insensitive FS)."""
    if a.resolve() == b.resolve():
        return True
    try:
        if a.exists() and b.exists() and a.samefile(b):
            return True
    except OSError:
        pass
    return False


def _strip_inline_md(text: str) -> str:
    """Convert inline Markdown to plain single-line display text (preserving code spans & snake_case)."""
    spans, _ = parse_inline_spans(text)
    return _flatten_single_line("".join(sp["text"] for sp in spans))


def _dedupe_links(links: list[tuple[str, str]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for lnk in links:
        if lnk not in seen:
            seen.add(lnk)
            out.append(lnk)
    return out


def _split_gfm_table_row(line: str) -> list[str]:
    """Split a GFM pipe table row respecting escaped pipes (even inside code spans per GFM §4.10)."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    # Strip trailing unescaped pipe (counting preceding backslashes).
    if s.endswith("|"):
        bs = 0
        pos = len(s) - 2
        while pos >= 0 and s[pos] == "\\":
            bs += 1
            pos -= 1
        if bs % 2 == 0:
            s = s[:-1]

    cells: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n and s[i + 1] == "|":
            # Count consecutive backslashes ending at i: odd -> escaped pipe, even -> literal backslashes + delimiter.
            j = i
            while j >= 0 and s[j] == "\\":
                j -= 1
            bs_count = i - j
            if bs_count % 2 == 1:
                buf.append("|")
                i += 2
                continue
        if ch == "|":
            cells.append("".join(buf).strip())
            buf.clear()
            i += 1
            continue
        buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def _parse_gfm_separator(line: str) -> list[str] | None:
    if "|" not in line:
        return None
    parts = _split_gfm_table_row(line)
    if len(parts) < 2:
        return None
    aligns: list[str] = []
    for cell in parts:
        c = cell.strip()
        if not re.match(r"^:?-{1,}:?$", c):
            return None
        if c.startswith(":") and c.endswith(":"):
            aligns.append("center")
        elif c.endswith(":"):
            aligns.append("right")
        else:
            aligns.append("left")
    return aligns


def _is_block_boundary(lines: list[str], idx: int) -> bool:
    """Return True if line idx begins a new block that terminates a paragraph or table."""
    raw = lines[idx]
    stripped = raw.strip()
    if not stripped:
        return True
    if (
        _PRAGMA_RAW_START_RE.match(stripped)
        or _PRAGMA_RAW_END_RE.match(stripped)
        or _PRAGMA_SINGLE_RE.match(stripped)
        or _SPEC_BLOCK_SINGLE_RE.match(stripped)
        or _SPEC_BLOCK_START_RE.match(stripped)
        or _SPEC_BLOCK_END_RE.match(stripped)
        or _TOP_START_RE.match(stripped)
        or _TOP_END_RE.match(stripped)
        or _FOOTER_START_RE.match(stripped)
        or _FOOTER_END_RE.match(stripped)
    ):
        return True
    if _HEADING_RE.match(raw) or _HR_RE.match(raw):
        return True
    m_f = _FENCE_OPEN_RE.match(raw)
    if m_f and not (m_f.group(1)[0] == "`" and "`" in m_f.group(2)):
        return True
    if raw.lstrip().startswith(">"):
        return True
    if _UL_RE.match(raw) or _OL_RE.match(raw):
        return True
    if _HTML_BLOCK_OPEN_RE.match(raw):
        return True
    if idx + 1 < len(lines) and "|" in raw and _parse_gfm_separator(lines[idx + 1]) is not None:
        return True
    return False


def _html_tag_depth_delta(line: str, tag: str) -> int:
    """Compute net open minus close count for an HTML tag on line, ignoring self-closing <tag .../>."""
    open_re = re.compile(rf"<{tag}(?:\s[^>]*)?>", re.IGNORECASE)
    close_re = re.compile(rf"</{tag}\s*>", re.IGNORECASE)
    opens = sum(1 for m in open_re.finditer(line) if not m.group(0).rstrip().endswith("/>"))
    closes = len(close_re.findall(line))
    return opens - closes


def parse_markdown_blocks(markdown_text: str) -> list[dict[str, Any]]:
    """Parse Markdown source into ordered block AST nodes with markframe pragmas."""
    lines = markdown_text.splitlines()
    n = len(lines)
    i = 0
    blocks: list[dict[str, Any]] = []
    pending_pragma: tuple[str, str | None] | None = None

    def _consume_pragma() -> tuple[str | None, str | None]:
        nonlocal pending_pragma
        if pending_pragma is None:
            return None, None
        res = pending_pragma
        pending_pragma = None
        return res

    while i < n:
        raw = lines[i]
        stripped = raw.strip()

        if not stripped:
            i += 1
            continue

        # Fail closed on orphan closing markframe markers.
        if _PRAGMA_RAW_END_RE.match(stripped):
            raise ValueError("unexpected <!-- markframe:raw:end --> without matching start")
        if _TOP_END_RE.match(stripped):
            raise ValueError("unexpected <!-- markframe:end --> without matching start")
        if _FOOTER_END_RE.match(stripped):
            raise ValueError("unexpected <!-- markframe:footer:end --> without matching start")
        m_orphan_blk_end = _SPEC_BLOCK_END_RE.match(stripped)
        if m_orphan_blk_end:
            raise ValueError(
                f"unexpected <!-- markframe:block:{m_orphan_blk_end.group(1)}:end --> without matching start"
            )

        # Multi-line raw passthrough region.
        if _PRAGMA_RAW_START_RE.match(stripped):
            _consume_pragma()
            i += 1
            buf: list[str] = []
            closed = False
            while i < n:
                if _PRAGMA_RAW_END_RE.match(lines[i].strip()):
                    closed = True
                    i += 1
                    break
                buf.append(lines[i])
                i += 1
            if not closed:
                raise ValueError("unclosed <!-- markframe:raw:start --> block in Markdown source")
            blocks.append({"kind": "raw", "text": "\n".join(buf)})
            continue

        # Single-block pragma attaching to the next block.
        m_pragma = _PRAGMA_SINGLE_RE.match(stripped)
        if m_pragma:
            if m_pragma.group(1) == "raw":
                pending_pragma = ("raw", None)
            else:
                pkind = m_pragma.group(2)
                pvar = m_pragma.group(3)
                if pvar is not None and pvar not in _VALID_PRAGMA_VARIANTS.get(pkind, frozenset()):
                    valid = ", ".join(sorted(_VALID_PRAGMA_VARIANTS.get(pkind, frozenset())))
                    raise ValueError(
                        f"unknown markframe:{pkind} variant {pvar!r}; expected one of: {valid}"
                    )
                pending_pragma = (pkind, pvar)
            i += 1
            continue

        # Existing markframe top or footer managed regions.
        if _TOP_START_RE.match(stripped):
            _consume_pragma()
            start_i = i
            i += 1
            closed = False
            while i < n:
                if _TOP_END_RE.match(lines[i].strip()):
                    closed = True
                    i += 1
                    break
                i += 1
            if not closed:
                raise ValueError("unclosed <!-- markframe:start --> marker in Markdown source")
            blocks.append({"kind": "marker_top", "raw": "\n".join(lines[start_i:i])})
            continue

        if _FOOTER_START_RE.match(stripped):
            _consume_pragma()
            start_i = i
            i += 1
            closed = False
            while i < n:
                if _FOOTER_END_RE.match(lines[i].strip()):
                    closed = True
                    i += 1
                    break
                i += 1
            if not closed:
                raise ValueError("unclosed <!-- markframe:footer:start --> marker in Markdown source")
            blocks.append({"kind": "marker_footer", "raw": "\n".join(lines[start_i:i])})
            continue

        # Named spec block markers (shorthand or paired start/end).
        m_blk_single = _SPEC_BLOCK_SINGLE_RE.match(stripped)
        if m_blk_single:
            _consume_pragma()
            blocks.append({"kind": "spec_block", "id": m_blk_single.group(1), "raw": raw})
            i += 1
            continue

        m_blk_start = _SPEC_BLOCK_START_RE.match(stripped)
        if m_blk_start:
            _consume_pragma()
            bid = m_blk_start.group(1)
            start_i = i
            i += 1
            closed = False
            while i < n:
                m_end = _SPEC_BLOCK_END_RE.match(lines[i].strip())
                if m_end and m_end.group(1) == bid:
                    closed = True
                    i += 1
                    break
                i += 1
            if not closed:
                raise ValueError(f"unclosed <!-- markframe:block:{bid}:start --> marker in Markdown source")
            blocks.append({"kind": "spec_block", "id": bid, "raw": "\n".join(lines[start_i:i])})
            continue

        # Standalone HTML comment passthrough (non-markframe); keep pending_pragma intact across comments.
        if stripped.startswith("<!--"):
            start_i = i
            if "-->" in stripped[4:]:
                i += 1
            else:
                i += 1
                while i < n and "-->" not in lines[i]:
                    i += 1
                if i < n:
                    i += 1
            blocks.append({"kind": "raw", "text": "\n".join(lines[start_i:i])})
            continue

        # Indented code block (CommonMark §4.4: 4 spaces or tab at block start -> verbatim raw passthrough).
        if raw.startswith("    ") or raw.startswith("\t"):
            _consume_pragma()
            start_i = i
            i += 1
            while i < n:
                if lines[i].startswith("    ") or lines[i].startswith("\t"):
                    i += 1
                    continue
                if not lines[i].strip():
                    # Include blank line only if another indented code line follows.
                    k = i + 1
                    while k < n and not lines[k].strip():
                        k += 1
                    if k < n and (lines[k].startswith("    ") or lines[k].startswith("\t")):
                        i = k
                        continue
                break
            blocks.append({"kind": "raw", "text": "\n".join(lines[start_i:i])})
            continue

        # Fenced code block.
        m_fence = _FENCE_OPEN_RE.match(raw)
        if m_fence and not (m_fence.group(1)[0] == "`" and "`" in m_fence.group(2)):
            pragma, pvar = _consume_pragma()
            fence_char = m_fence.group(1)[0]
            fence_len = len(m_fence.group(1))
            lang = m_fence.group(2).strip().split()[0] if m_fence.group(2).strip() else ""
            start_i = i
            i += 1
            code_lines: list[str] = []
            while i < n:
                m_close = re.match(r"^ {0,3}(`{3,}|~{3,})\s*$", lines[i])
                if m_close and m_close.group(1)[0] == fence_char and len(m_close.group(1)) >= fence_len:
                    i += 1
                    break
                code_lines.append(lines[i])
                i += 1
            blocks.append(
                {
                    "kind": "code",
                    "lang": lang,
                    "lines": code_lines,
                    "raw": "\n".join(lines[start_i:i]),
                    "pragma": pragma,
                    "pragma_variant": pvar,
                }
            )
            continue

        # ATX heading.
        m_h = _HEADING_RE.match(raw)
        if m_h:
            pragma, pvar = _consume_pragma()
            blocks.append(
                {
                    "kind": "heading",
                    "level": len(m_h.group(1)),
                    "text": m_h.group(2).strip(),
                    "raw": raw,
                    "pragma": pragma,
                    "pragma_variant": pvar,
                }
            )
            i += 1
            continue

        # Horizontal rule.
        if _HR_RE.match(raw):
            _consume_pragma()
            blocks.append({"kind": "hr", "raw": raw})
            i += 1
            continue

        # Raw HTML block passthrough (<details>, <p>, <table>, <div>, self-closing tags, etc.).
        m_html = _HTML_BLOCK_OPEN_RE.match(raw)
        if m_html:
            _consume_pragma()
            tag = m_html.group(1).lower()
            start_i = i
            depth = 0 if tag in _VOID_HTML_TAGS else _html_tag_depth_delta(raw, tag)
            i += 1
            while i < n and depth > 0:
                if tag in _INLINE_HTML_TAGS and not lines[i].strip():
                    break
                depth += _html_tag_depth_delta(lines[i], tag)
                i += 1
            blocks.append({"kind": "raw", "text": "\n".join(lines[start_i:i])})
            continue

        # GFM pipe table.
        if i + 1 < n and "|" in raw:
            aligns = _parse_gfm_separator(lines[i + 1])
            if aligns is not None:
                headers = _split_gfm_table_row(raw)
                if len(headers) == len(aligns):
                    pragma, pvar = _consume_pragma()
                    start_i = i
                    i += 2
                    rows: list[list[str]] = []
                    while i < n and lines[i].strip() and "|" in lines[i] and not _is_block_boundary(lines, i):
                        row_cells = _split_gfm_table_row(lines[i])
                        if len(row_cells) < len(headers):
                            row_cells.extend([""] * (len(headers) - len(row_cells)))
                        elif len(row_cells) > len(headers):
                            row_cells = row_cells[: len(headers)]
                        rows.append(row_cells)
                        i += 1
                    blocks.append(
                        {
                            "kind": "table",
                            "headers": headers,
                            "aligns": aligns,
                            "rows": rows,
                            "raw": "\n".join(lines[start_i:i]),
                            "pragma": pragma,
                            "pragma_variant": pvar,
                        }
                    )
                    continue

        # Blockquote / GFM Alert (> [!TIP], etc.).
        if raw.lstrip().startswith(">"):
            pragma, pvar = _consume_pragma()
            start_i = i
            q_lines: list[str] = []
            while i < n and lines[i].lstrip().startswith(">"):
                q_lines.append(lines[i])
                i += 1
            raw_block = "\n".join(lines[start_i:i])
            m_alert = _ALERT_HEAD_RE.match(q_lines[0])
            if m_alert:
                alert_kind = m_alert.group(1).lower()
                body_lines = [re.sub(r"^ {0,3}>\s?", "", ln).strip() for ln in q_lines[1:]]
                body_lines = [ln for ln in body_lines if ln]
                blocks.append(
                    {
                        "kind": "alert",
                        "alert_kind": alert_kind,
                        "lines": body_lines,
                        "raw": raw_block,
                        "pragma": pragma,
                        "pragma_variant": pvar,
                    }
                )
            else:
                body_text = " ".join(re.sub(r"^ {0,3}>\s?", "", ln).strip() for ln in q_lines).strip()
                blocks.append(
                    {
                        "kind": "quote",
                        "text": body_text,
                        "raw": raw_block,
                        "pragma": pragma,
                        "pragma_variant": pvar,
                    }
                )
            continue

        # Unordered or ordered list.
        m_ul = _UL_RE.match(raw)
        m_ol = _OL_RE.match(raw) if not m_ul else None
        if m_ul or m_ol:
            pragma, pvar = _consume_pragma()
            ordered = m_ol is not None
            item_re = _OL_RE if ordered else _UL_RE
            start_i = i
            items: list[str] = []
            cur_item = (m_ol or m_ul).group(1).strip()  # type: ignore[union-attr]
            i += 1
            while i < n:
                ln = lines[i]
                if not ln.strip():
                    if i + 1 < n and item_re.match(lines[i + 1]):
                        i += 1
                        continue
                    break
                m_next = item_re.match(ln)
                if m_next:
                    items.append(cur_item)
                    cur_item = m_next.group(1).strip()
                    i += 1
                    continue
                if ln.startswith(("  ", "\t")) and not _FENCE_OPEN_RE.match(ln.lstrip()):
                    cur_item = f"{cur_item} {ln.strip()}".strip()
                    i += 1
                    continue
                break
            items.append(cur_item)
            blocks.append(
                {
                    "kind": "list",
                    "ordered": ordered,
                    "items": items,
                    "raw": "\n".join(lines[start_i:i]),
                    "pragma": pragma,
                    "pragma_variant": pvar,
                }
            )
            continue

        # Paragraph (runs until blank line or next block boundary).
        pragma, pvar = _consume_pragma()
        start_i = i
        p_lines = [raw]
        i += 1
        while i < n and not _is_block_boundary(lines, i):
            p_lines.append(lines[i])
            i += 1
        raw_para = "\n".join(p_lines)
        if all(_IMAGE_ONLY_LINE_RE.match(ln) for ln in p_lines if ln.strip()):
            blocks.append({"kind": "raw", "text": raw_para})
        else:
            blocks.append(
                {
                    "kind": "paragraph",
                    "text": " ".join(ln.strip() for ln in p_lines).strip(),
                    "raw": raw_para,
                    "pragma": pragma,
                    "pragma_variant": pvar,
                }
            )

    return blocks


def _render_extracted_links_md(links: list[tuple[str, str]]) -> str:
    """Emit a crisp HTML-safe native Markdown link bar beneath an editorial SVG band."""
    parts: list[str] = []
    for label, url in links:
        safe_url = _safe_md_url(url)
        if not safe_url:
            continue
        clean_label = _escape_md_label(_escape_sub_text(label or safe_url))
        parts.append(f"[{clean_label}]({safe_url})")
    if not parts:
        return ""
    return f"<sub>Links: {' · '.join(parts)}</sub>"


def _build_table_spec(
    block: dict[str, Any],
    *,
    copy_fallback: bool,
) -> tuple[dict[str, Any] | None, list[tuple[str, str]], bool]:
    """Build a booktabs table spec, returning (spec_or_none, extracted_links, has_raw_html)."""
    headers = block["headers"]
    aligns = block["aligns"]
    rows = block["rows"]
    if not (2 <= len(headers) <= 6) or not (1 <= len(rows) <= 20):
        return None, [], False
    all_links: list[tuple[str, str]] = []
    has_raw_html = False
    columns = []
    for h, al in zip(headers, aligns):
        if _RAW_HTML_TAG_RE.search(_strip_inline_code_spans(h)):
            has_raw_html = True
        spans, lnks = parse_inline_spans(h)
        all_links.extend(lnks)
        label = _flatten_single_line("".join(sp["text"] for sp in spans)) or "Column"
        col: dict[str, Any] = {"label": label}
        if al in ("center", "right"):
            col["align"] = al
        columns.append(col)
    clean_rows: list[list[str]] = []
    for r in rows:
        out_r: list[str] = []
        for c in r:
            if _RAW_HTML_TAG_RE.search(_strip_inline_code_spans(c)):
                has_raw_html = True
            spans, lnks = parse_inline_spans(c)
            all_links.extend(lnks)
            out_r.append(_flatten_single_line("".join(sp["text"] for sp in spans)))
        clean_rows.append(out_r)
    spec = {
        "variant": "booktabs",
        "columns": columns,
        "rows": clean_rows,
        "copy_fallback": copy_fallback,
    }
    return spec, _dedupe_links(all_links), has_raw_html


def _build_callout_spec(block: dict[str, Any]) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    """Build a rule callout spec without truncating body lines, returning (spec_or_none, extracted_links)."""
    kind = block["alert_kind"]
    if kind not in CALLOUT_PRESETS:
        return None, []
    all_links: list[tuple[str, str]] = []
    clean_lines: list[str] = []
    for ln in block["lines"]:
        spans, lnks = parse_inline_spans(ln)
        all_links.extend(lnks)
        plain = _flatten_single_line("".join(sp["text"] for sp in spans))
        if plain:
            clean_lines.append(plain)
    if not clean_lines:
        return None, []

    title = clean_lines[0]
    body_lines = clean_lines[1:]
    first_raw = block["lines"][0]
    m_lead = re.match(r"^\*\*([^*]+)\*\*\s*(?:[:—–-]\s*)?(.*)$", first_raw)
    if m_lead and m_lead.group(2).strip():
        title = _strip_inline_md(m_lead.group(1))
        body_lines = [_strip_inline_md(m_lead.group(2)), *body_lines]

    spec: dict[str, Any] = {
        "variant": "rule",
        "kind": kind,
        "title": title,
    }
    if body_lines:
        # Single-paragraph alert body wraps across up to 3 lines (overflow on line 3 fails validation
        # without dropping words); multi-line alerts stay un-truncated so >3-line alerts fall back natively.
        if len(body_lines) == 1:
            spec["lines"] = body_lines[0]
        else:
            spec["lines"] = body_lines
    return spec, _dedupe_links(all_links)


def _build_code_spec(
    block: dict[str, Any],
    *,
    preferred_variant: str | None,
    copy_fallback: bool,
) -> dict[str, Any] | None:
    raw_lines = block["lines"]
    if not raw_lines or len(raw_lines) > 30:
        return None
    lang = (block.get("lang") or "").strip().lower()
    variant = preferred_variant
    if variant is None:
        if lang in _SHELL_LANGS and len(raw_lines) <= 20:
            variant = "terminal"
        else:
            variant = "listing"
    if variant == "terminal":
        entries: list[dict[str, Any]] = []
        for ln in raw_lines:
            s = ln.rstrip()
            if not s.strip():
                continue
            if s.lstrip().startswith("#"):
                entries.append({"kind": "out", "text": s.strip()})
            elif s.lstrip().startswith("$ "):
                entries.append({"kind": "cmd", "text": s.lstrip()[2:].strip()})
            else:
                entries.append({"kind": "cmd", "text": s.strip()})
        if not entries or len(entries) > 25:
            return None
        return {
            "variant": "terminal",
            "title": (lang or "shell").upper(),
            "entries": entries,
            "copy_fallback": copy_fallback,
        }
    return {
        "variant": "listing",
        "lang": lang or "text",
        "lines": [ln.rstrip() for ln in raw_lines],
        "copy_fallback": copy_fallback,
    }


def _build_elist_spec(
    block: dict[str, Any],
    *,
    variant: str,
    copy_fallback: bool,
) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    raw_items = block["items"]
    max_n = 6 if variant == "grid" else 8
    if not (2 <= len(raw_items) <= max_n):
        return None, []
    all_links: list[tuple[str, str]] = []
    items: list[dict[str, Any]] = []
    for idx, raw_it in enumerate(raw_items):
        _, lnks = parse_inline_spans(raw_it)
        all_links.extend(lnks)
        m_lead = re.match(r"^\*\*([^*]+)\*\*\s*(?:[:—–-]\s*)?(.*)$", raw_it)
        if m_lead:
            title = _strip_inline_md(m_lead.group(1))
            desc = _strip_inline_md(m_lead.group(2))
        else:
            plain = _strip_inline_md(raw_it)
            parts = re.split(r"\s+[—–-]\s+|:\s+", plain, maxsplit=1)
            title = parts[0].strip()
            desc = parts[1].strip() if len(parts) > 1 else ""
        if not title:
            return None, []
        entry: dict[str, Any] = {
            "title": title,
            "accent": _ACCENT_CYCLE[idx % len(_ACCENT_CYCLE)],
        }
        if desc:
            entry["text"] = desc
        items.append(entry)
    return {
        "variant": variant,
        "items": items,
        "copy_fallback": copy_fallback,
    }, _dedupe_links(all_links)


def _collect_markdown_links(markdown_text: str) -> list[tuple[str, str]]:
    """Collect [label](url) and <a href="..."> links outside code blocks, inline code, comments, and spec regions."""
    urls: list[tuple[str, str]] = []
    in_fence = ""
    fence_len = 0
    prev_blank = True
    in_indented = False
    in_managed_spec_region = False
    in_comment = False
    for idx, line in enumerate(markdown_text.splitlines(), start=1):
        stripped = line.strip()
        if in_fence:
            m_c = re.match(r"^ {0,3}(`{3,}|~{3,})\s*$", line)
            if m_c and m_c.group(1)[0] == in_fence and len(m_c.group(1)) >= fence_len:
                in_fence, fence_len = "", 0
                prev_blank = False
            continue
        if in_managed_spec_region:
            if _TOP_END_RE.match(stripped) or _FOOTER_END_RE.match(stripped) or _SPEC_BLOCK_END_RE.match(stripped):
                in_managed_spec_region = False
            continue
        if _TOP_START_RE.match(stripped) or _FOOTER_START_RE.match(stripped) or _SPEC_BLOCK_START_RE.match(stripped):
            in_managed_spec_region = True
            prev_blank = True
            in_indented = False
            continue
        if not stripped:
            prev_blank = True
            in_indented = False
            continue
        if (prev_blank or in_indented) and (line.startswith("    ") or line.startswith("\t")):
            in_indented = True
            prev_blank = False
            continue
        in_indented = False
        m_f = _FENCE_OPEN_RE.match(line)
        if m_f and not (m_f.group(1)[0] == "`" and "`" in m_f.group(2)):
            in_fence, fence_len = m_f.group(1)[0], len(m_f.group(1))
            prev_blank = False
            continue
        prev_blank = False
        work = _strip_inline_code_spans(line)
        # Strip HTML comments (single-line and multi-line) before scanning links.
        if in_comment:
            end_pos = work.find("-->")
            if end_pos == -1:
                continue
            work = work[end_pos + 3 :]
            in_comment = False
        work = re.sub(r"<!--.*?-->", " ", work)
        start_pos = work.find("<!--")
        if start_pos != -1:
            work = work[:start_pos]
            in_comment = True
        for m in _MD_LINK_RE.finditer(work):
            urls.append((f"line {idx}", m.group(2).strip()))
        for m in _HTML_HREF_RE.finditer(work):
            raw_href = m.group(1) if m.group(1) is not None else (m.group(2) or "")
            href = html.unescape(raw_href).strip()
            if href:
                urls.append((f"line {idx}", href))
    return urls


def _validate_compiled_markdown_links(
    markdown_text: str,
    repo_root: Path,
    doc_dir: Path | None = None,
) -> list[str]:
    """Verify local relative file links and #anchor links inside compiled Markdown (parity with validate_links)."""
    errors: list[str] = []
    anchors = extract_markdown_anchors(markdown_text)
    root_resolved = repo_root.resolve()
    base_resolved = (doc_dir or repo_root).resolve()
    anchor_cache: dict[Path, set[str]] = {}

    for loc, raw_url in _collect_markdown_links(markdown_text):
        if not is_safe_url(raw_url):
            errors.append(f"compiled {loc}: disallowed URL scheme {raw_url!r}")
            continue
        if raw_url.startswith("#"):
            target = unquote(raw_url[1:]).strip().lower()
            if target and target not in anchors:
                errors.append(f"compiled {loc}: anchor #{target} not found in compiled README")
            continue
        parsed = urlparse(raw_url)
        if parsed.scheme:
            continue
        rel_path = unquote(parsed.path)
        if not rel_path:
            continue
        if rel_path.startswith("/"):
            errors.append(f"compiled {loc}: absolute local path not allowed in repo links: {raw_url!r}")
            continue
        target_path = (base_resolved / rel_path).resolve()
        try:
            target_path.relative_to(root_resolved)
        except ValueError:
            errors.append(f"compiled {loc}: relative path escapes repo root: {raw_url!r}")
            continue
        if not target_path.exists():
            errors.append(f"compiled {loc}: local target not found: {raw_url!r}")
            continue
        if parsed.fragment and target_path.is_file() and target_path.suffix.lower() in (".md", ".markdown"):
            frag = unquote(parsed.fragment).strip().lower()
            if frag:
                if target_path not in anchor_cache:
                    anchor_cache[target_path] = extract_markdown_anchors(
                        target_path.read_text(encoding="utf-8", errors="ignore")
                    )
                if frag not in anchor_cache[target_path]:
                    errors.append(f"compiled {loc}: anchor #{frag} not found in {rel_path}")
    return errors


def _build_effective_spec(
    spec: dict[str, Any] | None,
    *,
    palette_name: str | None = None,
    light_palette_name: str | None = None,
    surface: str | None = None,
) -> dict[str, Any]:
    eff = copy.deepcopy(spec) if isinstance(spec, dict) else {}
    if palette_name is not None:
        if palette_name not in PALETTES:
            raise ValueError(f"unknown palette {palette_name!r}; expected one of {', '.join(sorted(PALETTES))}")
        eff["palette"] = palette_name
    elif "palette" not in eff:
        eff["palette"] = "spectral-navy"

    if light_palette_name is not None:
        if light_palette_name.lower() == "none":
            eff.pop("light_palette", None)
            eff.pop("light_palette_overrides", None)
        else:
            if light_palette_name not in PALETTES:
                raise ValueError(
                    f"unknown light palette {light_palette_name!r}; expected 'none' or one of {', '.join(sorted(PALETTES))}"
                )
            eff["light_palette"] = light_palette_name
    elif spec is None:
        eff["light_palette"] = "warm-paper"

    if surface is not None:
        eff["surface"] = validate_surface(surface, field="surface")
    return eff


def resolve_compile_mode(spec: dict[str, Any] | None, cli_mode: str | None = None) -> str:
    """Resolve effective compile mode (CLI --mode overrides spec.compile_mode; default 'hybrid')."""
    if cli_mode is not None:
        if cli_mode not in COMPILE_MODES:
            raise ValueError(f"unknown compile mode {cli_mode!r}; expected one of {', '.join(COMPILE_MODES)}")
        return cli_mode
    if isinstance(spec, dict) and spec.get("compile_mode") is not None:
        raw = spec.get("compile_mode")
        if not isinstance(raw, str) or raw not in COMPILE_MODES:
            raise ValueError(
                f"spec.compile_mode must be one of {', '.join(COMPILE_MODES)}, got {raw!r}"
            )
        return raw
    return "hybrid"


def compile_markdown(
    markdown_text: str,
    *,
    mode: str | None = None,
    spec: dict[str, Any] | None = None,
    palette_name: str | None = None,
    light_palette_name: str | None = None,
    surface: str | None = None,
    heading_variant: str | None = None,
    copy_fallback: bool | None = None,
    link_mode: str = "extract",
    asset_prefix: str = "./assets",
    check: bool = True,
    base_dir: Path | None = None,
) -> tuple[dict[str, str], str, list[str], dict[str, Any]]:
    """Compile Markdown source into (svg_map, compiled_readme_md, notes, effective_spec)."""
    eff_mode = resolve_compile_mode(spec, mode)
    if link_mode not in COMPILE_LINK_MODES:
        raise ValueError(f"unknown link mode {link_mode!r}; expected one of {', '.join(COMPILE_LINK_MODES)}")

    eff_heading_variant = heading_variant or ("inline" if eff_mode == "hybrid" else "monograph")
    if eff_heading_variant not in COMPILE_HEADING_VARIANTS:
        raise ValueError(
            f"unknown heading variant {eff_heading_variant!r}; expected one of {', '.join(COMPILE_HEADING_VARIANTS)}"
        )

    eff_spec = _build_effective_spec(
        spec,
        palette_name=palette_name,
        light_palette_name=light_palette_name,
        surface=surface,
    )
    eff_surface = resolve_surface(eff_spec, default_surface=surface, field="surface")
    p_dark = resolve_palette(eff_spec)
    has_light = has_light_mode(eff_spec)
    p_light = (
        resolve_palette(
            eff_spec,
            palette_key="light_palette",
            overrides_key="light_palette_overrides",
            default_palette="warm-paper",
        )
        if has_light
        else None
    )

    parsed = parse_markdown_blocks(markdown_text)
    referenced_block_ids = {b["id"] for b in parsed if b["kind"] == "spec_block"}

    svgs: dict[str, str] = {}
    rendered_top = ""
    block_snippets: dict[str, str] = {}
    footer_block = ""

    # Scope eff_spec.blocks to referenced block IDs so validation, links, and mobile lint match emitted output.
    if spec is not None:
        spec_blocks = eff_spec.get("blocks") if isinstance(eff_spec.get("blocks"), dict) else {}
        missing_refs = sorted(bid for bid in referenced_block_ids if bid not in spec_blocks)
        if missing_refs:
            bad = missing_refs[0]
            raise ValueError(
                f"source references <!-- markframe:block:{bad} --> but block {bad!r} is not defined in --spec"
            )
        if isinstance(eff_spec.get("blocks"), dict):
            eff_spec["blocks"] = {k: v for k, v in eff_spec["blocks"].items() if k in referenced_block_ids}
        if check:
            layout_errs = validate_layout(eff_spec)
            if layout_errs:
                joined = "\n  - ".join(layout_errs)
                raise ValueError(f"layout check failed:\n  - {joined}")
        has_top_content = any(eff_spec.get(k) for k in _TOP_LEVEL_SPEC_KEYS) or eff_spec.get("attribution") in (True, "top")
        if has_top_content or referenced_block_ids:
            render_spec = copy.deepcopy(eff_spec)
            if not has_top_content:
                render_spec["attribution"] = False
            spec_svgs, rendered_top_raw, block_snippets = _render_bundle_full(
                render_spec, asset_prefix=asset_prefix, check=check, base_dir=base_dir
            )
            svgs.update(spec_svgs)
            if has_top_content:
                rendered_top = rendered_top_raw.strip()
        footer_block = render_footer_block(eff_spec)

    prefix = asset_prefix.rstrip("/")
    mode = eff_mode

    out_chunks: list[str] = []
    notes: list[str] = []
    seq = 0
    h2_chapter = 0
    used_slugs: dict[str, int] = {}
    saw_top_marker = False
    saw_footer_marker = False

    def _next_svg_name(tag: str) -> str:
        nonlocal seq
        seq += 1
        slug = slugify(tag)[:32] or "block"
        if slug.endswith("-light"):
            slug = f"{slug}-x"
        return f"compile-{seq:03d}-{slug}.svg"

    def _unique_heading_slug(title_text: str) -> str:
        base = github_heading_slug(title_text)
        if not base:
            return ""
        count = used_slugs.get(base, 0)
        used_slugs[base] = count + 1
        return base if count == 0 else f"{base}-{count}"

    def _register_pair(fname: str, dark_svg: str, light_svg: str | None) -> bool:
        """Validate dark/light SVGs; return True if safe and registered, False to trigger native fallback."""
        try:
            validate_svg(dark_svg, fname)
            if light_svg is not None:
                validate_svg(light_svg, _light_svg_name(fname))
        except ValueError as exc:
            notes.append(f"{fname}: fell back to native Markdown ({exc})")
            return False
        svgs[fname] = dark_svg
        if light_svg is not None:
            svgs[_light_svg_name(fname)] = light_svg
        return True

    def _compile_richtext_para(block: dict[str, Any], *, blockquote: bool) -> str:
        text = block["text"]
        _, links = parse_inline_spans(text)
        if mode == "editorial" and link_mode == "native" and links and block.get("pragma") != "prose":
            return block["raw"]
        accent = _ACCENT_CYCLE[seq % len(_ACCENT_CYCLE)]
        try:
            dark_svg, extracted = render_richtext_paragraph_svg(
                text,
                p_dark,
                sans=SANS,
                mono=MONO,
                measure_fn=measure_text_px,
                color_fn=color_of,
                esc_fn=esc,
                blockquote=blockquote,
                accent=accent,
                surface=eff_surface,
            )
            light_svg = (
                render_richtext_paragraph_svg(
                    text,
                    p_light,
                    sans=SANS,
                    mono=MONO,
                    measure_fn=measure_text_px,
                    color_fn=color_of,
                    esc_fn=esc,
                    blockquote=blockquote,
                    accent=accent,
                    surface=eff_surface,
                )[0]
                if p_light is not None
                else None
            )
        except ValueError as exc:
            notes.append(f"paragraph fallback ({exc})")
            return block["raw"]

        fname = _next_svg_name("quote" if blockquote else "prose")
        if not _register_pair(fname, dark_svg, light_svg):
            return block["raw"]
        alt = _strip_inline_md(text)[:140] or ("Blockquote" if blockquote else "Paragraph")
        html_out = _render_fullwidth_html(prefix, fname, alt, has_light=has_light)
        if link_mode == "extract" and extracted:
            link_bar = _render_extracted_links_md(extracted)
            if link_bar:
                html_out += f"\n\n{link_bar}"
        if copy_fallback is True:
            html_out += f"\n\n<details>\n<summary>Copy text</summary>\n\n{block['raw']}\n\n</details>"
        return html_out

    def _compile_richtext_list(block: dict[str, Any]) -> str:
        items = block["items"]
        ordered = bool(block["ordered"])
        if mode == "editorial" and link_mode == "native" and block.get("pragma") != "list":
            if any(parse_inline_spans(it)[1] for it in items):
                return block["raw"]
        try:
            dark_svg, extracted = render_richtext_list_svg(
                items,
                p_dark,
                sans=SANS,
                mono=MONO,
                measure_fn=measure_text_px,
                color_fn=color_of,
                esc_fn=esc,
                ordered=ordered,
                surface=eff_surface,
            )
            light_svg = (
                render_richtext_list_svg(
                    items,
                    p_light,
                    sans=SANS,
                    mono=MONO,
                    measure_fn=measure_text_px,
                    color_fn=color_of,
                    esc_fn=esc,
                    ordered=ordered,
                    surface=eff_surface,
                )[0]
                if p_light is not None
                else None
            )
        except ValueError as exc:
            notes.append(f"list fallback ({exc})")
            return block["raw"]

        fname = _next_svg_name("list")
        if not _register_pair(fname, dark_svg, light_svg):
            return block["raw"]
        alt = f"List ({len(items)} items)"
        html_out = _render_fullwidth_html(prefix, fname, alt, has_light=has_light)
        if link_mode == "extract" and extracted:
            link_bar = _render_extracted_links_md(extracted)
            if link_bar:
                html_out += f"\n\n{link_bar}"
        if copy_fallback is True:
            html_out += f"\n\n<details>\n<summary>Copy list</summary>\n\n{block['raw']}\n\n</details>"
        return html_out

    for block in parsed:
        kind = block["kind"]
        pragma = block.get("pragma")
        pvar = block.get("pragma_variant")

        if kind == "raw":
            out_chunks.append(block["text"])
            continue

        if kind == "hr":
            out_chunks.append(block["raw"])
            continue

        if kind == "marker_top":
            saw_top_marker = True
            if rendered_top:
                out_chunks.append(f"<!-- markframe:start -->\n{rendered_top}\n<!-- markframe:end -->")
            else:
                out_chunks.append(block["raw"])
            continue

        if kind == "marker_footer":
            saw_footer_marker = True
            if footer_block:
                out_chunks.append(
                    f"<!-- markframe:footer:start -->\n{footer_block.rstrip()}\n<!-- markframe:footer:end -->"
                )
            else:
                out_chunks.append(block["raw"])
            continue

        if kind == "spec_block":
            bid = block["id"]
            if not BLOCK_ID_RE.match(bid):
                raise ValueError(f"invalid markframe block id {bid!r} in Markdown source")
            if bid not in block_snippets:
                raise ValueError(
                    f"source references <!-- markframe:block:{bid} --> but block {bid!r} is not defined in --spec"
                )
            out_chunks.append(
                f"<!-- markframe:block:{bid}:start -->\n{block_snippets[bid].strip()}\n<!-- markframe:block:{bid}:end -->"
            )
            continue

        if pragma == "raw":
            out_chunks.append(block["raw"])
            continue

        if kind == "heading":
            level = int(block["level"])
            heading_spans, heading_links = parse_inline_spans(block["text"])
            title = _flatten_single_line("".join(sp["text"] for sp in heading_spans))
            slug = _unique_heading_slug(title)
            if level > 3 or not title or eff_heading_variant == "native" or len(heading_links) > 1:
                out_chunks.append(block["raw"])
                continue
            acc = _ACCENT_CYCLE[h2_chapter % len(_ACCENT_CYCLE)]
            idx_str = ""
            if level == 2:
                h2_chapter += 1
                idx_str = f"{h2_chapter:02d}"
            sec_spec: dict[str, Any] = {
                "variant": eff_heading_variant,
                "level": level,
                "title": title,
                "accent": acc,
            }
            if idx_str:
                sec_spec["index"] = idx_str
            if len(heading_links) == 1:
                sec_spec["url"] = heading_links[0][1]
            if eff_heading_variant != "inline" and slug:
                safe_anchor = slug if _SECTION_ANCHOR_RE.match(slug) else slug.lstrip("-_")
                if safe_anchor and _SECTION_ANCHOR_RE.match(safe_anchor):
                    sec_spec["anchor"] = safe_anchor

            errs = validate_layout({"sections": [sec_spec]})
            if errs and eff_heading_variant != "inline":
                # Gracefully degrade overly long headings to `inline` (real Markdown + tiny badge).
                sec_spec = {
                    "variant": "inline",
                    "level": level,
                    "title": title,
                    "accent": acc,
                }
                if idx_str:
                    sec_spec["index"] = idx_str
                if len(heading_links) == 1:
                    sec_spec["url"] = heading_links[0][1]
                errs = validate_layout({"sections": [sec_spec]})
            if errs:
                out_chunks.append(block["raw"])
                continue

            fname = _next_svg_name(f"sec-{slug or 'heading'}")
            dark_svg = render_section(sec_spec, p_dark, surface=eff_surface)
            light_svg = render_section(sec_spec, p_light, surface=eff_surface) if p_light is not None else None
            if not _register_pair(fname, dark_svg, light_svg):
                out_chunks.append(block["raw"])
                continue
            out_chunks.append(_render_section_html(prefix, fname, sec_spec, has_light=has_light))
            continue

        if kind == "table":
            tbl_fb = True if copy_fallback is None else copy_fallback
            tbl_spec, tbl_links, tbl_has_html = _build_table_spec(block, copy_fallback=tbl_fb)
            # Never silently erase inline links or raw HTML from tables in hybrid / --link-mode native.
            if tbl_has_html or (tbl_links and (mode == "hybrid" or link_mode == "native")):
                out_chunks.append(block["raw"])
                continue
            if tbl_spec is None or validate_layout({"table": tbl_spec}):
                out_chunks.append(block["raw"])
                continue
            fname = _next_svg_name("table")
            dark_svg = render_table(tbl_spec, p_dark, surface=eff_surface)
            light_svg = render_table(tbl_spec, p_light, surface=eff_surface) if p_light is not None else None
            if not _register_pair(fname, dark_svg, light_svg):
                out_chunks.append(block["raw"])
                continue
            if tbl_links:
                # Preserve original Markdown links via extracted bar + raw fallback drawer.
                tbl_no_fb = dict(tbl_spec, copy_fallback=False)
                tbl_html = _render_table_html(prefix, fname, tbl_no_fb, has_light=has_light)
                link_bar = _render_extracted_links_md(tbl_links)
                if link_bar:
                    tbl_html += f"\n\n{link_bar}"
                if tbl_fb:
                    tbl_html += f"\n\n<details>\n<summary>Copy as Markdown</summary>\n\n{block['raw']}\n\n</details>"
                out_chunks.append(tbl_html)
            else:
                out_chunks.append(_render_table_html(prefix, fname, tbl_spec, has_light=has_light))
            continue

        if kind == "alert":
            call_spec, call_links = _build_callout_spec(block)
            if call_links and (mode == "hybrid" or link_mode == "native"):
                out_chunks.append(block["raw"])
                continue
            if call_spec is None or validate_layout({"callout": call_spec}):
                out_chunks.append(block["raw"])
                continue
            fname = _next_svg_name(f"callout-{block['alert_kind']}")
            dark_svg = render_callout(
                call_spec, p_dark, auto_wrap=bool(call_spec.get("auto_wrap")), surface=eff_surface
            )
            light_svg = (
                render_callout(
                    call_spec, p_light, auto_wrap=bool(call_spec.get("auto_wrap")), surface=eff_surface
                )
                if p_light is not None
                else None
            )
            if not _register_pair(fname, dark_svg, light_svg):
                out_chunks.append(block["raw"])
                continue
            call_html = _render_fullwidth_html(
                prefix, fname, derive_callout_alt(call_spec), call_spec.get("url"), has_light=has_light
            )
            if call_links and link_mode == "extract":
                link_bar = _render_extracted_links_md(call_links)
                if link_bar:
                    call_html += f"\n\n{link_bar}"
            out_chunks.append(call_html)
            continue

        if kind == "code":
            lang = (block.get("lang") or "").strip().lower()
            if lang == "mermaid":
                out_chunks.append(block["raw"])
                continue
            if mode == "hybrid" and pragma != "code":
                out_chunks.append(block["raw"])
                continue
            code_fb = True if copy_fallback is None else copy_fallback
            pref_var = pvar if pvar in ("listing", "terminal") else None
            code_spec = _build_code_spec(block, preferred_variant=pref_var, copy_fallback=code_fb)
            if code_spec is None or validate_layout({"code": code_spec}):
                out_chunks.append(block["raw"])
                continue
            fname = _next_svg_name(f"code-{lang or 'block'}")
            dark_svg = render_code(code_spec, p_dark, surface=eff_surface)
            light_svg = render_code(code_spec, p_light, surface=eff_surface) if p_light is not None else None
            if not _register_pair(fname, dark_svg, light_svg):
                out_chunks.append(block["raw"])
                continue
            out_chunks.append(_render_code_html(prefix, fname, code_spec, has_light=has_light))
            continue

        if kind == "quote":
            if mode == "hybrid" and pragma != "prose":
                out_chunks.append(block["raw"])
                continue
            out_chunks.append(_compile_richtext_para(block, blockquote=True))
            continue

        if kind == "list":
            if pragma == "list":
                list_var = pvar if pvar in ("grid", "ruled") else "grid"
                list_fb = bool(copy_fallback) if copy_fallback is not None else True
                elist_spec, elist_links = _build_elist_spec(block, variant=list_var, copy_fallback=list_fb)
                if elist_spec is not None and not validate_layout({"list": elist_spec}):
                    fname = _next_svg_name("list")
                    dark_svg = render_list(elist_spec, p_dark, surface=eff_surface)
                    light_svg = render_list(elist_spec, p_light, surface=eff_surface) if p_light is not None else None
                    if _register_pair(fname, dark_svg, light_svg):
                        list_html = _render_list_html(prefix, fname, elist_spec, has_light=has_light)
                        if elist_links and link_mode == "extract":
                            link_bar = _render_extracted_links_md(elist_links)
                            if link_bar:
                                list_html += f"\n\n{link_bar}"
                        out_chunks.append(list_html)
                        continue
            if mode == "hybrid" and pragma != "list":
                out_chunks.append(block["raw"])
                continue
            out_chunks.append(_compile_richtext_list(block))
            continue

        if kind == "paragraph":
            if pragma == "prose" and pvar in ("editorial", "marginalia"):
                prose_fb = bool(copy_fallback) if copy_fallback is not None else True
                _, prose_links = parse_inline_spans(block["text"])
                prose_spec: dict[str, Any] = {
                    "variant": pvar,
                    "body": _strip_inline_md(block["text"]),
                    "copy_fallback": prose_fb,
                }
                if not validate_layout({"prose": prose_spec}):
                    fname = _next_svg_name("prose")
                    dark_svg = render_prose(prose_spec, p_dark, surface=eff_surface)
                    light_svg = render_prose(prose_spec, p_light, surface=eff_surface) if p_light is not None else None
                    if _register_pair(fname, dark_svg, light_svg):
                        prose_html = _render_prose_html(prefix, fname, prose_spec, has_light=has_light)
                        if prose_links and link_mode == "extract":
                            link_bar = _render_extracted_links_md(prose_links)
                            if link_bar:
                                prose_html += f"\n\n{link_bar}"
                        out_chunks.append(prose_html)
                        continue
            if mode == "hybrid" and pragma != "prose":
                out_chunks.append(block["raw"])
                continue
            out_chunks.append(_compile_richtext_para(block, blockquote=False))
            continue

        out_chunks.append(block.get("raw", ""))

    # Prepend top block from --spec if source didn't explicitly place <!-- markframe:start -->.
    if rendered_top and not saw_top_marker:
        out_chunks.insert(0, f"<!-- markframe:start -->\n{rendered_top}\n<!-- markframe:end -->")
    # Append footer block from --spec if source didn't explicitly place <!-- markframe:footer:start -->.
    if footer_block and not saw_footer_marker:
        out_chunks.append(
            f"<!-- markframe:footer:start -->\n{footer_block.rstrip()}\n<!-- markframe:footer:end -->"
        )

    compiled_md = "\n\n".join(chunk.strip("\n") for chunk in out_chunks if chunk.strip("\n")) + "\n"
    return svgs, compiled_md, notes, eff_spec


def warn_compile_mobile(
    *,
    mode: str,
    copy_fallback: bool | None,
    svgs: dict[str, str],
    spec: dict[str, Any] | None = None,
    viewport_px: int = 390,
) -> list[str]:
    """Return non-fatal mobile readability warnings for compiled outputs."""
    warnings: list[str] = []
    if spec is not None:
        warnings.extend(warn_mobile_readability(spec, viewport_px=viewport_px))
    if mode == "editorial" and copy_fallback is not True:
        prose_count = sum(
            1
            for name in svgs
            if name.startswith("compile-")
            and name.endswith(("-prose.svg", "-quote.svg", "-list.svg"))
        )
        if prose_count > 0:
            warnings.append(
                f"editorial mode emitted {prose_count} compiled SVG prose/list band(s) without --copy-fallback; "
                f"text scales tightly on {viewport_px}px mobile screens (consider --copy-fallback or --mode hybrid)"
            )
    return warnings


def build_from_markdown(
    source_path: Path,
    out_dir: Path,
    *,
    readme_path: Path | None = None,
    mode: str | None = None,
    spec: dict[str, Any] | None = None,
    palette_name: str | None = None,
    light_palette_name: str | None = None,
    surface: str | None = None,
    heading_variant: str | None = None,
    copy_fallback: bool | None = None,
    link_mode: str = "extract",
    asset_prefix: str = "./assets",
    check: bool = True,
    clean: bool = False,
    check_links: bool = False,
    check_contrast: bool = False,
    min_contrast: float = 4.5,
    repo_root: Path | None = None,
    base_dir: Path | None = None,
) -> tuple[list[Path], str, list[str], dict[str, Any]]:
    """Compile a Markdown source file and write dark/light SVGs plus optional output README."""
    if readme_path is not None and _is_same_file(source_path, readme_path):
        raise ValueError("--readme output path must differ from the source Markdown file")

    md_text = source_path.read_text(encoding="utf-8")
    svgs, compiled_md, notes, eff_spec = compile_markdown(
        md_text,
        mode=mode,
        spec=spec,
        palette_name=palette_name,
        light_palette_name=light_palette_name,
        surface=surface,
        heading_variant=heading_variant,
        copy_fallback=copy_fallback,
        link_mode=link_mode,
        asset_prefix=asset_prefix,
        check=check,
        base_dir=base_dir or source_path.resolve().parent,
    )

    if check_contrast:
        contrast_errors = validate_spec_contrast(eff_spec, min_ratio=min_contrast)
        if contrast_errors:
            joined = "\n  - ".join(contrast_errors)
            raise ValueError(f"contrast check failed:\n  - {joined}")

    if check_links:
        doc_dir = readme_path.resolve().parent if readme_path is not None else source_path.resolve().parent
        link_root = repo_root or doc_dir
        link_errors: list[str] = []
        if spec is not None:
            link_errors.extend(validate_links(eff_spec, link_root, readme_text=compiled_md))
        link_errors.extend(_validate_compiled_markdown_links(compiled_md, link_root, doc_dir=doc_dir))
        if link_errors:
            joined = "\n  - ".join(link_errors)
            raise ValueError(f"link check failed:\n  - {joined}")

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for fname, svg_text in svgs.items():
        dest = out_dir / fname
        _write_if_changed(dest, svg_text)
        written.append(dest)

    if clean:
        protected_marks = _protected_mark_paths(eff_spec, base_dir or source_path.resolve().parent)
        for existing in sorted(out_dir.iterdir()):
            if _is_orphan_candidate(existing, svgs, protected_marks):
                existing.unlink()

    if readme_path is not None:
        _write_if_changed(readme_path, compiled_md)

    return written, compiled_md, notes, eff_spec


def verify_from_markdown(
    source_path: Path,
    out_dir: Path,
    *,
    readme_path: Path | None = None,
    mode: str | None = None,
    spec: dict[str, Any] | None = None,
    palette_name: str | None = None,
    light_palette_name: str | None = None,
    surface: str | None = None,
    heading_variant: str | None = None,
    copy_fallback: bool | None = None,
    link_mode: str = "extract",
    asset_prefix: str = "./assets",
    check: bool = True,
    check_links: bool = False,
    check_contrast: bool = False,
    min_contrast: float = 4.5,
    repo_root: Path | None = None,
    base_dir: Path | None = None,
    mobile_warnings_out: list[str] | None = None,
) -> list[str]:
    """Non-mutating byte-for-byte drift check for `markframe compile --verify`."""
    if readme_path is not None and _is_same_file(source_path, readme_path):
        raise ValueError("--readme output path must differ from the source Markdown file")

    eff_mode = resolve_compile_mode(spec, mode)
    md_text = source_path.read_text(encoding="utf-8")
    svgs, compiled_md, _notes, eff_spec = compile_markdown(
        md_text,
        mode=eff_mode,
        spec=spec,
        palette_name=palette_name,
        light_palette_name=light_palette_name,
        surface=surface,
        heading_variant=heading_variant,
        copy_fallback=copy_fallback,
        link_mode=link_mode,
        asset_prefix=asset_prefix,
        check=check,
        base_dir=base_dir or source_path.resolve().parent,
    )

    if mobile_warnings_out is not None:
        mobile_warnings_out.extend(
            warn_compile_mobile(
                mode=eff_mode,
                copy_fallback=copy_fallback,
                svgs=svgs,
                spec=eff_spec if spec is not None else None,
            )
        )

    if check_contrast:
        contrast_errors = validate_spec_contrast(eff_spec, min_ratio=min_contrast)
        if contrast_errors:
            joined = "\n  - ".join(contrast_errors)
            raise ValueError(f"contrast check failed:\n  - {joined}")

    drifts: list[str] = []

    for fname, expected_svg in svgs.items():
        dest = out_dir / fname
        if not dest.is_file():
            drifts.append(f"missing SVG: {dest}")
        elif dest.read_text(encoding="utf-8") != expected_svg:
            drifts.append(f"drifted SVG: {dest}")

    protected_marks = _protected_mark_paths(eff_spec, base_dir or source_path.resolve().parent)
    if out_dir.is_dir():
        for existing in sorted(out_dir.iterdir()):
            if _is_orphan_candidate(existing, svgs, protected_marks):
                drifts.append(f"orphaned SVG: {existing}")

    if readme_path is not None:
        if not readme_path.is_file():
            drifts.append(f"missing README: {readme_path}")
        elif readme_path.read_text(encoding="utf-8") != compiled_md:
            drifts.append(f"drifted README: {readme_path}")

    if check_links:
        doc_dir = readme_path.resolve().parent if readme_path is not None else source_path.resolve().parent
        link_root = repo_root or doc_dir
        if spec is not None:
            drifts.extend(validate_links(eff_spec, link_root, readme_text=compiled_md))
        drifts.extend(_validate_compiled_markdown_links(compiled_md, link_root, doc_dir=doc_dir))

    return drifts
