"""Proportional glyph metrics, wrapping, URL safety, and Markdown anchor helpers."""

from __future__ import annotations

import re
import unicodedata
from typing import Any
from urllib.parse import urlparse
from xml.sax.saxutils import escape

from markframe.registry import COMPONENT_REGISTRY

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
SERIF = "Georgia, 'Times New Roman', serif"
MONO = "'SFMono-Regular', ui-monospace, Menlo, Consolas, monospace"

README_START_MARKER = "<!-- markframe:start -->"
README_END_MARKER = "<!-- markframe:end -->"
TOP_MARKER_RE = re.compile(r"<!--\s*markframe:(start|end)\s*-->")
README_FOOTER_START_MARKER = "<!-- markframe:footer:start -->"
README_FOOTER_END_MARKER = "<!-- markframe:footer:end -->"
FOOTER_MARKER_RE = re.compile(r"<!--\s*markframe:footer:(start|end)\s*-->")
BLOCK_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
BLOCK_ANY_MARKER_RE = re.compile(r"<!--\s*markframe:block:([^\s>]+)\s*-->")

BLOCK_TYPES = frozenset(name for name, comp in COMPONENT_REGISTRY.items() if comp.supports_blocks)

# Cross-platform proportional glyph advance widths (in em units, calibrated
# against Helvetica/Arial for sans and Georgia for serif, with a 4% safety
# factor so layouts verified on macOS do not clip on Windows or Linux).
CROSS_PLATFORM_MARGIN = 1.04
MONO_ADVANCE_EM = 0.62

SANS_WIDTHS: dict[str, float] = {
    " ": 0.278, "!": 0.278, '"': 0.355, "#": 0.556, "$": 0.556, "%": 0.889,
    "&": 0.667, "'": 0.191, "(": 0.333, ")": 0.333, "*": 0.389, "+": 0.584,
    ",": 0.278, "-": 0.333, ".": 0.278, "/": 0.278,
    "0": 0.556, "1": 0.556, "2": 0.556, "3": 0.556, "4": 0.556,
    "5": 0.556, "6": 0.556, "7": 0.556, "8": 0.556, "9": 0.556,
    ":": 0.278, ";": 0.278, "<": 0.584, "=": 0.584, ">": 0.584, "?": 0.556,
    "@": 1.015,
    "A": 0.667, "B": 0.667, "C": 0.722, "D": 0.722, "E": 0.667, "F": 0.611,
    "G": 0.778, "H": 0.722, "I": 0.278, "J": 0.500, "K": 0.667, "L": 0.556,
    "M": 0.833, "N": 0.722, "O": 0.778, "P": 0.667, "Q": 0.778, "R": 0.722,
    "S": 0.667, "T": 0.611, "U": 0.722, "V": 0.667, "W": 0.944, "X": 0.667,
    "Y": 0.667, "Z": 0.611,
    "[": 0.278, "\\": 0.278, "]": 0.278, "^": 0.469, "_": 0.556, "`": 0.333,
    "a": 0.556, "b": 0.556, "c": 0.500, "d": 0.556, "e": 0.556, "f": 0.278,
    "g": 0.556, "h": 0.556, "i": 0.222, "j": 0.222, "k": 0.500, "l": 0.222,
    "m": 0.833, "n": 0.556, "o": 0.556, "p": 0.556, "q": 0.556, "r": 0.333,
    "s": 0.500, "t": 0.278, "u": 0.556, "v": 0.500, "w": 0.722, "x": 0.500,
    "y": 0.500, "z": 0.500,
    "{": 0.334, "|": 0.260, "}": 0.334, "~": 0.584,
    "·": 0.278, "—": 1.000, "–": 0.556, "↗": 0.750, "§": 0.556,
    "●": 0.600, "▲": 0.750, "■": 0.600,
}

SERIF_WIDTHS: dict[str, float] = {
    **SANS_WIDTHS,
    " ": 0.250, "a": 0.500, "b": 0.556, "c": 0.444, "d": 0.556, "e": 0.480,
    "f": 0.333, "g": 0.500, "h": 0.580, "i": 0.289, "j": 0.289, "k": 0.540,
    "l": 0.289, "m": 0.850, "n": 0.580, "o": 0.530, "p": 0.560, "q": 0.550,
    "r": 0.410, "s": 0.430, "t": 0.340, "u": 0.570, "v": 0.500, "w": 0.740,
    "x": 0.510, "y": 0.510, "z": 0.450,
    "A": 0.680, "B": 0.650, "C": 0.660, "D": 0.740, "E": 0.650, "F": 0.600,
    "G": 0.730, "H": 0.790, "I": 0.380, "J": 0.520, "K": 0.700, "L": 0.600,
    "M": 0.920, "N": 0.760, "O": 0.750, "P": 0.610, "Q": 0.750, "R": 0.700,
    "S": 0.560, "T": 0.620, "U": 0.750, "V": 0.680, "W": 0.980, "X": 0.680,
    "Y": 0.630, "Z": 0.620,
}

MANAGED_SVG_RE = re.compile(
    r"^(?:hero|feature|stats|diagram|callout|table|code|prose|list|"
    r"(?:nav|card|feature|stats|section|diagram|callout|table|code|prose|list|compile)-[a-z0-9-]+)(?:-light)?\.svg$"
)


_URL_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")


def is_safe_url(url: str) -> bool:
    """Allow http(s), mailto, fragment anchors, and scheme-less relative paths."""
    if not isinstance(url, str) or _URL_CONTROL_CHAR_RE.search(url):
        return False
    raw = url.strip()
    if not raw:
        return False
    if any(ord(ch) < 32 for ch in raw):
        return False
    if raw.startswith("//"):
        return False
    if raw.startswith("#"):
        return True
    parsed = urlparse(raw)
    if parsed.scheme:
        return parsed.scheme.lower() in ("http", "https", "mailto")
    return True



def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "item"


def esc(value: str) -> str:
    return escape(value, {'"': "&quot;"})


def is_managed_svg_name(filename: str) -> bool:
    return bool(MANAGED_SVG_RE.fullmatch(filename))


def measure_text_px(
    text: str,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
    letter_spacing: float = 0.0,
) -> float:
    """Estimate rendered SVG text width in px using proportional glyph metrics."""
    if not text:
        return 0.0
    if family == "mono":
        total_em = sum(
            1.0 if unicodedata.east_asian_width(ch) in ("W", "F") else MONO_ADVANCE_EM
            for ch in text
        )
        return total_em * font_size + letter_spacing * max(0, len(text) - 1)

    table = SERIF_WIDTHS if family == "serif" else SANS_WIDTHS
    total_em = 0.0
    for ch in text:
        if ch in table:
            total_em += table[ch]
        elif unicodedata.east_asian_width(ch) in ("W", "F"):
            total_em += 1.0
        else:
            total_em += 0.56
    weight_mult = 1.06 if bold else 1.0
    return total_em * font_size * weight_mult * CROSS_PLATFORM_MARGIN + letter_spacing * max(
        0, len(text) - 1
    )


def wrap_text_lines(
    text: str,
    max_px: float,
    max_lines: int,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
) -> list[str]:
    """Deterministically word-wrap a string to fit within max_px and max_lines.

    Never drops trailing words: if text cannot fit within max_lines, the
    overflow remains on the last line so validate_layout() flags it explicitly.
    """
    words = text.split()
    if not words or max_lines <= 0:
        return []
    lines: list[str] = []
    idx = 0
    while idx < len(words) and len(lines) < max_lines:
        if len(lines) == max_lines - 1:
            lines.append(" ".join(words[idx:]))
            break
        current = words[idx]
        idx += 1
        while idx < len(words):
            candidate = f"{current} {words[idx]}"
            if measure_text_px(candidate, font_size, family=family, bold=bold) <= max_px:
                current = candidate
                idx += 1
            else:
                break
        lines.append(current)
    return lines


def resolve_lines(
    raw: Any,
    max_px: float,
    max_lines: int,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
    auto_wrap: bool = False,
) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return wrap_text_lines(raw, max_px, max_lines, font_size, family=family, bold=bold)
    if not isinstance(raw, (list, tuple)):
        return []
    items = [str(line) for line in raw if str(line).strip()]
    if auto_wrap and items:
        return wrap_text_lines(" ".join(items), max_px, max_lines, font_size, family=family, bold=bold)
    return items[:max_lines]


def chip_width(chip: dict[str, Any]) -> int:
    if chip.get("width"):
        return int(chip["width"])
    label = str(chip["label"])
    return max(76, round(measure_text_px(label, 11.5, family="sans") + 39))


def nav_pill_width(item: dict[str, Any]) -> int:
    if item.get("width"):
        return int(item["width"])
    label = str(item["label"])
    return max(76, round(measure_text_px(label, 12.0, family="sans") + 40))


def feature_cta_width(cta: str) -> int:
    return max(84, round(measure_text_px(cta, 10.5, family="mono", bold=True) + 28))


def section_meta_width(meta: str) -> int:
    return max(64, round(measure_text_px(meta, 10.5, family="mono") + 24))


def _opt_str(val: Any) -> str:
    return "" if val is None else str(val).strip()


def _single_line_opt(val: Any) -> str:
    return "" if val is None else re.sub(r"[\r\n\t]+", " ", str(val)).strip()


def diagram_arrow_gap(nodes: list[Any]) -> int:
    has_edge_label = any(
        isinstance(node, dict) and bool(_opt_str(node.get("arrow_label")))
        for node in nodes[:-1]
    )
    return 46 if has_edge_label else 34


def derive_hero_alt(hero: dict[str, Any]) -> str:
    explicit = _single_line_opt(hero.get("alt"))
    if explicit:
        return explicit
    wordmark = _single_line_opt(hero.get("wordmark"))
    raw_hl = hero.get("headline", [])
    if isinstance(raw_hl, str):
        hl_text = raw_hl.strip()
    else:
        hl_text = " ".join(str(x).strip() for x in raw_hl if str(x).strip())
    if wordmark and hl_text:
        return f"{wordmark} -- {hl_text}"
    if hl_text:
        return hl_text
    if wordmark:
        return wordmark
    return "Header"


def github_heading_slug(heading: str) -> str:
    """Compute GitHub's Markdown anchor slug for a heading line."""
    text = re.sub(r"`([^`]*)`", r"\1", heading)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    # Strip Markdown emphasis wrappers (*em*, **strong**, _em_, __strong__) while
    # preserving intra-word underscores such as snake_case.
    text = re.sub(r"(?<!\w)_{1,2}([^_]+?)_{1,2}(?!\w)", r"\1", text)
    text = re.sub(r"\*{1,2}([^*]+?)\*{1,2}", r"\1", text)
    out: list[str] = []
    for ch in text.strip().lower():
        if ch.isalnum() or ch in ("-", "_"):
            out.append(ch)
        elif ch.isspace():
            out.append("-")
    return "".join(out)


_HTML_ANCHOR_RE = re.compile(r"""<a\b[^>]*\s(?:id|name)\s*=\s*(?P<q>["'])(?P<val>[^"']+)(?P=q)""", re.IGNORECASE)


def _strip_inline_code_spans(line: str) -> str:
    """Replace CommonMark §6.1 backtick code spans with spaces so HTML scanning ignores them."""
    runs = [(m.start(), m.end() - m.start()) for m in re.finditer(r"`+", line)]
    spans: list[tuple[int, int]] = []
    idx = 0
    while idx < len(runs):
        start_pos, run_len = runs[idx]
        close_idx = idx + 1
        while close_idx < len(runs) and runs[close_idx][1] != run_len:
            close_idx += 1
        if close_idx < len(runs):
            spans.append((start_pos, runs[close_idx][0] + runs[close_idx][1]))
            idx = close_idx + 1
        else:
            idx += 1
    if not spans:
        return line
    parts: list[str] = []
    cur = 0
    for s, e in spans:
        parts.append(line[cur:s])
        parts.append(" ")
        cur = e
    parts.append(line[cur:])
    return "".join(parts)


def extract_markdown_anchors(md_text: str) -> set[str]:
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    fence_char = ""
    fence_len = 0
    in_html_comment = False
    for line in md_text.splitlines():
        m_fence = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if m_fence:
            marker = m_fence.group(1)
            if not fence_char:
                fence_char, fence_len = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and line[m_fence.end() :].strip() == "":
                fence_char, fence_len = "", 0
            continue
        if fence_char:
            continue
        if line.startswith("    ") or line.startswith("\t"):
            continue
        scan_line = _strip_inline_code_spans(line)
        # Strip HTML comments (single-line and multi-line) before scanning for <a id|name>.
        if in_html_comment:
            end_idx = scan_line.find("-->")
            if end_idx == -1:
                continue
            scan_line = scan_line[end_idx + 3 :]
            in_html_comment = False
        scan_line = re.sub(r"<!--.*?-->", "", scan_line)
        start_idx = scan_line.find("<!--")
        if start_idx != -1:
            scan_line = scan_line[:start_idx]
            in_html_comment = True
        for m_anchor in _HTML_ANCHOR_RE.finditer(scan_line):
            raw_id = m_anchor.group("val").strip().lower()
            if raw_id:
                anchors.add(raw_id)
        m = re.match(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if not m:
            continue
        base = github_heading_slug(m.group(1))
        if not base:
            continue
        seen = counts.get(base, 0)
        counts[base] = seen + 1
        anchors.add(base if seen == 0 else f"{base}-{seen}")
    return anchors



def _find_markers_outside_code_spans(
    line: str,
    pattern: re.Pattern[str],
) -> list[tuple[int, int, str, str]]:
    """Find pattern matches on a line outside CommonMark §6.1 backtick code spans."""
    runs = [(m.start(), m.end() - m.start()) for m in re.finditer(r"`+", line)]
    code_spans: list[tuple[int, int]] = []
    idx = 0
    while idx < len(runs):
        start_pos, run_len = runs[idx]
        close_idx = idx + 1
        while close_idx < len(runs) and runs[close_idx][1] != run_len:
            close_idx += 1
        if close_idx < len(runs):
            end_pos = runs[close_idx][0] + runs[close_idx][1]
            code_spans.append((start_pos, end_pos))
            idx = close_idx + 1
        else:
            idx += 1

    found: list[tuple[int, int, str, str]] = []
    for match in pattern.finditer(line):
        ms, me = match.start(), match.end()
        if any(cs <= ms < ce or cs < me <= ce for cs, ce in code_spans):
            continue
        found.append((ms, me, match.group(1), match.group(0)))
    return found


def _scan_markdown_markers(
    text: str,
    pattern: re.Pattern[str],
) -> list[tuple[int, int, str, str]]:
    """Scan Markdown text for markers outside fenced/indented code blocks and code spans."""
    markers: list[tuple[int, int, str, str]] = []
    offset = 0
    fence_char = ""
    fence_len = 0
    prev_blank = True
    in_indented_code = False

    for line in text.splitlines(keepends=True):
        if fence_char:
            m_close = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if (
                m_close
                and m_close.group(1)[0] == fence_char
                and len(m_close.group(1)) >= fence_len
                and line[m_close.end() :].strip() == ""
            ):
                fence_char, fence_len = "", 0
                prev_blank = False
            offset += len(line)
            continue

        if line.strip() == "":
            prev_blank = True
            offset += len(line)
            continue

        # CommonMark §4.4: 4-space or tab indented code blocks cannot interrupt a paragraph.
        if (prev_blank or in_indented_code) and (line.startswith("    ") or line.startswith("\t")):
            in_indented_code = True
            prev_blank = False
            offset += len(line)
            continue
        in_indented_code = False

        m_fence = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if m_fence:
            marker = m_fence.group(1)
            tail = line[m_fence.end() :]
            # CommonMark §4.5: backtick code fence info strings cannot contain backticks.
            if marker[0] == "`" and "`" in tail:
                for ms, me, token, raw_tag in _find_markers_outside_code_spans(line, pattern):
                    markers.append((offset + ms, offset + me, token, raw_tag))
                prev_blank = False
            else:
                fence_char, fence_len = marker[0], len(marker)
                prev_blank = False
            offset += len(line)
            continue

        for ms, me, token, raw_tag in _find_markers_outside_code_spans(line, pattern):
            markers.append((offset + ms, offset + me, token, raw_tag))
        prev_blank = False
        offset += len(line)

    return markers


def _has_control_char(val: Any) -> bool:
    return isinstance(val, str) and bool(re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]", val))

