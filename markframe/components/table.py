"""Generative Markdown-outwards `table` component for markframe.

Variants:
  - booktabs: editorial LaTeX/Tufte monograph table (default)
  - spec:     editorial spec sheet with quiet recessed header strip and 2-line lead cells
  - matrix:   benchmark/comparison matrix with column spanners, highlight rows, and Tufte micro-bars
  - native:   pure GitHub-Flavored Markdown pipe table (zero SVGs emitted)
"""

from __future__ import annotations

import math
from typing import Any, Callable, Optional

from markframe.native import (
    _clean_md_cell,
    _escape_md_label,
    _escape_sub_text,
    _flatten_single_line,
    _md_link,
    _md_table_code_span,
    _safe_md_url,
)
from markframe.registry import get_component, resolve_variant
from markframe.surface import resolve_surface, validate_surface, wrap_svg_surface

TABLE_WIDTH = 820
TABLE_VARIANTS = get_component("table").variants
TABLE_ALIGNS = ("left", "center", "right")
TABLE_STYLES = ("sans", "mono", "bold", "muted", "dim", "status", "delta")
TABLE_BAR_W = 88
TABLE_BAR_GAP = 12
TABLE_COL_GAP = 20

MeasureFn = Callable[..., float]
ColorFn = Callable[[dict[str, str], Optional[str], str], str]
EscFn = Callable[[str], str]
SafeUrlFn = Callable[[str], bool]


def _normalize_column(raw: Any) -> Optional[dict[str, Any]]:
    if isinstance(raw, str):
        label = raw.strip()
        return {"label": label, "align": "left", "style": "sans", "width": None}
    if not isinstance(raw, dict):
        return None
    align = str(raw.get("align") or "left").strip().lower()
    style = str(raw.get("style") or "sans").strip().lower()
    width = raw.get("width")
    return {
        "label": str(raw.get("label") or "").strip(),
        "align": align,
        "style": style,
        "width": width,
    }


def _normalize_cell(raw: Any, col: dict[str, Any]) -> Optional[dict[str, Any]]:
    if isinstance(raw, (str, int, float)) and not isinstance(raw, bool):
        text = str(raw).strip()
        return {
            "text": text,
            "sub": "",
            "accent": None,
            "dot": col["style"] == "status" and bool(text),
            "badge": False,
            "bar": None,
            "bar_accent": None,
            "url": None,
        }
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("text") or "").strip()
    bar = raw.get("bar")
    badge = bool(raw.get("badge", False)) if bar is None else False
    if bar is not None:
        dot = False
    elif "dot" in raw:
        dot = bool(raw["dot"])
    else:
        dot = (col["style"] == "status") and not badge and bool(text)
    return {
        "text": text,
        "sub": str(raw.get("sub") or "").strip(),
        "accent": raw.get("accent"),
        "dot": dot,
        "badge": badge,
        "bar": bar,
        "bar_accent": raw.get("bar_accent"),
        "url": raw.get("url"),
    }


def _normalize_row(raw: Any, cols: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if isinstance(raw, list):
        raw_cells = raw
        highlight = False
        summary = False
    elif isinstance(raw, dict):
        raw_cells = raw.get("cells")
        if not isinstance(raw_cells, list):
            return None
        highlight = bool(raw.get("highlight", False))
        summary = bool(raw.get("summary", False))
    else:
        return None
    if len(raw_cells) != len(cols):
        return None
    cells: list[dict[str, Any]] = []
    for raw_c, col in zip(raw_cells, cols):
        norm = _normalize_cell(raw_c, col)
        if norm is None:
            return None
        cells.append(norm)
    return {"cells": cells, "highlight": highlight, "summary": summary}


def _cell_font_spec(col: dict[str, Any], cell: dict[str, Any], row: dict[str, Any]) -> tuple[float, str, bool]:
    style = col["style"]
    if cell["bar"] is None and cell["badge"]:
        return 10.5, "mono", True
    if style == "status":
        return 11.5, "mono", True
    if style in ("mono", "delta"):
        return 12.5, "mono", (style == "delta" or bool(cell["sub"]) or row["highlight"] or row["summary"])
    if style == "dim":
        return 11.5, "mono", False
    if style == "bold" or row["highlight"] or row["summary"]:
        return 13.5, "sans", True
    return 13.5, "sans", False


def _measure_cell_width(cell: dict[str, Any], col: dict[str, Any], row: dict[str, Any], measure_fn: MeasureFn) -> float:
    size, fam, bold = _cell_font_spec(col, cell, row)
    main_w = measure_fn(cell["text"], size, family=fam, bold=bold) if cell["text"] else 0.0
    if cell["bar"] is not None:
        main_w = (main_w + TABLE_BAR_GAP + TABLE_BAR_W) if main_w > 0 else float(TABLE_BAR_W)
    elif cell["badge"] and cell["text"]:
        main_w = max(68.0, main_w + 22.0)
    elif cell["dot"] and cell["text"]:
        main_w += 14.0
    sub_w = measure_fn(cell["sub"], 11.5, family="sans") if cell["sub"] else 0.0
    return max(main_w, sub_w)


def _compute_column_layout(
    cols: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    variant: str,
    measure_fn: MeasureFn,
) -> tuple[int, list[int], list[int], list[float], int]:
    """Compute deterministic (pad_x, col_x, col_w, need_w, budget_w) for 820px table."""
    ncols = len(cols)
    has_highlight = any(r["highlight"] for r in rows)
    pad_x = 14 if (variant == "spec" or has_highlight) else 0
    usable_w = TABLE_WIDTH - 2 * pad_x
    budget_w = usable_w - TABLE_COL_GAP * (ncols - 1)

    need_w: list[float] = []
    for ci, col in enumerate(cols):
        hdr_w = measure_fn(col["label"].upper(), 10.5, family="mono", bold=True, letter_spacing=1.0)
        max_cell_w = 0.0
        for row in rows:
            cell = row["cells"][ci]
            cw = _measure_cell_width(cell, col, row, measure_fn)
            if cw > max_cell_w:
                max_cell_w = cw
        need_w.append(max(hdr_w, max_cell_w, 36.0))

    col_w: list[int] = [0] * ncols
    flex_indices: list[int] = []
    used = 0
    for ci, col in enumerate(cols):
        if col["width"] is not None and isinstance(col["width"], int) and not isinstance(col["width"], bool):
            col_w[ci] = col["width"]
            used += col["width"]
        else:
            base = math.ceil(round(need_w[ci], 6))
            col_w[ci] = base
            used += base
            flex_indices.append(ci)

    slack = budget_w - used
    if slack > 0 and flex_indices:
        weights = [0.6 if cols[ci]["align"] == "right" else 1.8 for ci in flex_indices]
        total_wt = sum(weights)
        distributed = 0
        for idx_pos, ci in enumerate(flex_indices):
            if idx_pos == len(flex_indices) - 1:
                add = slack - distributed
            else:
                add = int(slack * (weights[idx_pos] / total_wt))
            col_w[ci] += add
            distributed += add

    col_x: list[int] = []
    cur_x = pad_x
    for ci in range(ncols):
        col_x.append(cur_x)
        cur_x += col_w[ci] + TABLE_COL_GAP

    return pad_x, col_x, col_w, need_w, budget_w


def derive_table_alt(table: dict[str, Any]) -> str:
    raw_alt = table.get("alt")
    if isinstance(raw_alt, str) and raw_alt.strip():
        return raw_alt.strip()
    raw_caption = table.get("caption")
    if isinstance(raw_caption, str) and raw_caption.strip():
        return raw_caption.strip()
    raw_cols = table.get("columns")
    labels: list[str] = []
    if isinstance(raw_cols, list):
        for raw in raw_cols:
            col = _normalize_column(raw)
            if col and col["label"]:
                labels.append(col["label"])
    row_count = len(table["rows"]) if isinstance(table.get("rows"), list) else 0
    if labels:
        return f"Table ({row_count} rows) -- {', '.join(labels)}"
    return "Table"


def collect_table_urls(table: Any, prefix: str) -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if not isinstance(table, dict):
        return urls
    if table.get("url"):
        urls.append((f"{prefix}.url", str(table["url"])))
    raw_rows = table.get("rows")
    if isinstance(raw_rows, list):
        for ri, raw_row in enumerate(raw_rows):
            raw_cells = raw_row if isinstance(raw_row, list) else (raw_row.get("cells") if isinstance(raw_row, dict) else None)
            if not isinstance(raw_cells, list):
                continue
            for ci, cell in enumerate(raw_cells):
                if isinstance(cell, dict) and cell.get("url"):
                    urls.append((f"{prefix}.rows[{ri}][{ci}].url", str(cell["url"])))
    return urls


def _is_valid_bar(bar: Any) -> bool:
    if isinstance(bar, bool) or not isinstance(bar, (int, float)):
        return False
    return math.isfinite(bar) and 0.0 <= float(bar) <= 1.0


def validate_table_layout(
    table: Any,
    prefix: str,
    errors: list[str],
    *,
    measure_fn: MeasureFn,
    is_safe_url_fn: SafeUrlFn,
) -> None:
    if not isinstance(table, dict):
        errors.append(f"{prefix} must be an object")
        return

    try:
        variant = resolve_variant("table", table)
    except ValueError as exc:
        msg = str(exc)
        errors.append(f"{prefix}.{msg[len('table.'):]}" if msg.startswith("table.") else f"{prefix}: {msg}")
        return

    if table.get("url") and not is_safe_url_fn(str(table["url"])):
        errors.append(f"{prefix}.url uses disallowed URL scheme: {table['url']!r}")
    if table.get("alt") is not None and not isinstance(table["alt"], str):
        errors.append(f"{prefix}.alt must be a string")
    try:
        validate_surface(table.get("surface"), field=f"{prefix}.surface")
    except ValueError as exc:
        errors.append(str(exc))

    raw_cols = table.get("columns")
    if not isinstance(raw_cols, list) or len(raw_cols) < 2 or len(raw_cols) > 6:
        count = len(raw_cols) if isinstance(raw_cols, list) else type(raw_cols).__name__
        errors.append(f"{prefix}.columns must have 2 to 6 columns, got {count}")
        return

    cols: list[dict[str, Any]] = []
    col_struct_ok = True
    for ci, raw_c in enumerate(raw_cols):
        col = _normalize_column(raw_c)
        if col is None:
            errors.append(f"{prefix}.columns[{ci}] must be a string or object")
            col_struct_ok = False
            continue
        if not col["label"]:
            errors.append(f"{prefix}.columns[{ci}].label is required")
            col_struct_ok = False
        if col["align"] not in TABLE_ALIGNS:
            errors.append(f"{prefix}.columns[{ci}].align {col['align']!r} invalid; expected left, center, or right")
            col_struct_ok = False
        if col["style"] not in TABLE_STYLES:
            valid = ", ".join(TABLE_STYLES)
            errors.append(f"{prefix}.columns[{ci}].style {col['style']!r} invalid; expected one of: {valid}")
            col_struct_ok = False
        if col["width"] is not None:
            if not isinstance(col["width"], int) or isinstance(col["width"], bool) or col["width"] < 40 or col["width"] > 780:
                errors.append(f"{prefix}.columns[{ci}].width must be an integer between 40 and 780")
                col_struct_ok = False
        cols.append(col)

    raw_rows = table.get("rows")
    if not isinstance(raw_rows, list) or len(raw_rows) < 1 or len(raw_rows) > 20:
        count = len(raw_rows) if isinstance(raw_rows, list) else type(raw_rows).__name__
        errors.append(f"{prefix}.rows must have 1 to 20 rows, got {count}")
        return

    if not col_struct_ok:
        return

    rows: list[dict[str, Any]] = []
    row_struct_ok = True
    for ri, raw_r in enumerate(raw_rows):
        if isinstance(raw_r, list):
            raw_cells = raw_r
        elif isinstance(raw_r, dict) and isinstance(raw_r.get("cells"), list):
            raw_cells = raw_r["cells"]
        else:
            errors.append(f"{prefix}.rows[{ri}] must be a list of cells or object with 'cells'")
            row_struct_ok = False
            continue
        if len(raw_cells) != len(cols):
            errors.append(f"{prefix}.rows[{ri}] has {len(raw_cells)} cell(s), expected {len(cols)}")
            row_struct_ok = False
            continue
        for ci, raw_cell in enumerate(raw_cells):
            if isinstance(raw_cell, dict):
                if raw_cell.get("url") and not is_safe_url_fn(str(raw_cell["url"])):
                    errors.append(f"{prefix}.rows[{ri}][{ci}].url uses disallowed URL scheme: {raw_cell['url']!r}")
                bar = raw_cell.get("bar")
                if bar is not None and not _is_valid_bar(bar):
                    errors.append(f"{prefix}.rows[{ri}][{ci}].bar must be a finite number between 0.0 and 1.0")
                    row_struct_ok = False
        norm_row = _normalize_row(raw_r, cols)
        if norm_row is None:
            errors.append(f"{prefix}.rows[{ri}] contains an invalid cell (expected string or object)")
            row_struct_ok = False
            continue
        rows.append(norm_row)

    groups = table.get("groups")
    parsed_groups: list[dict[str, Any]] = []
    if groups is not None:
        if not isinstance(groups, list):
            errors.append(f"{prefix}.groups must be a list of column group spanners")
            row_struct_ok = False
        else:
            covered: set[int] = set()
            for gi, grp in enumerate(groups):
                if not isinstance(grp, dict):
                    errors.append(f"{prefix}.groups[{gi}] must be an object")
                    row_struct_ok = False
                    continue
                glabel = str(grp.get("label") or "").strip()
                gstart = grp.get("start")
                gend = grp.get("end")
                if not glabel:
                    errors.append(f"{prefix}.groups[{gi}].label is required")
                    row_struct_ok = False
                if (
                    isinstance(gstart, bool)
                    or isinstance(gend, bool)
                    or not isinstance(gstart, int)
                    or not isinstance(gend, int)
                    or gstart < 0
                    or gend >= len(cols)
                    or gstart > gend
                ):
                    errors.append(
                        f"{prefix}.groups[{gi}] start/end ({gstart!r}, {gend!r}) out of column range 0..{len(cols) - 1}"
                    )
                    row_struct_ok = False
                    continue
                span = set(range(gstart, gend + 1))
                if covered & span:
                    errors.append(f"{prefix}.groups[{gi}] overlaps an earlier column group")
                    row_struct_ok = False
                covered |= span
                parsed_groups.append({"label": glabel, "start": gstart, "end": gend})

    # Native GFM tables wrap freely in Markdown -- skip SVG pixel bounds checks.
    if variant == "native" or not row_struct_ok:
        return

    pad_x, col_x, col_w, need_w, budget_w = _compute_column_layout(cols, rows, variant, measure_fn)
    total_allocated = sum(col_w)
    if total_allocated > budget_w:
        errors.append(
            f"{prefix} columns overflow {TABLE_WIDTH}px table budget ({total_allocated}px > {budget_w}px)"
        )
    for ci, col in enumerate(cols):
        if col_w[ci] + 1e-6 < need_w[ci]:
            errors.append(
                f"{prefix}.columns[{ci}] ({col['label']!r}) width {col_w[ci]}px is narrower than content ({need_w[ci]:.0f}px)"
            )

    for gi, grp in enumerate(parsed_groups):
        span_w = (col_x[grp["end"]] + col_w[grp["end"]]) - col_x[grp["start"]]
        gw = measure_fn(grp["label"].upper(), 9.5, family="mono", bold=True, letter_spacing=1.0)
        if gw > span_w:
            errors.append(f"{prefix}.groups[{gi}].label overflows spanner ({gw:.0f}px > {span_w}px)")

    caption = str(table.get("caption") or "").strip()
    if caption:
        cw = measure_fn(caption, 10.0, family="mono", letter_spacing=0.4)
        if cw > TABLE_WIDTH - 2 * pad_x:
            errors.append(f"{prefix}.caption overflows table width ({cw:.0f}px > {TABLE_WIDTH - 2 * pad_x}px)")


def render_table_native(table: dict[str, Any]) -> str:
    """Render a table spec as clean, idiomatic GitHub-Flavored Markdown."""
    raw_cols = table.get("columns")
    raw_rows = table.get("rows")
    if not isinstance(raw_cols, list) or len(raw_cols) < 2:
        raise ValueError("table requires 2 to 6 columns")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ValueError("table requires 1 to 20 rows")

    cols: list[dict[str, Any]] = []
    for ci, raw_c in enumerate(raw_cols):
        col = _normalize_column(raw_c)
        if col is None or not col["label"]:
            raise ValueError(f"table.columns[{ci}] requires a non-empty label")
        cols.append(col)

    rows: list[dict[str, Any]] = []
    for ri, raw_r in enumerate(raw_rows):
        row = _normalize_row(raw_r, cols)
        if row is None:
            raise ValueError(f"table.rows[{ri}] does not match column count ({len(cols)})")
        rows.append(row)

    headers = [_clean_md_cell(c["label"]) for c in cols]
    align_map = {"left": ":---", "center": ":---:", "right": "---:"}
    seps = [align_map.get(c["align"], ":---") for c in cols]

    md_lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(seps) + " |",
    ]
    for row in rows:
        formatted: list[str] = []
        for cell, col in zip(row["cells"], cols):
            safe_url = _safe_md_url(cell["url"])
            raw_text = _flatten_single_line(cell["text"])
            if raw_text and col["style"] in ("mono", "dim") and not safe_url:
                piece = _md_table_code_span(raw_text)
            else:
                txt = _clean_md_cell(raw_text)
                if txt and (col["style"] == "bold" or row["highlight"] or row["summary"]):
                    piece = f"**{txt}**"
                else:
                    piece = txt
                if safe_url and txt:
                    piece = f"[{_escape_md_label(piece)}]({safe_url})"
            if cell["sub"]:
                sub = _clean_md_cell(cell["sub"])
                piece = f"{piece} ({sub})" if piece else sub
            formatted.append(piece)
        md_lines.append("| " + " | ".join(formatted) + " |")

    caption = _escape_sub_text(table.get("caption"))
    if caption:
        md_lines.append("")
        md_lines.append(f"<sub>{_md_link(caption, table.get('url'))}</sub>")
    return "\n".join(md_lines)


def render_table_svg(
    table: dict[str, Any],
    p: dict[str, str],
    *,
    sans: str,
    mono: str,
    measure_fn: MeasureFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
    surface: Optional[str] = None,
) -> str:
    """Render a Markdown-outwards SVG table (booktabs, spec, or matrix)."""
    variant = resolve_variant("table", table)
    if variant not in ("booktabs", "spec", "matrix"):
        raise ValueError(f"render_table_svg supports booktabs, spec, or matrix, got {variant!r}")
    effective_surface = resolve_surface(table, default_surface=surface, field="table.surface")

    raw_cols = table.get("columns")
    raw_rows = table.get("rows")
    if not isinstance(raw_cols, list) or len(raw_cols) < 2 or len(raw_cols) > 6:
        raise ValueError("table requires 2 to 6 columns")
    if not isinstance(raw_rows, list) or len(raw_rows) < 1 or len(raw_rows) > 20:
        raise ValueError("table requires 1 to 20 rows")

    cols: list[dict[str, Any]] = []
    for ci, raw_c in enumerate(raw_cols):
        col = _normalize_column(raw_c)
        if col is None or not col["label"]:
            raise ValueError(f"table.columns[{ci}] requires a non-empty label")
        if col["align"] not in TABLE_ALIGNS:
            raise ValueError(f"table.columns[{ci}].align {col['align']!r} invalid")
        if col["style"] not in TABLE_STYLES:
            raise ValueError(f"table.columns[{ci}].style {col['style']!r} invalid")
        if col["width"] is not None:
            if not isinstance(col["width"], int) or isinstance(col["width"], bool) or col["width"] < 40 or col["width"] > 780:
                raise ValueError(f"table.columns[{ci}].width must be an integer between 40 and 780")
        cols.append(col)

    rows: list[dict[str, Any]] = []
    for ri, raw_r in enumerate(raw_rows):
        row = _normalize_row(raw_r, cols)
        if row is None:
            raise ValueError(f"table.rows[{ri}] invalid or does not match {len(cols)} columns")
        rows.append(row)

    groups: list[dict[str, Any]] = []
    if table.get("groups") is not None:
        if not isinstance(table["groups"], list):
            raise ValueError("table.groups must be a list")
        covered: set[int] = set()
        for gi, grp in enumerate(table["groups"]):
            if not isinstance(grp, dict) or not str(grp.get("label") or "").strip():
                raise ValueError(f"table.groups[{gi}] requires a non-empty 'label'")
            gstart = grp.get("start")
            gend = grp.get("end")
            if (
                isinstance(gstart, bool)
                or isinstance(gend, bool)
                or not isinstance(gstart, int)
                or not isinstance(gend, int)
                or gstart < 0
                or gend >= len(cols)
                or gstart > gend
            ):
                raise ValueError(f"table.groups[{gi}] start/end out of column range")
            span = set(range(gstart, gend + 1))
            if covered & span:
                raise ValueError(f"table.groups[{gi}] overlaps an earlier group")
            covered |= span
            groups.append({"label": str(grp["label"]).strip(), "start": gstart, "end": gend})

    pad_x, col_x, col_w, _, _ = _compute_column_layout(cols, rows, variant, measure_fn)
    has_groups = bool(groups)
    parts: list[str] = []

    def _anchor_and_x(ci: int) -> tuple[str, float]:
        al = cols[ci]["align"]
        if al == "right":
            return "end", float(col_x[ci] + col_w[ci])
        if al == "center":
            return "middle", col_x[ci] + col_w[ci] / 2.0
        return "start", float(col_x[ci])

    if variant == "spec":
        y_hdr_top = 26 if has_groups else 0
        if has_groups:
            for grp in groups:
                gx1 = col_x[grp["start"]]
                gx2 = col_x[grp["end"]] + col_w[grp["end"]]
                gcx = (gx1 + gx2) / 2.0
                parts.append(
                    f'  <text x="{gcx:.1f}" y="14" text-anchor="middle" fill="{p["dim"]}" '
                    f'font-family="{mono}" font-size="9.5" font-weight="600" letter-spacing="1.0">'
                    f'{esc_fn(grp["label"].upper())}</text>'
                )
                parts.append(
                    f'  <line x1="{gx1}" y1="20.5" x2="{gx2}" y2="20.5" stroke="{p["border"]}" stroke-width="1"/>'
                )
        parts.append(
            f'  <rect x="0.5" y="{y_hdr_top + 0.5}" width="{TABLE_WIDTH - 1}" height="34" rx="6" '
            f'fill="{p["subcard"]}" stroke="{p["border"]}"/>'
        )
        y_hdr_txt = y_hdr_top + 21
        for ci, col in enumerate(cols):
            anchor, hx = _anchor_and_x(ci)
            parts.append(
                f'  <text x="{hx:.1f}" y="{y_hdr_txt}" text-anchor="{anchor}" fill="{p["muted"]}" '
                f'font-family="{mono}" font-size="10.5" font-weight="600" letter-spacing="1.0">'
                f'{esc_fn(col["label"].upper())}</text>'
            )
        y_cur = y_hdr_top + 38
    else:
        parts.append(
            f'  <line x1="0" y1="0.75" x2="{TABLE_WIDTH}" y2="0.75" '
            f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
        )
        parts.append(f'  <rect x="0" y="0" width="32" height="2" fill="{p["cyan"]}"/>')
        if has_groups:
            for grp in groups:
                gx1 = col_x[grp["start"]]
                gx2 = col_x[grp["end"]] + col_w[grp["end"]]
                gcx = (gx1 + gx2) / 2.0
                parts.append(
                    f'  <text x="{gcx:.1f}" y="18" text-anchor="middle" fill="{p["dim"]}" '
                    f'font-family="{mono}" font-size="9.5" font-weight="600" letter-spacing="1.0">'
                    f'{esc_fn(grp["label"].upper())}</text>'
                )
                parts.append(
                    f'  <line x1="{gx1}" y1="25.5" x2="{gx2}" y2="25.5" stroke="{p["border_light"]}" stroke-width="1"/>'
                )
            y_hdr_txt = 45
            y_mid = 56
        else:
            y_hdr_txt = 24
            y_mid = 35
        for ci, col in enumerate(cols):
            anchor, hx = _anchor_and_x(ci)
            parts.append(
                f'  <text x="{hx:.1f}" y="{y_hdr_txt}" text-anchor="{anchor}" fill="{p["dim"]}" '
                f'font-family="{mono}" font-size="10.5" font-weight="600" letter-spacing="1.0">'
                f'{esc_fn(col["label"].upper())}</text>'
            )
        parts.append(
            f'  <line x1="0" y1="{y_mid + 0.5}" x2="{TABLE_WIDTH}" y2="{y_mid + 0.5}" '
            f'stroke="{p["border_light"]}" stroke-width="1"/>'
        )
        y_cur = y_mid + 1

    for ri, row in enumerate(rows):
        row_has_sub = any(bool(c["sub"]) for c in row["cells"])
        row_h = 58 if row_has_sub else 42
        y0 = y_cur

        if row["highlight"]:
            hy = y0 if ri == 0 else (y0 + 1)
            hh = row_h if ri == 0 else (row_h - 1)
            parts.append(
                f'  <rect x="0" y="{hy}" width="{TABLE_WIDTH}" height="{hh}" '
                f'fill="{p["cyan"]}" fill-opacity="0.08"/>'
            )
            parts.append(f'  <rect x="0" y="{hy}" width="2.5" height="{hh}" fill="{p["cyan"]}"/>')

        if ri > 0:
            if row["summary"]:
                parts.append(
                    f'  <line x1="0" y1="{y0 + 0.5}" x2="{TABLE_WIDTH}" y2="{y0 + 0.5}" '
                    f'stroke="{p["border_light"]}" stroke-width="1"/>'
                )
            else:
                parts.append(
                    f'  <line x1="0" y1="{y0 + 0.5}" x2="{TABLE_WIDTH}" y2="{y0 + 0.5}" '
                    f'stroke="{p["border"]}" stroke-opacity="0.55" stroke-width="1"/>'
                )

        for ci, (cell, col) in enumerate(zip(row["cells"], cols)):
            txt = cell["text"]
            sub = cell["sub"]
            if not txt and not sub and cell["bar"] is None:
                continue

            size, fam_key, bold = _cell_font_spec(col, cell, row)
            font_fam = mono if fam_key == "mono" else sans
            weight = "700" if (bold and fam_key == "sans") else ("600" if bold else "400")

            default_tok = "fg"
            if col["style"] == "muted":
                default_tok = "muted"
            elif col["style"] == "dim":
                default_tok = "dim"
            elif col["style"] in ("status", "delta"):
                default_tok = "teal"
            fill = color_fn(p, cell["accent"], default_tok)

            cx0 = col_x[ci]
            cw = col_w[ci]
            cx_right = cx0 + cw
            cx_mid = cx0 + cw / 2.0
            y_txt = (y0 + 24) if sub else (y0 + row_h // 2 + 5)

            if cell["bar"] is not None:
                bar_raw = cell["bar"]
                if not _is_valid_bar(bar_raw):
                    raise ValueError(f"table.rows[{ri}][{ci}].bar must be a finite number between 0.0 and 1.0")
                bar_val = float(bar_raw)
                bar_fill = color_fn(p, cell["bar_accent"] or cell["accent"], "cyan")
                bar_x = cx_right - TABLE_BAR_W
                bar_y = y_txt - 8
                fill_w = max(3, round(TABLE_BAR_W * bar_val)) if bar_val > 0 else 0
                if txt:
                    if col["align"] == "right":
                        parts.append(
                            f'  <text x="{bar_x - 10:.1f}" y="{y_txt}" text-anchor="end" fill="{fill}" '
                            f'font-family="{font_fam}" font-size="{size}" font-weight="{weight}">{esc_fn(txt)}</text>'
                        )
                    else:
                        parts.append(
                            f'  <text x="{cx0:.1f}" y="{y_txt}" text-anchor="start" fill="{fill}" '
                            f'font-family="{font_fam}" font-size="{size}" font-weight="{weight}">{esc_fn(txt)}</text>'
                        )
                parts.append(
                    f'  <rect x="{bar_x:.1f}" y="{bar_y}" width="{TABLE_BAR_W}" height="6" rx="3" '
                    f'fill="{p["border"]}" fill-opacity="0.45"/>'
                )
                if fill_w > 0:
                    parts.append(
                        f'  <rect x="{bar_x:.1f}" y="{bar_y}" width="{fill_w}" height="6" rx="3" fill="{bar_fill}"/>'
                    )
            elif cell["badge"] and txt:
                tw = measure_fn(txt, size, family=fam_key, bold=bold)
                pw = max(68, round(tw + 22))
                if col["align"] == "right":
                    px = cx_right - pw
                elif col["align"] == "center":
                    px = round(cx_mid - pw / 2.0)
                else:
                    px = cx0
                py = y_txt - 15
                parts.append(
                    f'  <rect x="{px + 0.5}" y="{py + 0.5}" width="{pw - 1}" height="21" rx="10.5" '
                    f'fill="{p["subcard"]}" stroke="{p["border"]}"/>'
                )
                parts.append(
                    f'  <text x="{px + pw / 2.0:.1f}" y="{y_txt}" text-anchor="middle" fill="{fill}" '
                    f'font-family="{mono}" font-size="{size}" font-weight="600">{esc_fn(txt)}</text>'
                )
            elif cell["dot"] and txt:
                tw = measure_fn(txt, size, family=fam_key, bold=bold)
                if col["align"] == "right":
                    dot_cx = cx_right - tw - 10.0
                    parts.append(f'  <circle cx="{dot_cx:.1f}" cy="{y_txt - 3.5:.1f}" r="3" fill="{fill}"/>')
                    parts.append(
                        f'  <text x="{cx_right:.1f}" y="{y_txt}" text-anchor="end" fill="{fill}" '
                        f'font-family="{font_fam}" font-size="{size}" font-weight="{weight}">{esc_fn(txt)}</text>'
                    )
                elif col["align"] == "center":
                    start_x = cx_mid - (tw + 12.0) / 2.0
                    parts.append(f'  <circle cx="{start_x + 3.0:.1f}" cy="{y_txt - 3.5:.1f}" r="3" fill="{fill}"/>')
                    parts.append(
                        f'  <text x="{start_x + 12.0:.1f}" y="{y_txt}" text-anchor="start" fill="{fill}" '
                        f'font-family="{font_fam}" font-size="{size}" font-weight="{weight}">{esc_fn(txt)}</text>'
                    )
                else:
                    parts.append(f'  <circle cx="{cx0 + 3.5:.1f}" cy="{y_txt - 3.5:.1f}" r="3" fill="{fill}"/>')
                    parts.append(
                        f'  <text x="{cx0 + 13.0:.1f}" y="{y_txt}" text-anchor="start" fill="{fill}" '
                        f'font-family="{font_fam}" font-size="{size}" font-weight="{weight}">{esc_fn(txt)}</text>'
                    )
            elif txt:
                anchor, tx = _anchor_and_x(ci)
                parts.append(
                    f'  <text x="{tx:.1f}" y="{y_txt}" text-anchor="{anchor}" fill="{fill}" '
                    f'font-family="{font_fam}" font-size="{size}" font-weight="{weight}">{esc_fn(txt)}</text>'
                )

            if sub:
                anchor, sx = _anchor_and_x(ci)
                parts.append(
                    f'  <text x="{sx:.1f}" y="{y0 + 43}" text-anchor="{anchor}" fill="{p["dim"]}" '
                    f'font-family="{sans}" font-size="11.5">{esc_fn(sub)}</text>'
                )

        y_cur += row_h

    y_bot = y_cur
    if variant == "spec":
        parts.append(
            f'  <line x1="0" y1="{y_bot + 0.5}" x2="{TABLE_WIDTH}" y2="{y_bot + 0.5}" '
            f'stroke="{p["border"]}" stroke-width="1"/>'
        )
    else:
        parts.append(
            f'  <line x1="0" y1="{y_bot + 0.75}" x2="{TABLE_WIDTH}" y2="{y_bot + 0.75}" '
            f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
        )

    caption = str(table.get("caption") or "").strip()
    if caption:
        parts.append(
            f'  <text x="{pad_x}" y="{y_bot + 22}" fill="{p["dim"]}" font-family="{mono}" '
            f'font-size="10" letter-spacing="0.4">{esc_fn(caption)}</text>'
        )
        total_h = y_bot + 32
    else:
        total_h = y_bot + 4

    inner = "\n".join(parts)
    return wrap_svg_surface(inner, TABLE_WIDTH, total_h, p, surface=effective_surface)
