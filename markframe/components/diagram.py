"""Markdown-outwards diagram component for markframe with deterministic auto-routing and Mermaid interactivity.

Variants:
- schematic : Editorial 820px-inner monograph flow (2-5 linear stages, booktabs rules, cyan tick, optional status + caption).
- layers    : Recessed 820px-inner architectural stack (2-4 tiers, component chips, flow arrows, right hairline tags).
- boxed     : Existing 860px framed dark/light diagram band (preserved for backwards compatibility).
- auto      : Deterministic router picking schematic/layers for compact structures and native Mermaid for dense/branching/typed graphs.
- native    : Pure GitHub-Flavored Markdown interactive Mermaid block (zero SVGs emitted; also powers interactive=true drawers).
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from markframe.native import _escape_sub_text, _flatten_single_line, _md_link
from markframe.registry import get_component, resolve_variant
from markframe.surface import resolve_surface, validate_surface, wrap_svg_surface

DIAGRAM_WIDTH = 820
DIAGRAM_VARIANTS = get_component("diagram").variants
DIAGRAM_PREFERENCES = ("auto", "svg", "mermaid")
DIAGRAM_KINDS = ("flowchart", "sequence", "state", "er", "graph")

MeasureFn = Callable[..., float]
ColorFn = Callable[[dict[str, str], Optional[str], str], str]
EscFn = Callable[[str], str]
SafeUrlFn = Callable[[str], bool]

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")
_LINE_SPLIT_RE = re.compile(r"\r\n|\n|\r")
_VALID_COLOR_NAMES = frozenset(
    {
        "bg", "card", "subcard", "chip", "border", "border_light", "fg",
        "muted", "dim", "cyan", "blue", "violet", "teal", "amber", "coral",
    }
)
_DEFAULT_ACCENTS = ("cyan", "blue", "violet", "teal", "amber")


def _has_xml_illegal_char(val: Any) -> bool:
    return isinstance(val, str) and bool(_CONTROL_CHAR_RE.search(val))


def _check_optional_color(val: Any, name: str, errors: list[str]) -> None:
    if val is None or val == "":
        return
    if not isinstance(val, str):
        errors.append(f"{name} must be a color token string")
        return
    if val not in _VALID_COLOR_NAMES and not re.fullmatch(r"#[0-9a-fA-F]{6}", val):
        errors.append(f"{name} uses unknown color token {val!r}")


def _check_no_xml_illegal(val: Any, name: str, errors: list[str]) -> None:
    if _has_xml_illegal_char(val):
        errors.append(f"{name} contains XML-illegal control characters")


def _mermaid_label(text: Any) -> str:
    cleaned = _flatten_single_line(text).replace("`", "'").replace('"', "'").replace("|", "/")
    return cleaned.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fenced_mermaid(body: str) -> str:
    runs = [len(m.group(0)) for m in re.finditer(r"`+", body)]
    fence = "`" * max(3, max(runs, default=0) + 1)
    return f"{fence}mermaid\n{body}\n{fence}"


def validate_diagram_preference(pref: Any) -> Optional[str]:
    if pref is None:
        return None
    if not isinstance(pref, str):
        raise ValueError(f"diagram_preference must be a string, got {type(pref).__name__}")
    val = pref.strip().lower()
    if val not in DIAGRAM_PREFERENCES:
        valid = ", ".join(DIAGRAM_PREFERENCES)
        raise ValueError(f"diagram_preference {val!r} invalid; expected one of: {valid}")
    return val


def _diagram_requires_mermaid(diag: dict[str, Any]) -> bool:
    """Return True when the diagram structure cannot fit a compact linear/layered SVG."""
    kind = str(diag.get("kind") or "").strip().lower()
    if kind in ("sequence", "state", "er", "graph"):
        return True
    has_nodes = isinstance(diag.get("nodes"), list) and len(diag["nodes"]) > 0
    has_layers = isinstance(diag.get("layers"), list) and len(diag["layers"]) > 0
    if not has_layers and diag.get("edges") is not None:
        return True
    if isinstance(diag.get("mermaid"), str) and diag["mermaid"].strip() and not has_nodes and not has_layers:
        return True
    if has_nodes and len(diag["nodes"]) > 5:
        return True
    if has_layers and len(diag["layers"]) > 4:
        return True
    return False


def resolve_diagram_variant(diag: dict[str, Any], preference: Optional[str] = None) -> str:
    """Resolve effective diagram variant ('schematic', 'layers', 'boxed', or 'native').

    Precedence: explicit diagram.variant > top-level diagram_preference > deterministic default.
    """
    if not isinstance(diag, dict):
        raise ValueError("diagram must be an object")
    pref = validate_diagram_preference(preference)
    raw = diag.get("variant")
    if raw is not None:
        requested = resolve_variant("diagram", diag)
    elif pref == "mermaid":
        return "native"
    elif pref is not None:
        requested = "auto"
    else:
        kind = str(diag.get("kind") or "").strip().lower()
        has_nodes = isinstance(diag.get("nodes"), list) and len(diag["nodes"]) > 0
        has_layers = isinstance(diag.get("layers"), list) and len(diag["layers"]) > 0
        if (
            kind in ("sequence", "state", "er", "graph")
            or (not has_layers and diag.get("edges") is not None)
            or (has_layers and len(diag["layers"]) > 4)
            or (isinstance(diag.get("mermaid"), str) and diag["mermaid"].strip() and not has_nodes and not has_layers)
        ):
            return "native"
        if has_layers:
            return "layers"
        return "boxed"

    if requested != "auto":
        return requested

    # Deterministic 'auto' routing (explicit variant='auto' or diagram_preference='auto'/'svg')
    if _diagram_requires_mermaid(diag):
        return "native"
    if isinstance(diag.get("layers"), list) and diag["layers"]:
        return "layers"
    return "schematic"


def _normalize_layers(raw_layers: Any) -> Optional[list[dict[str, Any]]]:
    if not isinstance(raw_layers, list):
        return None
    out: list[dict[str, Any]] = []
    for item in raw_layers:
        if not isinstance(item, dict):
            return None
        for f in ("label", "sub", "tag"):
            if _has_xml_illegal_char(item.get(f)):
                return None
        label = _flatten_single_line(item.get("label"))
        if not label:
            return None
        raw_items = item.get("items")
        if not isinstance(raw_items, list) or len(raw_items) < 1 or len(raw_items) > 6:
            return None
        chips: list[str] = []
        for ch in raw_items:
            if not isinstance(ch, str) or _has_xml_illegal_char(ch):
                return None
            clean_ch = _flatten_single_line(ch)
            if not clean_ch:
                return None
            chips.append(clean_ch)
        out.append(
            {
                "label": label,
                "sub": _flatten_single_line(item.get("sub")),
                "accent": item.get("accent"),
                "tag": _flatten_single_line(item.get("tag")),
                "items": chips,
            }
        )
    return out


def _normalize_edges(raw_edges: Any, nodes: list[Any]) -> Optional[list[dict[str, Any]]]:
    if not isinstance(raw_edges, list) or not raw_edges:
        return None
    id_map: dict[str, int] = {}
    for idx, node in enumerate(nodes):
        if isinstance(node, dict):
            nid = node.get("id")
            if isinstance(nid, str) and nid.strip():
                id_map[nid.strip()] = idx
    out: list[dict[str, Any]] = []
    for edge in raw_edges:
        if not isinstance(edge, dict):
            return None
        if _has_xml_illegal_char(edge.get("label")):
            return None
        src_raw = edge.get("from")
        dst_raw = edge.get("to")
        src_idx = _resolve_node_ref(src_raw, len(nodes), id_map)
        dst_idx = _resolve_node_ref(dst_raw, len(nodes), id_map)
        if src_idx is None or dst_idx is None:
            return None
        out.append({"from": src_idx, "to": dst_idx, "label": _flatten_single_line(edge.get("label"))})
    return out


def _resolve_node_ref(ref: Any, count: int, id_map: dict[str, int]) -> Optional[int]:
    if isinstance(ref, bool):
        return None
    if isinstance(ref, int):
        return ref if 0 <= ref < count else None
    if isinstance(ref, str) and ref.strip() in id_map:
        return id_map[ref.strip()]
    return None


def _schematic_gap(nodes: list[dict[str, Any]]) -> int:
    has_labels = any(bool(_flatten_single_line(nd.get("arrow_label"))) for nd in nodes[:-1])
    return 64 if has_labels else 40


def _layers_left_col_width(layers: list[dict[str, Any]], measure_fn: MeasureFn) -> int:
    max_w = 0.0
    for layer in layers:
        lw = measure_fn(layer["label"], 11.5, family="mono", bold=True)
        sw = measure_fn(layer["sub"], 11.0, family="sans") if layer["sub"] else 0.0
        max_w = max(max_w, lw, sw)
    return min(240, max(160, round(max_w) + 32))


def derive_diagram_alt(diagram: dict[str, Any]) -> str:
    raw_alt = diagram.get("alt")
    if isinstance(raw_alt, str):
        clean_alt = _flatten_single_line(raw_alt)
        if clean_alt:
            return clean_alt
    caption = _flatten_single_line(diagram.get("caption"))
    title = _flatten_single_line(diagram.get("title")) or "ARCHITECTURE"
    nodes = diagram.get("nodes")
    if isinstance(nodes, list) and nodes:
        names = [_flatten_single_line(n.get("title")) for n in nodes if isinstance(n, dict) and _flatten_single_line(n.get("title"))]
        if names:
            return f"{title} -- {' → '.join(names)}"
    layers = diagram.get("layers")
    if isinstance(layers, list) and layers:
        names = [_flatten_single_line(l.get("label")) for l in layers if isinstance(l, dict) and _flatten_single_line(l.get("label"))]
        if names:
            return f"{title} -- {' / '.join(names)}"
    if caption:
        return caption
    return title


def collect_diagram_urls(diagram: dict[str, Any], prefix: str = "diagram") -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if isinstance(diagram, dict) and isinstance(diagram.get("url"), str) and diagram["url"].strip():
        urls.append((f"{prefix}.url", diagram["url"].strip()))
    return urls


def validate_diagram_layout(
    diag: Any,
    *,
    measure_fn: MeasureFn,
    safe_url_fn: SafeUrlFn,
    boxed_validate_fn: Callable[[dict[str, Any], str, list[str]], None],
    prefix: str = "diagram",
    preference: Optional[str] = None,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(diag, dict):
        return [f"{prefix} must be an object"]

    try:
        effective = resolve_diagram_variant(diag, preference=preference)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("diagram_preference"):
            return [msg]
        if msg.startswith("diagram."):
            msg = msg[len("diagram.") :]
        return [f"{prefix}.{msg}"]

    if "url" in diag and diag["url"] is not None:
        if not isinstance(diag["url"], str) or not safe_url_fn(diag["url"]):
            errors.append(f"{prefix}.url uses disallowed or invalid URL scheme: {diag['url']!r}")
    if "alt" in diag and diag["alt"] is not None and not isinstance(diag["alt"], str):
        errors.append(f"{prefix}.alt must be a string")
    if "interactive" in diag and diag["interactive"] is not None and not isinstance(diag["interactive"], bool):
        errors.append(f"{prefix}.interactive must be a boolean")
    if "status_pulse" in diag and diag["status_pulse"] is not None and not isinstance(diag["status_pulse"], bool):
        errors.append(f"{prefix}.status_pulse must be a boolean")
    if "kind" in diag and diag["kind"] is not None:
        if not isinstance(diag["kind"], str) or diag["kind"].strip().lower() not in DIAGRAM_KINDS:
            valid = ", ".join(DIAGRAM_KINDS)
            errors.append(f"{prefix}.kind {diag['kind']!r} invalid; expected one of: {valid}")
    try:
        validate_surface(diag.get("surface"), field=f"{prefix}.surface")
    except ValueError as exc:
        errors.append(str(exc))

    _check_optional_color(diag.get("accent"), f"{prefix}.accent", errors)
    _check_optional_color(diag.get("status_accent"), f"{prefix}.status_accent", errors)
    for field in ("title", "meta", "caption", "status", "alt"):
        _check_no_xml_illegal(diag.get(field), f"{prefix}.{field}", errors)

    # Validate raw mermaid if supplied (used by native or interactive=true deep-dive)
    raw_mermaid = diag.get("mermaid")
    if raw_mermaid is not None:
        if not isinstance(raw_mermaid, str) or not raw_mermaid.strip():
            errors.append(f"{prefix}.mermaid must be a non-empty string")
        elif _has_xml_illegal_char(raw_mermaid):
            errors.append(f"{prefix}.mermaid contains XML-illegal control characters")

    if effective == "native":
        if isinstance(raw_mermaid, str) and raw_mermaid.strip():
            return errors
        if diag.get("layers") is not None:
            if diag.get("edges") is not None:
                errors.append(f"{prefix}.edges is not supported on layers diagrams")
            layers = _normalize_layers(diag.get("layers"))
            if layers is None or len(layers) < 2 or len(layers) > 8:
                errors.append(f"{prefix}.layers must have 2 to 8 valid layer objects")
            else:
                for li, layer in enumerate(layers):
                    _check_optional_color(layer["accent"], f"{prefix}.layers[{li}].accent", errors)
            return errors
        nodes = diag.get("nodes")
        if not isinstance(nodes, list) or len(nodes) < 2 or len(nodes) > 20:
            errors.append(f"{prefix}.nodes must have 2 to 20 items (or supply 'layers' or 'mermaid')")
            return errors
        seen_ids: set[str] = set()
        for idx, node in enumerate(nodes):
            if not isinstance(node, dict):
                errors.append(f"{prefix}.nodes[{idx}] must be an object")
                continue
            _check_optional_color(node.get("accent"), f"{prefix}.nodes[{idx}].accent", errors)
            if "id" in node and node["id"] is not None:
                if not isinstance(node["id"], str) or not node["id"].strip():
                    errors.append(f"{prefix}.nodes[{idx}].id must be a non-empty string")
                else:
                    nid = node["id"].strip()
                    if nid in seen_ids:
                        errors.append(f"{prefix}.nodes[{idx}].id duplicates {nid!r}")
                    seen_ids.add(nid)
            for nf in ("title", "sub", "sub1", "sub2", "arrow_label", "id"):
                _check_no_xml_illegal(node.get(nf), f"{prefix}.nodes[{idx}].{nf}", errors)
            if not _flatten_single_line(node.get("title")):
                errors.append(f"{prefix}.nodes[{idx}].title is required")
        if diag.get("edges") is not None:
            if _normalize_edges(diag.get("edges"), nodes) is None:
                errors.append(f"{prefix}.edges must be a non-empty list of valid node references")
        return errors

    if effective == "boxed":
        boxed_validate_fn(diag, prefix, errors)
        nodes = diag.get("nodes")
        if isinstance(nodes, list):
            for idx, node in enumerate(nodes):
                if isinstance(node, dict):
                    _check_optional_color(node.get("accent"), f"{prefix}.nodes[{idx}].accent", errors)
                    for nf in ("title", "sub", "sub1", "sub2", "arrow_label"):
                        _check_no_xml_illegal(node.get(nf), f"{prefix}.nodes[{idx}].{nf}", errors)
        return errors

    if effective == "layers":
        if diag.get("edges") is not None:
            errors.append(f"{prefix}.edges is not supported on layers diagrams")
        layers = _normalize_layers(diag.get("layers"))
        if layers is None or len(layers) < 2 or len(layers) > 4:
            errors.append(f"{prefix}.layers must have 2 to 4 valid layer objects (1 to 6 items each)")
            return errors
        title = _flatten_single_line(diag.get("title")) or "ARCHITECTURE"
        meta = _flatten_single_line(diag.get("meta")) or f"{len(layers)} tiers"
        tw = measure_fn(title.upper(), 10.5, family="mono", bold=True, letter_spacing=0.8)
        mw = measure_fn(meta.upper(), 10.0, family="mono", bold=True, letter_spacing=0.8)
        if tw + 20 + mw > DIAGRAM_WIDTH - 28:
            errors.append(f"{prefix}.title collides with meta ({title!r} vs {meta!r})")
        if tw > DIAGRAM_WIDTH - 28:
            errors.append(f"{prefix}.title overflows header ({tw:.0f}px > {DIAGRAM_WIDTH - 28}px)")
        if mw > DIAGRAM_WIDTH - 28:
            errors.append(f"{prefix}.meta overflows header ({mw:.0f}px > {DIAGRAM_WIDTH - 28}px)")

        left_col_w = _layers_left_col_width(layers, measure_fn)
        for li, layer in enumerate(layers):
            _check_optional_color(layer["accent"], f"{prefix}.layers[{li}].accent", errors)
            lbl_w = measure_fn(layer["label"], 11.5, family="mono", bold=True)
            if lbl_w > left_col_w - 28:
                errors.append(f"{prefix}.layers[{li}].label overflows ({lbl_w:.0f}px > {left_col_w - 28}px)")
            if layer["sub"]:
                sub_w = measure_fn(layer["sub"], 11.0, family="sans")
                if sub_w > left_col_w - 28:
                    errors.append(f"{prefix}.layers[{li}].sub overflows ({sub_w:.0f}px > {left_col_w - 28}px)")
            right_edge = DIAGRAM_WIDTH - 14
            if layer["tag"]:
                pw = max(68, round(measure_fn(layer["tag"], 9.5, family="mono", bold=True) + 20))
                if pw > 180:
                    errors.append(f"{prefix}.layers[{li}].tag overflows ({pw}px > 180px)")
                items_right = right_edge - pw - 14
            else:
                items_right = right_edge
            items_x0 = left_col_w + 14
            n_items = len(layer["items"])
            item_gap = 10
            item_w = (items_right - items_x0 - (n_items - 1) * item_gap) / n_items
            if item_w < 54:
                errors.append(f"{prefix}.layers[{li}].items too cramped ({item_w:.0f}px per item)")
            else:
                for ci, ch in enumerate(layer["items"]):
                    cw = measure_fn(ch, 11.5, family="mono")
                    if cw > item_w - 14 + 1e-6:
                        errors.append(
                            f"{prefix}.layers[{li}].items[{ci}] overflows ({cw:.0f}px > {item_w - 14:.0f}px): {ch!r}"
                        )

        caption = _flatten_single_line(diag.get("caption"))
        if caption:
            cap_w = measure_fn(caption, 10.0, family="mono", letter_spacing=0.4)
            if 14 + cap_w > DIAGRAM_WIDTH - 4:
                errors.append(f"{prefix}.caption overflows ({cap_w:.0f}px > {DIAGRAM_WIDTH - 18}px)")
        return errors

    # effective == "schematic"
    nodes = diag.get("nodes")
    if not isinstance(nodes, list) or len(nodes) < 2 or len(nodes) > 5:
        errors.append(f"{prefix}.nodes must have 2 to 5 items")
        return errors
    title = _flatten_single_line(diag.get("title")) or "ARCHITECTURE"
    meta = _flatten_single_line(diag.get("meta")) or f"{len(nodes)} stages · schematic"
    tw = measure_fn(title, 11.0, family="mono", bold=True)
    mw = measure_fn(meta.upper(), 10.0, family="mono", bold=True, letter_spacing=1.0)
    if tw and mw and tw + 20 + mw > DIAGRAM_WIDTH:
        errors.append(f"{prefix}.title collides with meta ({title!r} vs {meta!r})")
    if tw > DIAGRAM_WIDTH - 4:
        errors.append(f"{prefix}.title overflows ({tw:.0f}px > {DIAGRAM_WIDTH - 4}px)")
    if mw > DIAGRAM_WIDTH - 4:
        errors.append(f"{prefix}.meta overflows ({mw:.0f}px > {DIAGRAM_WIDTH - 4}px)")

    valid_nodes = [n for n in nodes if isinstance(n, dict)]
    if len(valid_nodes) != len(nodes):
        for idx, n in enumerate(nodes):
            if not isinstance(n, dict):
                errors.append(f"{prefix}.nodes[{idx}] must be an object")
        return errors

    gap = _schematic_gap(valid_nodes)
    n = len(valid_nodes)
    node_w = (DIAGRAM_WIDTH - (n - 1) * gap) / n
    inner_w = node_w - 22
    for idx, node in enumerate(valid_nodes):
        _check_optional_color(node.get("accent"), f"{prefix}.nodes[{idx}].accent", errors)
        for nf in ("title", "sub", "sub1", "sub2", "arrow_label"):
            _check_no_xml_illegal(node.get(nf), f"{prefix}.nodes[{idx}].{nf}", errors)
        ntitle = _flatten_single_line(node.get("title"))
        if not ntitle:
            errors.append(f"{prefix}.nodes[{idx}].title is required")
        else:
            ntw = measure_fn(ntitle, 12.5, family="mono", bold=True)
            if ntw > inner_w + 1e-6:
                errors.append(f"{prefix}.nodes[{idx}].title overflows ({ntw:.0f}px > {inner_w:.0f}px): {ntitle!r}")
        sub1 = _flatten_single_line(node.get("sub1"))
        sub2 = _flatten_single_line(node.get("sub2"))
        sub = _flatten_single_line(node.get("sub"))
        if sub1 or sub2:
            if sub1 and measure_fn(sub1, 11.5, family="sans") > inner_w + 1e-6:
                errors.append(f"{prefix}.nodes[{idx}].sub1 overflows ({inner_w:.0f}px): {sub1!r}")
            if sub2 and measure_fn(sub2, 10.0, family="mono") > inner_w + 1e-6:
                errors.append(f"{prefix}.nodes[{idx}].sub2 overflows ({inner_w:.0f}px): {sub2!r}")
        elif sub and measure_fn(sub, 11.5, family="sans") > inner_w + 1e-6:
            errors.append(f"{prefix}.nodes[{idx}].sub overflows ({inner_w:.0f}px): {sub!r}")
        edge = _flatten_single_line(node.get("arrow_label"))
        if edge and idx < n - 1:
            ew = measure_fn(edge, 9.5, family="mono", bold=True, letter_spacing=0.4)
            if ew > gap - 6 + 1e-6:
                errors.append(f"{prefix}.nodes[{idx}].arrow_label overflows gap ({ew:.0f}px > {gap - 6}px): {edge!r}")

    status = _flatten_single_line(diag.get("status"))
    if status:
        sw = measure_fn(status, 11.0, family="mono")
        if 16 + sw > DIAGRAM_WIDTH - 4:
            errors.append(f"{prefix}.status overflows ({sw:.0f}px > {DIAGRAM_WIDTH - 20}px)")
    caption = _flatten_single_line(diag.get("caption"))
    if caption:
        cap_w = measure_fn(caption, 10.0, family="mono", letter_spacing=0.4)
        if cap_w > DIAGRAM_WIDTH - 4:
            errors.append(f"{prefix}.caption overflows ({cap_w:.0f}px > {DIAGRAM_WIDTH - 4}px)")
    return errors


def render_diagram_native(
    diagram: dict[str, Any],
    *,
    include_caption: bool = True,
    shape_hint: Optional[str] = None,
) -> str:
    """Render any diagram spec as interactive GitHub-Flavored Markdown Mermaid."""
    if not isinstance(diagram, dict):
        raise ValueError("diagram must be an object")
    for field in ("title", "caption", "status"):
        if _has_xml_illegal_char(diagram.get(field)):
            raise ValueError(f"diagram.{field} contains XML-illegal control characters")

    raw_mermaid = diagram.get("mermaid")
    use_mermaid = isinstance(raw_mermaid, str) and bool(raw_mermaid.strip())
    if use_mermaid:
        if _has_xml_illegal_char(raw_mermaid):
            raise ValueError("diagram.mermaid contains XML-illegal control characters")
        body = "\n".join(_LINE_SPLIT_RE.split(raw_mermaid.strip()))
    elif shape_hint == "layers" or (shape_hint is None and diagram.get("layers") is not None):
        if shape_hint is None and diagram.get("edges") is not None:
            raise ValueError("diagram.edges is not supported on layers diagrams")
        layers = _normalize_layers(diagram.get("layers"))
        if layers is None or len(layers) < 2 or len(layers) > 8:
            raise ValueError("diagram.layers requires 2 to 8 valid layer objects")
        lines = ["flowchart TB"]
        for li, layer in enumerate(layers):
            sg_id = f"L{li}"
            sg_lbl = _mermaid_label(layer["label"])
            lines.append(f'  subgraph {sg_id}["{sg_lbl}"]')
            lines.append("    direction LR")
            for ci, ch in enumerate(layer["items"]):
                lines.append(f'    {sg_id}_{ci}["{_mermaid_label(ch)}"]')
            lines.append("  end")
        for li in range(len(layers) - 1):
            lines.append(f"  L{li} --> L{li + 1}")
        body = "\n".join(lines)
    else:
        raw_nodes = diagram.get("nodes")
        if not isinstance(raw_nodes, list) or len(raw_nodes) < 2 or len(raw_nodes) > 20:
            raise ValueError("diagram requires 2 to 20 nodes, 'layers', or 'mermaid'")
        if not all(isinstance(n, dict) for n in raw_nodes):
            raise ValueError("diagram.nodes must contain objects")
        nodes = raw_nodes
        lines = ["flowchart LR"]
        for idx, node in enumerate(nodes):
            for nf in ("title", "sub", "sub1", "sub2", "arrow_label"):
                if _has_xml_illegal_char(node.get(nf)):
                    raise ValueError(f"diagram.nodes[{idx}].{nf} contains XML-illegal control characters")
            nid = f"N{idx}"
            title = _mermaid_label(node.get("title"))
            if not title:
                raise ValueError(f"diagram.nodes[{idx}].title is required")
            sub1 = _mermaid_label(node.get("sub1"))
            sub2 = _mermaid_label(node.get("sub2"))
            sub = _mermaid_label(node.get("sub"))
            parts = [title]
            if sub1 or sub2:
                parts.extend(x for x in (sub1, sub2) if x)
            elif sub:
                parts.append(sub)
            lines.append(f'  {nid}["{"<br/>".join(parts)}"]')
        if shape_hint is None and diagram.get("edges") is not None:
            edges = _normalize_edges(diagram.get("edges"), nodes)
            if edges is None:
                raise ValueError("diagram.edges contains invalid node reference")
            for edge in edges:
                lbl = _mermaid_label(edge["label"])
                if lbl:
                    lines.append(f'  N{edge["from"]} -->|{lbl}| N{edge["to"]}')
                else:
                    lines.append(f'  N{edge["from"]} --> N{edge["to"]}')
        else:
            for idx in range(len(nodes) - 1):
                edge_lbl = _mermaid_label(nodes[idx].get("arrow_label"))
                if edge_lbl:
                    lines.append(f"  N{idx} -->|{edge_lbl}| N{idx + 1}")
                else:
                    lines.append(f"  N{idx} --> N{idx + 1}")
        body = "\n".join(lines)

    out = _fenced_mermaid(body)
    if include_caption:
        caption_parts = [
            x
            for x in (
                _escape_sub_text(diagram.get("title")),
                _escape_sub_text(diagram.get("caption")),
                _escape_sub_text(diagram.get("status")),
            )
            if x
        ]
        if caption_parts:
            out += f"\n\n<sub>{_md_link(' · '.join(caption_parts), diagram.get('url'))}</sub>"
    return out


def render_diagram_schematic_svg(
    diagram: dict[str, Any],
    p: dict[str, str],
    *,
    sans: str,
    mono: str,
    measure_fn: MeasureFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
    surface: Optional[str] = None,
) -> str:
    """Render an 820px/860px Markdown-outwards schematic flow (booktabs/listing sibling)."""
    effective_surface = resolve_surface(diagram, default_surface=surface, field="diagram.surface")
    nodes = diagram.get("nodes")
    if not isinstance(nodes, list) or len(nodes) < 2 or len(nodes) > 5 or not all(isinstance(n, dict) for n in nodes):
        raise ValueError("schematic diagram requires 2 to 5 node objects")
    for field in ("title", "meta", "caption", "status"):
        if _has_xml_illegal_char(diagram.get(field)):
            raise ValueError(f"diagram.{field} contains XML-illegal control characters")

    title = _flatten_single_line(diagram.get("title")) or "ARCHITECTURE"
    meta = _flatten_single_line(diagram.get("meta")) or f"{len(nodes)} stages · schematic"
    status = _flatten_single_line(diagram.get("status"))
    caption = _flatten_single_line(diagram.get("caption"))
    top_accent = color_fn(p, diagram.get("accent"), "cyan")

    parts: list[str] = [
        f'  <line x1="0" y1="0.75" x2="{DIAGRAM_WIDTH}" y2="0.75" stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>',
        f'  <rect x="0" y="0" width="32" height="2" fill="{top_accent}"/>',
        f'  <text x="0" y="24" fill="{p["fg"]}" font-family="{mono}" font-size="11" font-weight="600">{esc_fn(title)}</text>',
        f'  <text x="{DIAGRAM_WIDTH}" y="24" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
        f'font-size="10" font-weight="600" letter-spacing="1.0">{esc_fn(meta.upper())}</text>',
        f'  <line x1="0" y1="35.5" x2="{DIAGRAM_WIDTH}" y2="35.5" stroke="{p["border"]}" stroke-width="1"/>',
    ]

    n = len(nodes)
    gap = _schematic_gap(nodes)
    node_w = (DIAGRAM_WIDTH - (n - 1) * gap) / n
    y_node = 54
    node_h = 74

    for idx, nd in enumerate(nodes):
        for nf in ("title", "sub", "sub1", "sub2", "arrow_label"):
            if _has_xml_illegal_char(nd.get(nf)):
                raise ValueError(f"diagram.nodes[{idx}].{nf} contains XML-illegal control characters")
        x0 = idx * (node_w + gap)
        cx = x0 + node_w / 2.0
        hl = bool(nd.get("highlight", False))
        accent = color_fn(p, nd.get("accent"), _DEFAULT_ACCENTS[idx % len(_DEFAULT_ACCENTS)])
        stroke_col = accent if hl else p["border"]
        fill_attr = f'fill="{accent}" fill-opacity="0.07"' if hl else f'fill="{p["subcard"]}" fill-opacity="0.45"'
        sw = "1.5" if hl else "1"
        parts.append(
            f'  <rect x="{x0 + 0.5:.1f}" y="{y_node + 0.5}" width="{node_w - 1:.1f}" height="{node_h - 1}" '
            f'rx="6" {fill_attr} stroke="{stroke_col}" stroke-width="{sw}"/>'
        )
        parts.append(f'  <rect x="{x0 + 12:.1f}" y="{y_node}" width="24" height="2" fill="{accent}"/>')
        parts.append(
            f'  <text x="{x0 + 12:.1f}" y="{y_node + 18}" fill="{p["dim"]}" font-family="{mono}" '
            f'font-size="9.5" font-weight="600">0{idx + 1}</text>'
        )
        ntitle = _flatten_single_line(nd.get("title"))
        if not ntitle:
            raise ValueError(f"diagram.nodes[{idx}].title is required")
        parts.append(
            f'  <text x="{cx:.1f}" y="{y_node + 36}" text-anchor="middle" fill="{p["fg"]}" '
            f'font-family="{mono}" font-size="12.5" font-weight="700">{esc_fn(ntitle)}</text>'
        )
        sub1 = _flatten_single_line(nd.get("sub1"))
        sub2 = _flatten_single_line(nd.get("sub2"))
        sub = _flatten_single_line(nd.get("sub"))
        if sub1 or sub2:
            if sub1:
                parts.append(
                    f'  <text x="{cx:.1f}" y="{y_node + 53}" text-anchor="middle" fill="{p["muted"]}" '
                    f'font-family="{sans}" font-size="11.5">{esc_fn(sub1)}</text>'
                )
            if sub2:
                parts.append(
                    f'  <text x="{cx:.1f}" y="{y_node + 66}" text-anchor="middle" fill="{p["dim"]}" '
                    f'font-family="{mono}" font-size="10">{esc_fn(sub2)}</text>'
                )
        elif sub:
            parts.append(
                f'  <text x="{cx:.1f}" y="{y_node + 56}" text-anchor="middle" fill="{p["muted"]}" '
                f'font-family="{sans}" font-size="11.5">{esc_fn(sub)}</text>'
            )

        if idx < n - 1:
            ax1 = x0 + node_w + 4
            ax2 = x0 + node_w + gap - 10
            ay = y_node + node_h / 2.0
            parts.append(
                f'  <line x1="{ax1:.1f}" y1="{ay:.1f}" x2="{ax2:.1f}" y2="{ay:.1f}" '
                f'stroke="{p["border_light"]}" stroke-width="1.25"/>'
            )
            parts.append(
                f'  <polygon points="{ax2:.1f},{ay - 3.5:.1f} {ax2 + 6:.1f},{ay:.1f} {ax2:.1f},{ay + 3.5:.1f}" '
                f'fill="{accent}"/>'
            )
            edge_lbl = _flatten_single_line(nd.get("arrow_label"))
            if edge_lbl:
                parts.append(
                    f'  <text x="{(ax1 + ax2 + 4) / 2.0:.1f}" y="{ay - 8:.1f}" text-anchor="middle" '
                    f'fill="{p["dim"]}" font-family="{mono}" font-size="9.5" font-weight="600" '
                    f'letter-spacing="0.4">{esc_fn(edge_lbl)}</text>'
                )

    y_cur = y_node + node_h + 16
    if status:
        status_col = color_fn(p, diagram.get("status_accent"), "teal")
        parts.append(f'  <circle cx="5" cy="{y_cur + 4}" r="3" fill="{status_col}"/>')
        parts.append(
            f'  <text x="16" y="{y_cur + 8}" fill="{p["muted"]}" font-family="{mono}" font-size="11">{esc_fn(status)}</text>'
        )
        y_cur += 22

    y_bot = y_cur + 4
    parts.append(
        f'  <line x1="0" y1="{y_bot + 0.75}" x2="{DIAGRAM_WIDTH}" y2="{y_bot + 0.75}" '
        f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
    )
    if caption:
        parts.append(
            f'  <text x="0" y="{y_bot + 22}" fill="{p["dim"]}" font-family="{mono}" '
            f'font-size="10" letter-spacing="0.4">{esc_fn(caption)}</text>'
        )
        total_h = y_bot + 32
    else:
        total_h = y_bot + 4
    inner = "\n".join(parts)
    return wrap_svg_surface(inner, DIAGRAM_WIDTH, total_h, p, surface=effective_surface)


def render_diagram_layers_svg(
    diagram: dict[str, Any],
    p: dict[str, str],
    *,
    sans: str,
    mono: str,
    measure_fn: MeasureFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
    surface: Optional[str] = None,
) -> str:
    """Render an 820px/860px recessed architectural layer stack (spec/terminal sibling)."""
    effective_surface = resolve_surface(diagram, default_surface=surface, field="diagram.surface")
    layers = _normalize_layers(diagram.get("layers"))
    if layers is None or len(layers) < 2 or len(layers) > 4:
        raise ValueError("layers diagram requires 2 to 4 valid layer objects")
    for field in ("title", "meta", "caption"):
        if _has_xml_illegal_char(diagram.get(field)):
            raise ValueError(f"diagram.{field} contains XML-illegal control characters")

    title = _flatten_single_line(diagram.get("title")) or "ARCHITECTURE"
    meta = _flatten_single_line(diagram.get("meta")) or f"{len(layers)} tiers"
    caption = _flatten_single_line(diagram.get("caption"))

    parts: list[str] = [
        f'  <rect x="0.5" y="0.5" width="{DIAGRAM_WIDTH - 1}" height="34" rx="6" fill="{p["subcard"]}" stroke="{p["border"]}"/>',
        f'  <text x="14" y="21" fill="{p["fg"]}" font-family="{mono}" font-size="10.5" '
        f'font-weight="600" letter-spacing="0.8">{esc_fn(title.upper())}</text>',
        f'  <text x="{DIAGRAM_WIDTH - 14}" y="21" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
        f'font-size="10" font-weight="600" letter-spacing="0.8">{esc_fn(meta.upper())}</text>',
    ]

    y_cur = 48
    tier_h = 54
    tier_gap = 18
    left_col_w = _layers_left_col_width(layers, measure_fn)

    for idx, layer in enumerate(layers):
        accent = color_fn(p, layer["accent"], _DEFAULT_ACCENTS[idx % len(_DEFAULT_ACCENTS)])
        parts.append(
            f'  <rect x="0.5" y="{y_cur + 0.5}" width="{DIAGRAM_WIDTH - 1}" height="{tier_h - 1}" rx="6" '
            f'fill="{p["subcard"]}" fill-opacity="0.55" stroke="{p["border"]}"/>'
        )
        parts.append(f'  <rect x="0.5" y="{y_cur + 8}" width="2.5" height="{tier_h - 16}" rx="1" fill="{accent}"/>')
        if layer["sub"]:
            parts.append(
                f'  <text x="16" y="{y_cur + 23}" fill="{p["fg"]}" font-family="{mono}" '
                f'font-size="11.5" font-weight="700">{esc_fn(layer["label"])}</text>'
            )
            parts.append(
                f'  <text x="16" y="{y_cur + 40}" fill="{p["dim"]}" font-family="{sans}" '
                f'font-size="11">{esc_fn(layer["sub"])}</text>'
            )
        else:
            parts.append(
                f'  <text x="16" y="{y_cur + 31}" fill="{p["fg"]}" font-family="{mono}" '
                f'font-size="11.5" font-weight="700">{esc_fn(layer["label"])}</text>'
            )
        parts.append(
            f'  <line x1="{left_col_w}" y1="{y_cur + 10}" x2="{left_col_w}" y2="{y_cur + tier_h - 10}" '
            f'stroke="{p["border"]}" stroke-width="1"/>'
        )
        right_edge = DIAGRAM_WIDTH - 14
        if layer["tag"]:
            pw = max(68, round(measure_fn(layer["tag"], 9.5, family="mono", bold=True) + 20))
            px = right_edge - pw
            parts.append(
                f'  <rect x="{px + 0.5}" y="{y_cur + 16.5}" width="{pw - 1}" height="21" rx="10.5" '
                f'fill="{p["card"]}" stroke="{p["border"]}"/>'
            )
            parts.append(
                f'  <text x="{px + pw / 2.0:.1f}" y="{y_cur + 30.5}" text-anchor="middle" fill="{accent}" '
                f'font-family="{mono}" font-size="9.5" font-weight="600">{esc_fn(layer["tag"])}</text>'
            )
            items_right = px - 14
        else:
            items_right = right_edge

        items = layer["items"]
        items_x0 = left_col_w + 14
        item_gap = 10
        item_w = (items_right - items_x0 - (len(items) - 1) * item_gap) / len(items)
        for ci, item in enumerate(items):
            ix = items_x0 + ci * (item_w + item_gap)
            parts.append(
                f'  <rect x="{ix + 0.5:.1f}" y="{y_cur + 11.5}" width="{item_w - 1:.1f}" height="31" rx="5" '
                f'fill="{p["card"]}" stroke="{p["border_light"]}"/>'
            )
            parts.append(
                f'  <text x="{ix + item_w / 2.0:.1f}" y="{y_cur + 31}" text-anchor="middle" fill="{p["fg"]}" '
                f'font-family="{mono}" font-size="11.5" font-weight="500">{esc_fn(item)}</text>'
            )

        if idx < len(layers) - 1:
            cy_mid = y_cur + tier_h
            span_start = left_col_w + 40
            span_end = DIAGRAM_WIDTH - 110
            anchors = (
                round(span_start + (span_end - span_start) * 0.2),
                round(span_start + (span_end - span_start) * 0.5),
                round(span_start + (span_end - span_start) * 0.8),
            )
            for ax in anchors:
                parts.append(
                    f'  <line x1="{ax}" y1="{cy_mid + 2}" x2="{ax}" y2="{cy_mid + tier_gap - 5}" '
                    f'stroke="{p["border_light"]}" stroke-width="1.2"/>'
                )
                parts.append(
                    f'  <polygon points="{ax - 3.5},{cy_mid + tier_gap - 6} {ax + 3.5},{cy_mid + tier_gap - 6} '
                    f'{ax},{cy_mid + tier_gap - 1}" fill="{p["dim"]}"/>'
                )
        y_cur += tier_h + (tier_gap if idx < len(layers) - 1 else 0)

    y_bot = y_cur + 10
    parts.append(
        f'  <line x1="0" y1="{y_bot + 0.5}" x2="{DIAGRAM_WIDTH}" y2="{y_bot + 0.5}" stroke="{p["border"]}" stroke-width="1"/>'
    )
    if caption:
        parts.append(
            f'  <text x="14" y="{y_bot + 22}" fill="{p["dim"]}" font-family="{mono}" '
            f'font-size="10" letter-spacing="0.4">{esc_fn(caption)}</text>'
        )
        total_h = y_bot + 32
    else:
        total_h = y_bot + 4
    inner = "\n".join(parts)
    return wrap_svg_surface(inner, DIAGRAM_WIDTH, total_h, p, surface=effective_surface)
