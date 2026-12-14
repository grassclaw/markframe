"""Rich inline-span editorial SVG renderer for compiled Markdown paragraphs, quotes, and lists.

Zero third-party dependencies. Parses CommonMark inline spans (code chips, bold,
italic, strikethrough, and links), wraps tokens using cross-platform proportional
glyph metrics on an 820px inner layout, and renders dark/light GitHub-safe SVGs
wrapped in the standard markframe canvas/transparent surface.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from markframe.metrics import is_safe_url
from markframe.native import _flatten_single_line
from markframe.surface import resolve_surface, wrap_svg_surface

RICHTEXT_WIDTH = 820
_TEXT_SIZE = 13.8
_CODE_SIZE = 11.5
_LINE_HEIGHT = 23.0
_CHIP_PAD_X = 6.0
_CHIP_H = 20.0
_CHIP_GAP = 3.0

_XML_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")
_ESCAPABLE_ASCII = r"\`*_{}[]()#+-.!|~<>"

MeasureFn = Callable[..., float]
ColorFn = Callable[[dict[str, str], Optional[str], str], str]
EscFn = Callable[[str], str]


def _check_xml_safe(text: Any, label: str) -> None:
    if isinstance(text, str) and _XML_ILLEGAL_RE.search(text):
        raise ValueError(f"{label} contains XML-illegal control characters")


def _extract_plain_inline(text: str) -> str:
    """Flatten inline Markdown styling inside a link label to plain display text."""
    s = re.sub(r"`+([^`]+)`+", r"\1", text)
    s = re.sub(r"\*\*\*([^*]+)\*\*\*", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"__([^_]+)__", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"\1", s)
    s = re.sub(r"~~([^~]+)~~", r"\1", s)
    return _flatten_single_line(s)


def _skip_code_span(segment: str, pos: int) -> int:
    """If segment[pos] begins a closed CommonMark code span, return index after closing ticks; else -1."""
    n = len(segment)
    j = pos
    while j < n and segment[j] == "`":
        j += 1
    ticks = j - pos
    if ticks == 0:
        return -1
    k = j
    while k < n:
        if segment[k] == "`":
            m = k
            while m < n and segment[m] == "`":
                m += 1
            if m - k == ticks:
                return m
            k = m
        else:
            k += 1
    return -1


def _find_closing_delim(
    segment: str,
    start: int,
    delim: str,
    *,
    word_boundary: bool = False,
) -> int:
    """Find closing emphasis delimiter skipping backslash escapes, code spans, and nested inner runs."""
    n = len(segment)
    dlen = len(delim)
    i = start
    while i < n:
        ch = segment[i]
        if ch == "\\" and i + 1 < n and segment[i + 1] in _ESCAPABLE_ASCII:
            i += 2
            continue
        if ch == "`":
            after_code = _skip_code_span(segment, i)
            if after_code != -1:
                i = after_code
                continue
            while i < n and segment[i] == "`":
                i += 1
            continue
        # When scanning for single `*`, skip nested `**...**` spans cleanly.
        if delim == "*" and segment.startswith("**", i):
            inner_end = _find_closing_delim(segment, i + 2, "**")
            if inner_end != -1:
                i = inner_end + 2
                continue
        # When scanning for single `_`, skip nested `__...__` spans cleanly.
        if delim == "_" and segment.startswith("__", i):
            inner_end = _find_closing_delim(segment, i + 2, "__", word_boundary=True)
            if inner_end != -1:
                i = inner_end + 2
                continue
        if segment.startswith(delim, i):
            # For single `*`, do not match inside a `**` run; for `**`, do not match the start of `***` if trailing?
            if dlen == 1 and i + 1 < n and segment[i + 1] == delim:
                i += 2
                continue
            if i > start and not segment[i - 1].isspace():
                if not word_boundary or (i + dlen == n or not (segment[i + dlen].isalnum() or segment[i + dlen] == "_")):
                    return i
        i += 1
    return -1


def parse_inline_spans(text: str) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """Parse Markdown inline spans into typed tokens and extracted safe (label, url) links."""
    _check_xml_safe(text, "richtext")
    src = " ".join(text.splitlines()).strip()
    if not src:
        return [], []

    spans: list[dict[str, Any]] = []
    links: list[tuple[str, str]] = []
    seen_links: set[tuple[str, str]] = set()

    def _add_link(label: str, url: str) -> None:
        clean_url = url.strip()
        if is_safe_url(clean_url):
            key = (label, clean_url)
            if key not in seen_links:
                seen_links.add(key)
                links.append(key)

    def _parse_inner(segment: str, *, bold: bool = False, italic: bool = False, strike: bool = False) -> None:
        i = 0
        n = len(segment)
        buf: list[str] = []

        def _flush() -> None:
            if buf:
                joined = "".join(buf)
                buf.clear()
                if joined:
                    spans.append(
                        {
                            "kind": "text",
                            "text": joined,
                            "bold": bold,
                            "italic": italic,
                            "strike": strike,
                        }
                    )

        while i < n:
            ch = segment[i]

            # Backslash escape for ASCII punctuation.
            if ch == "\\" and i + 1 < n and segment[i + 1] in _ESCAPABLE_ASCII:
                buf.append(segment[i + 1])
                i += 2
                continue

            # CommonMark multi-backtick code span.
            if ch == "`":
                j = i
                while j < n and segment[j] == "`":
                    j += 1
                ticks = j - i
                after_code = _skip_code_span(segment, i)
                if after_code != -1:
                    _flush()
                    inner = segment[j : after_code - ticks]
                    if len(inner) >= 2 and inner.startswith(" ") and inner.endswith(" ") and inner.strip():
                        inner = inner[1:-1]
                    if inner:
                        spans.append({"kind": "code", "text": inner, "bold": bold})
                    i = after_code
                    continue
                buf.append(segment[i:j])
                i = j
                continue

            # Markdown inline link [label](url) (skip images ![alt](url); allow balanced parens in URLs).
            if ch == "[" and (i == 0 or segment[i - 1] != "!"):
                m_link = re.match(
                    r"\[((?:`[^`]*`|[^\[\]])+)\]\(((?:[^()\s]+|\([^()\s]*\))+)(?:\s+\"[^\"]*\")?\)",
                    segment[i:],
                )
                if m_link:
                    raw_label = m_link.group(1)
                    raw_url = m_link.group(2)
                    label = _extract_plain_inline(raw_label) or raw_url
                    _flush()
                    safe = is_safe_url(raw_url)
                    if safe:
                        _add_link(label, raw_url)
                        spans.append(
                            {
                                "kind": "link",
                                "text": label,
                                "url": raw_url.strip(),
                                "bold": bold,
                                "italic": italic,
                                "strike": strike,
                            }
                        )
                    else:
                        spans.append(
                            {
                                "kind": "text",
                                "text": label,
                                "bold": bold,
                                "italic": italic,
                                "strike": strike,
                            }
                        )
                    i += m_link.end()
                    continue

            # Bold + Italic (***...***).
            if segment.startswith("***", i) and not (bold and italic):
                if i + 3 < n and not segment[i + 3].isspace():
                    end = _find_closing_delim(segment, i + 3, "***")
                    if end != -1:
                        _flush()
                        _parse_inner(segment[i + 3 : end], bold=True, italic=True, strike=strike)
                        i = end + 3
                        continue

            # Bold (**...** or __...__ on word boundaries).
            if segment.startswith("**", i) and not bold:
                if i + 2 < n and not segment[i + 2].isspace():
                    end = _find_closing_delim(segment, i + 2, "**")
                    if end != -1:
                        _flush()
                        _parse_inner(segment[i + 2 : end], bold=True, italic=italic, strike=strike)
                        i = end + 2
                        continue

            if (
                segment.startswith("__", i)
                and not bold
                and (i == 0 or not (segment[i - 1].isalnum() or segment[i - 1] == "_"))
            ):
                if i + 2 < n and not segment[i + 2].isspace():
                    end = _find_closing_delim(segment, i + 2, "__", word_boundary=True)
                    if end != -1:
                        _flush()
                        _parse_inner(segment[i + 2 : end], bold=True, italic=italic, strike=strike)
                        i = end + 2
                        continue

            # Strikethrough (~~...~~).
            if segment.startswith("~~", i) and not strike:
                if i + 2 < n and not segment[i + 2].isspace():
                    end = _find_closing_delim(segment, i + 2, "~~")
                    if end != -1:
                        _flush()
                        _parse_inner(segment[i + 2 : end], bold=bold, italic=italic, strike=True)
                        i = end + 2
                        continue

            # Italic (*...* or _..._ on non-identifier boundaries).
            if ch == "*" and not italic and not segment.startswith("**", i):
                if i + 1 < n and not segment[i + 1].isspace():
                    end = _find_closing_delim(segment, i + 1, "*")
                    if end != -1:
                        _flush()
                        _parse_inner(segment[i + 1 : end], bold=bold, italic=True, strike=strike)
                        i = end + 1
                        continue

            if ch == "_" and not italic and (i == 0 or not (segment[i - 1].isalnum() or segment[i - 1] == "_")):
                if i + 1 < n and not segment[i + 1].isspace():
                    end = _find_closing_delim(segment, i + 1, "_", word_boundary=True)
                    if end != -1:
                        _flush()
                        _parse_inner(segment[i + 1 : end], bold=bold, italic=True, strike=strike)
                        i = end + 1
                        continue

            buf.append(ch)
            i += 1

        _flush()

    _parse_inner(src)
    return spans, links


def _split_long_token(
    text: str,
    max_px: float,
    font_size: float,
    *,
    family: str,
    bold: bool,
    measure_fn: MeasureFn,
) -> list[str]:
    """Split an unbreakable token cleanly so no piece ever exceeds max_px."""
    if measure_fn(text, font_size, family=family, bold=bold) <= max_px:
        return [text]
    chunks: list[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        if cur and measure_fn(cand, font_size, family=family, bold=bold) > max_px:
            chunks.append(cur)
            cur = ch
        else:
            cur = cand
    if cur:
        chunks.append(cur)
    return chunks or [text]


def _layout_spans(
    spans: list[dict[str, Any]],
    max_px: float,
    measure_fn: MeasureFn,
    *,
    text_size: float = _TEXT_SIZE,
    code_size: float = _CODE_SIZE,
) -> list[list[dict[str, Any]]]:
    """Pack typed inline spans into pixel-bounded visual lines without end-of-line word fusion."""
    tokens: list[dict[str, Any]] = []
    for sp_idx, sp in enumerate(spans):
        kind = sp["kind"]
        if kind == "code":
            inner_budget = max(40.0, max_px - 2 * _CHIP_PAD_X - 2 * _CHIP_GAP)
            for piece in _split_long_token(
                sp["text"],
                inner_budget,
                code_size,
                family="mono",
                bold=False,
                measure_fn=measure_fn,
            ):
                tw = measure_fn(piece, code_size, family="mono", bold=False)
                pill_w = tw + 2 * _CHIP_PAD_X
                tokens.append(
                    {
                        "kind": "code",
                        "text": piece,
                        "bold": bool(sp.get("bold")),
                        "pill_w": pill_w,
                        "w": pill_w + _CHIP_GAP,
                        "is_space": False,
                        "span_id": sp_idx,
                    }
                )
            continue

        bold = bool(sp.get("bold"))
        italic = bool(sp.get("italic"))
        strike = bool(sp.get("strike"))
        for part in re.findall(r"\s+|\S+", sp["text"]):
            if part.isspace():
                sw = measure_fn(" ", text_size, family="sans", bold=bold)
                tokens.append(
                    {
                        "kind": kind,
                        "text": " ",
                        "bold": bold,
                        "italic": italic,
                        "strike": strike,
                        "w": sw,
                        "is_space": True,
                        "span_id": sp_idx,
                    }
                )
            else:
                for piece in _split_long_token(
                    part,
                    max_px,
                    text_size,
                    family="sans",
                    bold=bold,
                    measure_fn=measure_fn,
                ):
                    pw = measure_fn(piece, text_size, family="sans", bold=bold)
                    tokens.append(
                        {
                            "kind": kind,
                            "text": piece,
                            "bold": bold,
                            "italic": italic,
                            "strike": strike,
                            "w": pw,
                            "is_space": False,
                            "span_id": sp_idx,
                        }
                    )

    # Greedy line packing holding pending whitespace until the next word fits on the same line.
    lines: list[list[dict[str, Any]]] = []
    cur_line: list[dict[str, Any]] = []
    cur_x = 0.0
    pending_space: dict[str, Any] | None = None

    for tok in tokens:
        if tok["is_space"]:
            if cur_line and pending_space is None:
                pending_space = tok
            continue

        space_w = float(pending_space["w"]) if pending_space is not None else 0.0
        extra_lead = _CHIP_GAP if (tok["kind"] == "code" and cur_line and pending_space is None) else 0.0
        needed = space_w + extra_lead + float(tok["w"])
        if cur_line and cur_x + needed > max_px:
            lines.append(cur_line)
            cur_line = []
            cur_x = 0.0
            pending_space = None
            extra_lead = 0.0

        if pending_space is not None:
            cur_line.append(dict(pending_space))
            cur_x += float(pending_space["w"])
            pending_space = None

        tok_copy = dict(tok)
        tok_copy["lead_gap"] = extra_lead
        cur_line.append(tok_copy)
        cur_x += extra_lead + float(tok["w"])

    if cur_line:
        lines.append(cur_line)
    return lines


def _render_token_line_svg(
    line: list[dict[str, Any]],
    *,
    start_x: float,
    baseline_y: float,
    p: dict[str, str],
    sans: str,
    mono: str,
    esc_fn: EscFn,
    text_color: str,
    code_color: str,
    link_color: str,
    text_size: float = _TEXT_SIZE,
    code_size: float = _CODE_SIZE,
) -> list[str]:
    """Emit crisp SVG <rect> + <text> primitives for one wrapped visual line."""
    # Merge adjacent identically-styled non-code runs only when the intervening space belongs
    # to the same span (so distinct links or strikethrough runs never visually fuse).
    merged: list[dict[str, Any]] = []
    pending_space: dict[str, Any] | None = None

    def _can_merge(prev: dict[str, Any], nxt: dict[str, Any], sep: dict[str, Any] | None) -> bool:
        if prev["kind"] == "code" or nxt["kind"] == "code":
            return False
        if (
            prev["kind"] != nxt["kind"]
            or prev.get("bold") != nxt.get("bold")
            or prev.get("italic") != nxt.get("italic")
            or prev.get("strike") != nxt.get("strike")
        ):
            return False
        if sep is None:
            return prev.get("span_id") == nxt.get("span_id") or prev["kind"] == "text"
        # For decorated spans (links or strikethrough), only merge across a space from the SAME span.
        if prev["kind"] == "link" or prev.get("strike"):
            return prev.get("span_id") == nxt.get("span_id") == sep.get("span_id")
        return True

    for tok in line:
        if tok.get("is_space"):
            pending_space = tok
            continue
        if merged and _can_merge(merged[-1], tok, pending_space):
            if pending_space is not None:
                merged[-1]["text"] += " "
                merged[-1]["w"] += float(pending_space["w"])
                pending_space = None
            merged[-1]["text"] += tok["text"]
            merged[-1]["w"] += float(tok["w"])
        else:
            item = dict(tok)
            pre = float(pending_space["w"]) if pending_space is not None else 0.0
            item["pre_gap"] = pre + float(tok.get("lead_gap", 0.0))
            pending_space = None
            merged.append(item)

    out: list[str] = []
    x = start_x
    for tok in merged:
        x += float(tok.get("pre_gap", 0.0))
        kind = tok["kind"]
        if kind == "code":
            pill_w = float(tok["pill_w"])
            ry = baseline_y - 14.2
            out.append(
                f'  <rect x="{x:.1f}" y="{ry:.1f}" width="{pill_w:.1f}" height="{_CHIP_H:.1f}" '
                f'rx="4.5" fill="{p["chip"]}" stroke="{p["border"]}"/>'
            )
            cx = x + pill_w / 2.0
            fw = ' font-weight="600"' if tok.get("bold") else ""
            # Preserve leading, trailing, and consecutive spaces in inline code chips.
            code_escaped = esc_fn(tok["text"]).replace(" ", "&#160;")
            out.append(
                f'  <text x="{cx:.1f}" y="{baseline_y - 0.5:.1f}" text-anchor="middle" fill="{code_color}" '
                f'font-family="{mono}" font-size="{code_size:.1f}"{fw}>{code_escaped}</text>'
            )
            x += float(tok["w"])
            continue

        fill = link_color if kind == "link" else (p["fg"] if tok.get("bold") else text_color)
        attrs = [
            f'x="{x:.1f}"',
            f'y="{baseline_y:.1f}"',
            f'fill="{fill}"',
            f'font-family="{sans}"',
            f'font-size="{text_size:.1f}"',
        ]
        if tok.get("bold"):
            attrs.append('font-weight="600"')
        if tok.get("italic"):
            attrs.append('font-style="italic"')
        if tok.get("strike") and kind == "link":
            attrs.append('text-decoration="underline line-through"')
        elif tok.get("strike"):
            attrs.append('text-decoration="line-through"')
        elif kind == "link":
            attrs.append('text-decoration="underline"')
        out.append(f'  <text {" ".join(attrs)}>{esc_fn(tok["text"])}</text>')
        x += float(tok["w"])
    return out


def render_richtext_paragraph_svg(
    text: str,
    p: dict[str, str],
    *,
    sans: str,
    mono: str,
    measure_fn: MeasureFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
    blockquote: bool = False,
    accent: Optional[str] = None,
    surface: Optional[str] = None,
) -> tuple[str, list[tuple[str, str]]]:
    """Render a Markdown paragraph or blockquote with inline code chips to an 820px/860px SVG."""
    _check_xml_safe(text, "richtext.paragraph")
    effective_surface = resolve_surface({}, default_surface=surface, field="richtext.surface")
    spans, links = parse_inline_spans(text)
    if not spans:
        raise ValueError("richtext paragraph cannot be empty")

    acc = color_fn(p, accent, "blue" if blockquote else "cyan")
    code_color = color_fn(p, None, "cyan")
    link_color = color_fn(p, None, "blue")

    start_x = 20.0 if blockquote else 0.0
    max_w = RICHTEXT_WIDTH - (34.0 if blockquote else 0.0)
    lines = _layout_spans(spans, max_w, measure_fn)

    pad_top = 12.0 if blockquote else 4.0
    pad_bot = 12.0 if blockquote else 4.0
    content_h = len(lines) * _LINE_HEIGHT
    h = int(round(pad_top + content_h + pad_bot))

    parts: list[str] = []
    if blockquote:
        parts.append(
            f'  <rect x="0" y="0" width="{RICHTEXT_WIDTH}" height="{h}" rx="7" '
            f'fill="{p["subcard"]}" stroke="{p["border"]}" stroke-opacity="0.7"/>'
        )
        parts.append(f'  <rect x="0" y="0" width="3" height="{h}" rx="1.5" fill="{acc}"/>')

    text_color = p["muted"] if blockquote else p["fg"]
    for idx, line in enumerate(lines):
        by = pad_top + 16.0 + idx * _LINE_HEIGHT
        parts.extend(
            _render_token_line_svg(
                line,
                start_x=start_x,
                baseline_y=by,
                p=p,
                sans=sans,
                mono=mono,
                esc_fn=esc_fn,
                text_color=text_color,
                code_color=code_color,
                link_color=link_color,
            )
        )

    svg = wrap_svg_surface(
        "\n".join(parts),
        RICHTEXT_WIDTH,
        h,
        p,
        surface=effective_surface,
        pad_x=20,
        pad_y=12,
    )
    return svg, links


def render_richtext_list_svg(
    items: list[str],
    p: dict[str, str],
    *,
    sans: str,
    mono: str,
    measure_fn: MeasureFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
    ordered: bool = False,
    accent: Optional[str] = None,
    surface: Optional[str] = None,
) -> tuple[str, list[tuple[str, str]]]:
    """Render a Markdown bullet or numbered list with inline code chips to an 820px/860px SVG."""
    if not items:
        raise ValueError("richtext list requires at least one item")
    effective_surface = resolve_surface({}, default_surface=surface, field="richtext.surface")

    marker_cycle = ("cyan", "teal", "blue", "violet")
    code_color = color_fn(p, None, "cyan")
    link_color = color_fn(p, None, "blue")

    start_x = 30.0 if ordered else 20.0
    max_w = RICHTEXT_WIDTH - start_x

    all_links: list[tuple[str, str]] = []
    seen_links: set[tuple[str, str]] = set()
    laid_out_items: list[list[list[dict[str, Any]]]] = []
    for idx, raw_item in enumerate(items):
        _check_xml_safe(raw_item, f"richtext.items[{idx}]")
        spans, item_links = parse_inline_spans(raw_item)
        if not spans:
            continue
        for lnk in item_links:
            if lnk not in seen_links:
                seen_links.add(lnk)
                all_links.append(lnk)
        laid_out_items.append(_layout_spans(spans, max_w, measure_fn))

    if not laid_out_items:
        raise ValueError("richtext list contains no non-empty items")

    item_gap = 8.0
    y = 4.0
    parts: list[str] = []
    for idx, lines in enumerate(laid_out_items):
        acc = color_fn(p, accent, marker_cycle[idx % len(marker_cycle)])
        first_by = y + 16.0
        if ordered:
            parts.append(
                f'  <text x="0" y="{first_by:.1f}" fill="{acc}" font-family="{mono}" '
                f'font-size="11.5" font-weight="700">{idx + 1:02d}</text>'
            )
        else:
            parts.append(f'  <circle cx="7" cy="{first_by - 4.2:.1f}" r="3" fill="{acc}"/>')

        for li, line in enumerate(lines):
            by = first_by + li * _LINE_HEIGHT
            parts.extend(
                _render_token_line_svg(
                    line,
                    start_x=start_x,
                    baseline_y=by,
                    p=p,
                    sans=sans,
                    mono=mono,
                    esc_fn=esc_fn,
                    text_color=p["fg"],
                    code_color=code_color,
                    link_color=link_color,
                )
            )
        y += len(lines) * _LINE_HEIGHT + item_gap

    h = int(round(max(28.0, y - item_gap + 4.0)))
    svg = wrap_svg_surface(
        "\n".join(parts),
        RICHTEXT_WIDTH,
        h,
        p,
        surface=effective_surface,
        pad_x=20,
        pad_y=12,
    )
    return svg, all_links
