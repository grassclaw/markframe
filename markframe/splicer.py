"""GitHub Markdown HTML emission, README marker splicing, bundle build, and drift verification."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from markframe.components.boxed import (
    render_callout,
    render_code,
    render_diagram,
    render_list,
    render_prose,
    render_section,
    render_stats,
    render_table,
)
from markframe.components.callout import derive_callout_alt, render_callout_native
from markframe.components.code import derive_code_alt, render_code_native
from markframe.components.diagram import (
    derive_diagram_alt,
    render_diagram_native,
    resolve_diagram_variant,
    validate_diagram_preference,
)
from markframe.components.elist import derive_list_alt, render_list_native, resolve_list_anchor
from markframe.components.hero import (
    render_card,
    render_feature,
    render_hero,
    render_nav_pill,
)
from markframe.components.prose import derive_prose_alt, render_prose_native, resolve_prose_anchor
from markframe.components.section import (
    derive_section_alt,
    render_section_inline_md,
    render_section_native,
    resolve_section_anchor,
)
from markframe.components.stats import derive_stats_alt, render_stats_native
from markframe.components.table import derive_table_alt, render_table_native
from markframe.metrics import (
    BLOCK_ANY_MARKER_RE,
    BLOCK_ID_RE,
    BLOCK_TYPES,
    FOOTER_MARKER_RE,
    README_END_MARKER,
    README_FOOTER_END_MARKER,
    README_FOOTER_START_MARKER,
    README_START_MARKER,
    TOP_MARKER_RE,
    _find_markers_outside_code_spans,
    _opt_str,
    _scan_markdown_markers,
    _strip_inline_code_spans,
    derive_hero_alt,
    esc,
    is_managed_svg_name,
    is_safe_url,
    slugify,
)
from markframe.native import (
    render_cards_native,
    render_feature_native,
    render_hero_native,
    render_nav_native,
)
from markframe.palettes import has_light_mode, load_spec, resolve_palette, validate_spec_contrast
from markframe.registry import resolve_variant
from markframe.surface import resolve_surface, validate_surface
from markframe.validate import validate_layout, validate_links, validate_svg

def _light_svg_name(fname: str) -> str:
    stem, ext = fname.rsplit(".", 1)
    return f"{stem}-light.{ext}"


def _img_tag(
    prefix: str,
    fname: str,
    alt: str,
    width: str | None = None,
    has_light: bool = False,
) -> str:
    safe_prefix = esc(prefix)
    safe_fname = esc(fname)
    w_attr = f' width="{width}"' if width else ""
    img = f'<img src="{safe_prefix}/{safe_fname}"{w_attr} alt="{alt}"/>'
    if not has_light:
        return img
    light_fname = esc(_light_svg_name(fname))
    return (
        "<picture>"
        f'<source media="(prefers-color-scheme: dark)" srcset="{safe_prefix}/{safe_fname}"/>'
        f'<source media="(prefers-color-scheme: light)" srcset="{safe_prefix}/{light_fname}"/>'
        f"{img}"
        "</picture>"
    )


def _render_fullwidth_html(
    prefix: str,
    fname: str,
    alt: str,
    url: Any = None,
    has_light: bool = False,
) -> str:
    img = _img_tag(prefix, fname, esc(alt), width="100%", has_light=has_light)
    if url:
        return f'<p align="center">\n  <a href="{esc(str(url))}">\n    {img}\n  </a>\n</p>'
    return f'<p align="center">\n  {img}\n</p>'


def _render_cards_html(
    prefix: str,
    card_files: list[tuple[dict[str, Any], str]],
    has_light: bool = False,
) -> str:
    rows: list[str] = []
    for idx in range(0, len(card_files), 2):
        pair = card_files[idx : idx + 2]
        cells = []
        for card, fname in pair:
            alt = esc(card.get("alt") or card.get("title", "Card"))
            img = _img_tag(prefix, fname, alt, width="48.8%", has_light=has_light)
            if card.get("url"):
                cells.append(f'  <a href="{esc(card["url"])}">{img}</a>')
            else:
                cells.append(f"  {img}")
        rows.append("&nbsp;\n".join(cells))
    return '<p align="center">\n' + "\n  <br/>\n".join(rows) + "\n</p>"


def _render_table_html(
    prefix: str,
    fname: str,
    table: dict[str, Any],
    has_light: bool = False,
) -> str:
    if resolve_variant("table", table) == "native":
        return render_table_native(table)
    html = _render_fullwidth_html(prefix, fname, derive_table_alt(table), table.get("url"), has_light=has_light)
    if table.get("copy_fallback"):
        native_md = render_table_native(table)
        html += f"\n\n<details>\n<summary>Copy as Markdown</summary>\n\n{native_md}\n\n</details>"
    return html


def _render_code_html(
    prefix: str,
    fname: str,
    code: dict[str, Any],
    has_light: bool = False,
) -> str:
    variant = resolve_variant("code", code)
    if variant == "native":
        return render_code_native(code)
    html = _render_fullwidth_html(prefix, fname, derive_code_alt(code), code.get("url"), has_light=has_light)
    if code.get("copy_fallback"):
        if variant == "terminal":
            native_md = render_code_native(code, commands_only=True)
            summary = "Copy runnable commands"
        else:
            native_md = render_code_native(code)
            summary = "Copy code"
        html += f"\n\n<details>\n<summary>{summary}</summary>\n\n{native_md}\n\n</details>"
    return html


def _render_diagram_html(
    prefix: str,
    fname: str,
    diagram: dict[str, Any],
    has_light: bool = False,
    preference: str | None = None,
) -> str:
    effective = resolve_diagram_variant(diagram, preference=preference)
    if effective == "native":
        return render_diagram_native(diagram)
    html = _render_fullwidth_html(prefix, fname, derive_diagram_alt(diagram), diagram.get("url"), has_light=has_light)
    if diagram.get("interactive"):
        shape_hint = "layers" if effective == "layers" else "nodes"
        native_md = render_diagram_native(diagram, include_caption=False, shape_hint=shape_hint)
        html += f"\n\n<details>\n<summary>Interactive diagram (Mermaid)</summary>\n\n{native_md}\n\n</details>"
    return html


def _render_section_html(
    prefix: str,
    fname: str,
    sec: dict[str, Any],
    *,
    has_light: bool = False,
) -> str:
    if resolve_variant("section", sec) == "inline":
        badge_html = _img_tag(prefix, fname, "", has_light=has_light)
        return render_section_inline_md(sec, badge_html)
    img_html = _render_fullwidth_html(prefix, fname, derive_section_alt(sec), sec.get("url"), has_light=has_light)
    anchor = resolve_section_anchor(sec)
    if anchor:
        return f'<a id="{anchor}"></a>\n{img_html}'
    return img_html


def _render_prose_html(
    prefix: str,
    fname: str,
    prose: dict[str, Any],
    *,
    has_light: bool = False,
) -> str:
    if resolve_variant("prose", prose) == "native":
        return render_prose_native(prose)
    img_html = _render_fullwidth_html(prefix, fname, derive_prose_alt(prose), prose.get("url"), has_light=has_light)
    anchor = resolve_prose_anchor(prose)
    html = f'<a id="{anchor}"></a>\n{img_html}' if anchor else img_html
    if prose.get("copy_fallback"):
        native_md = render_prose_native(prose, include_anchor=False)
        html += f"\n\n<details>\n<summary>Copy text</summary>\n\n{native_md}\n\n</details>"
    return html


def _render_list_html(
    prefix: str,
    fname: str,
    elist: dict[str, Any],
    *,
    has_light: bool = False,
) -> str:
    if resolve_variant("list", elist) == "native":
        return render_list_native(elist)
    img_html = _render_fullwidth_html(prefix, fname, derive_list_alt(elist), elist.get("url"), has_light=has_light)
    anchor = resolve_list_anchor(elist)
    html = f'<a id="{anchor}"></a>\n{img_html}' if anchor else img_html
    if elist.get("copy_fallback"):
        native_md = render_list_native(elist, include_anchor=False)
        html += f"\n\n<details>\n<summary>Copy list</summary>\n\n{native_md}\n\n</details>"
    return html


def _render_single_block_html(
    block_id: str,
    block: dict[str, Any],
    prefix: str,
    has_light: bool = False,
    diagram_preference: str | None = None,
) -> str:
    btype = block.get("type")
    if btype == "stats":
        if resolve_variant("stats", block) == "native":
            return render_stats_native(block)
        return _render_fullwidth_html(
            prefix, f"stats-{block_id}.svg", derive_stats_alt(block), block.get("url"), has_light=has_light
        )
    if btype == "section":
        if resolve_variant("section", block) == "native":
            return render_section_native(block)
        return _render_section_html(prefix, f"section-{block_id}.svg", block, has_light=has_light)
    if btype == "diagram":
        return _render_diagram_html(
            prefix,
            f"diagram-{block_id}.svg",
            block,
            has_light=has_light,
            preference=diagram_preference,
        )
    if btype == "callout":
        if resolve_variant("callout", block) == "native":
            return render_callout_native(block)
        return _render_fullwidth_html(
            prefix, f"callout-{block_id}.svg", derive_callout_alt(block), block.get("url"), has_light=has_light
        )
    if btype == "table":
        return _render_table_html(prefix, f"table-{block_id}.svg", block, has_light=has_light)
    if btype == "code":
        return _render_code_html(prefix, f"code-{block_id}.svg", block, has_light=has_light)
    if btype == "prose":
        return _render_prose_html(prefix, f"prose-{block_id}.svg", block, has_light=has_light)
    if btype == "list":
        return _render_list_html(prefix, f"list-{block_id}.svg", block, has_light=has_light)
    if btype == "feature":
        if resolve_variant("feature", block) == "native":
            return render_feature_native(block)
        alt = str(block.get("alt") or block.get("title", "Featured work"))
        return _render_fullwidth_html(
            prefix, f"feature-{block_id}.svg", alt, block.get("url"), has_light=has_light
        )
    if btype == "cards":
        b_cards = block.get("cards")
        if not isinstance(b_cards, list) or not b_cards:
            raise ValueError(f"blocks.{block_id}.cards must be a non-empty list")
        for ci, card in enumerate(b_cards):
            if not isinstance(card, dict) or not str(card.get("title", "")).strip():
                raise ValueError(f"blocks.{block_id}.cards[{ci}] requires a non-empty 'title'")
        if resolve_variant("cards", block) == "native":
            return render_cards_native(b_cards)
        card_files: list[tuple[dict[str, Any], str]] = [
            (card, f"card-{block_id}-{slugify(card.get('slug') or str(card['title']))}.svg")
            for card in b_cards
        ]
        return _render_cards_html(prefix, card_files, has_light=has_light)
    raise ValueError(f"unsupported block type {btype!r} for block {block_id!r}")


def render_block_snippets(
    spec: dict[str, Any],
    asset_prefix: str = "./assets",
) -> dict[str, str]:
    """Render HTML snippets for named mid-README blocks keyed by block ID."""
    if "blocks" not in spec or spec["blocks"] is None:
        return {}
    blocks = spec["blocks"]
    if not isinstance(blocks, dict):
        raise ValueError("blocks must be a JSON object mapping block IDs to module definitions")
    prefix = asset_prefix.rstrip("/")
    has_light = _has_light_mode(spec)
    diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))
    out: dict[str, str] = {}
    for bid, block in blocks.items():
        if not isinstance(bid, str) or not BLOCK_ID_RE.fullmatch(bid):
            raise ValueError(f"invalid block ID {bid!r}; must match ^[a-z0-9]+(?:-[a-z0-9]+)*$")
        if not isinstance(block, dict):
            raise ValueError(f"blocks.{bid} must be a JSON object")
        out[bid] = _render_single_block_html(
            bid, block, prefix, has_light=has_light, diagram_preference=diagram_pref
        )
    return out


ATTRIBUTION_LINE = "<sub>Built with [markframe](https://github.com/grassclaw/markframe)</sub>"


def resolve_attribution_mode(spec: dict[str, Any]) -> str:
    """Resolve spec['attribution'] into 'top', 'footer', or 'none'."""
    raw = spec.get("attribution", True)
    if isinstance(raw, bool):
        return "top" if raw else "none"
    if raw in ("top", "footer"):
        return str(raw)
    raise ValueError(f"attribution must be true, false, 'top', or 'footer', got {raw!r}")


def render_footer_block(spec: dict[str, Any]) -> str:
    """Render the managed bottom-of-README attribution snippet when attribution == 'footer'."""
    if resolve_attribution_mode(spec) != "footer":
        return ""
    return f"---\n\n<div align=\"center\">\n\n{ATTRIBUTION_LINE}\n\n</div>\n"


def render_readme(
    spec: dict[str, Any],
    asset_prefix: str,
    nav_files: list[tuple[dict[str, Any], str]],
    card_files: list[tuple[dict[str, Any], str]],
    has_light: bool = False,
    section_files: list[tuple[dict[str, Any], str]] | None = None,
) -> str:
    sections: list[str] = []
    prefix = asset_prefix.rstrip("/")

    if "hero" in spec:
        hero = spec["hero"]
        if resolve_variant("hero", hero) == "native":
            sections.append(render_hero_native(hero))
        else:
            alt = esc(derive_hero_alt(hero))
            hero_url = hero.get("url")
            img = _img_tag(prefix, "hero.svg", alt, width="100%", has_light=has_light)
            if hero_url:
                img = f'<a href="{esc(hero_url)}">{img}</a>'
            sections.append(f'<p align="center">\n  {img}\n</p>')

    nav_variant = resolve_variant("nav", None, explicit=spec.get("nav_variant"))
    if nav_variant == "native" and spec.get("nav"):
        native_nav = render_nav_native(spec["nav"])
        if native_nav:
            sections.append(f'<div align="center">\n\n{native_nav}\n\n</div>')
    elif nav_files:
        pills = [
            f'  <a href="{esc(item["url"])}">'
            f'{_img_tag(prefix, fname, esc(item["label"]), has_light=has_light)}</a>'
            for item, fname in nav_files
        ]
        sections.append('<p align="center">\n' + "&nbsp;\n".join(pills) + "\n</p>")

    if "stats" in spec:
        stats = spec["stats"]
        if resolve_variant("stats", stats) == "native":
            sections.append(render_stats_native(stats))
        else:
            sections.append(
                _render_fullwidth_html(
                    prefix, "stats.svg", derive_stats_alt(stats), stats.get("url"), has_light=has_light
                )
            )

    if "feature" in spec:
        feat = spec["feature"]
        if resolve_variant("feature", feat) == "native":
            sections.append(render_feature_native(feat))
        else:
            alt = str(feat.get("alt") or feat.get("title", "Featured work"))
            sections.append(
                _render_fullwidth_html(
                    prefix, "feature.svg", alt, feat.get("url"), has_light=has_light
                )
            )

    if "diagram" in spec:
        diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))
        sections.append(
            _render_diagram_html(prefix, "diagram.svg", spec["diagram"], has_light=has_light, preference=diagram_pref)
        )

    if "callout" in spec:
        callout = spec["callout"]
        if resolve_variant("callout", callout) == "native":
            sections.append(render_callout_native(callout))
        else:
            sections.append(
                _render_fullwidth_html(
                    prefix, "callout.svg", derive_callout_alt(callout), callout.get("url"), has_light=has_light
                )
            )

    if "table" in spec:
        sections.append(_render_table_html(prefix, "table.svg", spec["table"], has_light=has_light))

    if "code" in spec:
        sections.append(_render_code_html(prefix, "code.svg", spec["code"], has_light=has_light))

    if "prose" in spec:
        sections.append(_render_prose_html(prefix, "prose.svg", spec["prose"], has_light=has_light))

    if "list" in spec:
        sections.append(_render_list_html(prefix, "list.svg", spec["list"], has_light=has_light))

    if section_files:
        for sec, fname in section_files:
            if fname == "":
                sections.append(render_section_native(sec))
            else:
                sections.append(_render_section_html(prefix, fname, sec, has_light=has_light))

    cards_variant = resolve_variant("cards", None, explicit=spec.get("cards_variant"))
    if cards_variant == "native" and spec.get("cards"):
        sections.append(render_cards_native(spec["cards"]))
    elif card_files:
        sections.append(_render_cards_html(prefix, card_files, has_light=has_light))

    footer_lines: list[str] = list(spec.get("footer_lines") or [])
    if resolve_attribution_mode(spec) == "top":
        footer_lines.append(ATTRIBUTION_LINE)

    if footer_lines:
        body = "\n\n".join(footer_lines)
        sections.append(f"---\n\n<div align=\"center\">\n\n{body}\n\n</div>")
    elif spec.get("divider", False):
        sections.append("---")

    if not sections:
        return ""
    return "\n\n".join(sections) + "\n"


def splice_readme_markers(existing: str, rendered_block: str) -> str:
    """Replace the markframe-managed region in existing README text, or prepend it."""
    wrapped = f"{README_START_MARKER}\n{rendered_block.strip()}\n{README_END_MARKER}"
    markers = _scan_markdown_markers(existing, TOP_MARKER_RE)
    if markers:
        if len(markers) != 2 or markers[0][2] != "start" or markers[1][2] != "end":
            raise ValueError("unbalanced markframe README markers")
        start_idx = markers[0][0]
        after_end = markers[1][1]
        return existing[:start_idx] + wrapped + existing[after_end:]
    if not existing.strip():
        return wrapped + "\n"
    return wrapped + "\n\n" + existing.lstrip("\n")


def splice_named_blocks(existing: str, block_snippets: dict[str, str]) -> str:
    """Replace or expand <!-- markframe:block:<id> --> slots outside Markdown code spans/blocks."""
    markers = _scan_markdown_markers(existing, BLOCK_ANY_MARKER_RE)
    if not markers:
        return existing

    out: list[str] = []
    cursor = 0
    open_block: str | None = None
    open_start = 0

    for start, end, token, raw_tag in markers:
        if token.endswith(":start"):
            bid = token[:-6]
            if not BLOCK_ID_RE.fullmatch(bid):
                raise ValueError(f"invalid markframe block marker: {raw_tag!r}")
            if open_block is not None:
                raise ValueError(f"nested or unclosed markframe block marker: {open_block!r} before {bid!r}")
            if bid not in block_snippets:
                raise ValueError(f"unknown markframe block {bid!r} (not defined in spec.blocks)")
            out.append(existing[cursor:start])
            open_block = bid
            open_start = start
        elif token.endswith(":end"):
            bid = token[:-4]
            if not BLOCK_ID_RE.fullmatch(bid):
                raise ValueError(f"invalid markframe block marker: {raw_tag!r}")
            if open_block != bid:
                raise ValueError(f"unbalanced markframe block end marker for {bid!r}")
            snippet = block_snippets[bid].strip()
            out.append(
                f"<!-- markframe:block:{bid}:start -->\n{snippet}\n<!-- markframe:block:{bid}:end -->"
            )
            cursor = end
            open_block = None
        else:
            bid = token
            if not BLOCK_ID_RE.fullmatch(bid):
                raise ValueError(f"invalid markframe block marker: {raw_tag!r}")
            if open_block is not None:
                raise ValueError(f"shorthand block marker {bid!r} inside unclosed block {open_block!r}")
            if bid not in block_snippets:
                raise ValueError(f"unknown markframe block {bid!r} (not defined in spec.blocks)")
            out.append(existing[cursor:start])
            snippet = block_snippets[bid].strip()
            out.append(
                f"<!-- markframe:block:{bid}:start -->\n{snippet}\n<!-- markframe:block:{bid}:end -->"
            )
            cursor = end

    if open_block is not None:
        raise ValueError(f"unclosed markframe block marker: {open_block!r} at offset {open_start}")

    out.append(existing[cursor:])
    return "".join(out)


def splice_footer_markers(existing: str, footer_block: str) -> str:
    """Replace or append the managed bottom-of-README attribution block."""
    markers = _scan_markdown_markers(existing, FOOTER_MARKER_RE)
    if markers:
        if len(markers) != 2 or markers[0][2] != "start" or markers[1][2] != "end":
            raise ValueError("unbalanced markframe footer markers")
        start_idx = markers[0][0]
        after_end = markers[1][1]
        if not footer_block.strip():
            prefix = existing[:start_idx].rstrip("\n")
            suffix = existing[after_end:].lstrip("\n")
            if prefix and suffix:
                return prefix + "\n\n" + suffix
            if prefix:
                return prefix + "\n"
            return suffix
        wrapped = f"{README_FOOTER_START_MARKER}\n{footer_block.strip()}\n{README_FOOTER_END_MARKER}"
        return existing[:start_idx] + wrapped + existing[after_end:]

    if not footer_block.strip():
        return existing
    wrapped = f"{README_FOOTER_START_MARKER}\n{footer_block.strip()}\n{README_FOOTER_END_MARKER}"
    if not existing.strip():
        return wrapped + "\n"
    return existing.rstrip("\n") + "\n\n" + wrapped + "\n"


def _apply_readme_updates(
    existing: str,
    rendered_block: str,
    block_snippets: dict[str, str],
    footer_block: str = "",
) -> str:
    has_top_markers = bool(_scan_markdown_markers(existing, TOP_MARKER_RE))
    if rendered_block.strip() or has_top_markers or not block_snippets:
        updated = splice_readme_markers(existing, rendered_block)
    else:
        updated = existing
    updated = splice_named_blocks(updated, block_snippets)
    return splice_footer_markers(updated, footer_block)


_has_light_mode = has_light_mode


def _protected_mark_paths(spec: dict[str, Any], base_dir: Path | None) -> set[Path]:
    hero = spec.get("hero")
    if not isinstance(hero, dict):
        return set()
    mark = hero.get("mark")
    if not isinstance(mark, dict):
        return set()
    protected: set[Path] = set()
    for key in ("svg_file", "light_svg_file"):
        raw = mark.get(key)
        if not raw:
            continue
        src = Path(str(raw))
        if not src.is_absolute() and base_dir is not None:
            src = base_dir / src
        try:
            protected.add(src.resolve())
        except OSError:
            pass
    return protected


def _protected_mark_path(spec: dict[str, Any], base_dir: Path | None) -> Path | None:
    hero = spec.get("hero")
    if not isinstance(hero, dict):
        return None
    mark = hero.get("mark")
    if not isinstance(mark, dict) or not mark.get("svg_file"):
        return None
    src = Path(str(mark["svg_file"]))
    if not src.is_absolute() and base_dir is not None:
        src = base_dir / src
    try:
        return src.resolve()
    except OSError:
        return None


def _is_orphan_candidate(
    path: Path,
    svgs: dict[str, str],
    protected_mark: Path | set[Path] | None,
) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    if not is_managed_svg_name(path.name) or path.name in svgs:
        return False
    if protected_mark is not None:
        protected_set = protected_mark if isinstance(protected_mark, set) else {protected_mark}
        try:
            if path.resolve() in protected_set:
                return False
        except OSError:
            pass
    return True


def _render_bundle_full(
    spec: dict[str, Any],
    asset_prefix: str = "./assets",
    check: bool = False,
    base_dir: Path | None = None,
) -> tuple[dict[str, str], str, dict[str, str]]:
    """Render all SVG modules, main README markdown block, and named block snippets in memory."""
    palette = resolve_palette(spec)
    has_light = _has_light_mode(spec)
    light_palette = (
        resolve_palette(
            spec,
            palette_key="light_palette",
            overrides_key="light_palette_overrides",
            default_palette="warm-paper",
        )
        if has_light
        else None
    )
    auto_wrap = bool(spec.get("auto_wrap", False))
    default_surface = validate_surface(spec.get("surface"), field="surface")
    svgs: dict[str, str] = {}

    if check:
        layout_errors = validate_layout(spec)
        if layout_errors:
            joined = "\n  - ".join(layout_errors)
            raise ValueError(f"layout check failed:\n  - {joined}")

    def emit(filename: str, svg_text: str) -> None:
        if filename in svgs:
            raise ValueError(
                f"duplicate SVG output filename {filename!r}; set an explicit 'slug' or distinct block ID to disambiguate"
            )
        if check:
            validate_svg(svg_text, filename)
        svgs[filename] = svg_text

    def emit_pair(filename: str, dark_svg: str, light_fn: Any) -> None:
        emit(filename, dark_svg)
        if light_palette is not None:
            emit(_light_svg_name(filename), light_fn(light_palette))

    if "hero" in spec:
        hero = spec["hero"]
        if not isinstance(hero, dict):
            raise ValueError("hero must be a JSON object")
        if resolve_variant("hero", hero) != "native":
            emit_pair(
                "hero.svg",
                render_hero(hero, palette, base_dir=base_dir, auto_wrap=auto_wrap, is_light=False),
                lambda lp: render_hero(hero, lp, base_dir=base_dir, auto_wrap=auto_wrap, is_light=True),
            )

    nav_files: list[tuple[dict[str, Any], str]] = []
    nav_variant = resolve_variant("nav", None, explicit=spec.get("nav_variant"))
    raw_nav = spec.get("nav", [])
    if not isinstance(raw_nav, list):
        raise ValueError("nav must be a list of link objects")
    for ni, item in enumerate(raw_nav):
        if not isinstance(item, dict) or not str(item.get("label", "")).strip():
            raise ValueError(f"nav[{ni}] requires a non-empty 'label'")
        if not str(item.get("url", "")).strip():
            raise ValueError(f"nav[{ni}] requires a non-empty 'url'")
        if nav_variant != "native":
            fname = f"nav-{slugify(item.get('slug') or str(item['label']))}.svg"
            emit_pair(fname, render_nav_pill(item, palette), lambda lp, it=item: render_nav_pill(it, lp))
            nav_files.append((item, fname))

    if "stats" in spec:
        stats = spec["stats"]
        if not isinstance(stats, dict):
            raise ValueError("stats must be a JSON object")
        resolve_surface(stats, default_surface=default_surface, field="stats.surface")
        if resolve_variant("stats", stats) != "native":
            emit_pair(
                "stats.svg",
                render_stats(stats, palette, surface=default_surface),
                lambda lp: render_stats(stats, lp, surface=default_surface),
            )

    if "feature" in spec:
        feat = spec["feature"]
        if not isinstance(feat, dict):
            raise ValueError("feature must be a JSON object")
        if resolve_variant("feature", feat) != "native":
            emit_pair(
                "feature.svg",
                render_feature(feat, palette, auto_wrap=auto_wrap),
                lambda lp: render_feature(feat, lp, auto_wrap=auto_wrap),
            )

    diagram_pref = validate_diagram_preference(spec.get("diagram_preference"))

    if "diagram" in spec:
        diag = spec["diagram"]
        if not isinstance(diag, dict):
            raise ValueError("diagram must be a JSON object")
        resolve_surface(diag, default_surface=default_surface, field="diagram.surface")
        if resolve_diagram_variant(diag, preference=diagram_pref) != "native":
            emit_pair(
                "diagram.svg",
                render_diagram(diag, palette, preference=diagram_pref, surface=default_surface),
                lambda lp: render_diagram(diag, lp, preference=diagram_pref, surface=default_surface),
            )

    if "callout" in spec:
        callout = spec["callout"]
        if not isinstance(callout, dict):
            raise ValueError("callout must be a JSON object")
        resolve_surface(callout, default_surface=default_surface, field="callout.surface")
        if resolve_variant("callout", callout) != "native":
            emit_pair(
                "callout.svg",
                render_callout(callout, palette, auto_wrap=auto_wrap, surface=default_surface),
                lambda lp: render_callout(callout, lp, auto_wrap=auto_wrap, surface=default_surface),
            )

    if "table" in spec:
        table = spec["table"]
        if not isinstance(table, dict):
            raise ValueError("table must be a JSON object")
        resolve_surface(table, default_surface=default_surface, field="table.surface")
        if resolve_variant("table", table) != "native":
            emit_pair(
                "table.svg",
                render_table(table, palette, surface=default_surface),
                lambda lp: render_table(table, lp, surface=default_surface),
            )

    if "code" in spec:
        code = spec["code"]
        if not isinstance(code, dict):
            raise ValueError("code must be a JSON object")
        resolve_surface(code, default_surface=default_surface, field="code.surface")
        if resolve_variant("code", code) != "native":
            emit_pair(
                "code.svg",
                render_code(code, palette, surface=default_surface),
                lambda lp: render_code(code, lp, surface=default_surface),
            )

    if "prose" in spec:
        prose = spec["prose"]
        if not isinstance(prose, dict):
            raise ValueError("prose must be a JSON object")
        resolve_surface(prose, default_surface=default_surface, field="prose.surface")
        if resolve_variant("prose", prose) != "native":
            emit_pair(
                "prose.svg",
                render_prose(prose, palette, surface=default_surface),
                lambda lp: render_prose(prose, lp, surface=default_surface),
            )

    if "list" in spec:
        elist = spec["list"]
        if not isinstance(elist, dict):
            raise ValueError("list must be a JSON object")
        resolve_surface(elist, default_surface=default_surface, field="list.surface")
        if resolve_variant("list", elist) != "native":
            emit_pair(
                "list.svg",
                render_list(elist, palette, surface=default_surface),
                lambda lp: render_list(elist, lp, surface=default_surface),
            )

    section_files: list[tuple[dict[str, Any], str]] = []
    raw_sections = spec.get("sections", [])
    if not isinstance(raw_sections, list):
        raise ValueError("sections must be a list of section objects")
    for si, sec in enumerate(raw_sections):
        if not isinstance(sec, dict) or not _opt_str(sec.get("title")):
            raise ValueError(f"sections[{si}] requires a non-empty 'title'")
        slug_raw = sec.get("slug")
        if slug_raw is not None and not isinstance(slug_raw, str):
            raise ValueError(f"sections[{si}].slug must be a string")
        resolve_surface(sec, default_surface=default_surface, field=f"sections[{si}].surface")
        if resolve_variant("section", sec) == "native":
            section_files.append((sec, ""))
        else:
            slug_src = slug_raw if (isinstance(slug_raw, str) and slug_raw.strip()) else _opt_str(sec.get("title"))
            fname = f"section-{slugify(slug_src)}.svg"
            emit_pair(
                fname,
                render_section(sec, palette, surface=default_surface),
                lambda lp, s=sec: render_section(s, lp, surface=default_surface),
            )
            section_files.append((sec, fname))

    card_files: list[tuple[dict[str, Any], str]] = []
    cards_variant = resolve_variant("cards", None, explicit=spec.get("cards_variant"))
    raw_cards = spec.get("cards", [])
    if not isinstance(raw_cards, list):
        raise ValueError("cards must be a list of card objects")
    for ci, card in enumerate(raw_cards):
        if not isinstance(card, dict) or not str(card.get("title", "")).strip():
            raise ValueError(f"cards[{ci}] requires a non-empty 'title'")
        if cards_variant != "native":
            fname = f"card-{slugify(card.get('slug') or str(card['title']))}.svg"
            emit_pair(
                fname,
                render_card(card, palette, auto_wrap=auto_wrap),
                lambda lp, c=card: render_card(c, lp, auto_wrap=auto_wrap),
            )
            card_files.append((card, fname))

    block_snippets: dict[str, str] = {}
    prefix = asset_prefix.rstrip("/")
    if "blocks" in spec and spec["blocks"] is not None:
        blocks = spec["blocks"]
        if not isinstance(blocks, dict):
            raise ValueError("blocks must be a JSON object mapping block IDs to module definitions")
        for bid, block in blocks.items():
            if not isinstance(bid, str) or not BLOCK_ID_RE.fullmatch(bid):
                raise ValueError(f"invalid block ID {bid!r}; must match ^[a-z0-9]+(?:-[a-z0-9]+)*$")
            if not isinstance(block, dict):
                raise ValueError(f"blocks.{bid} must be a JSON object")
            btype = block.get("type")
            bwrap = block["auto_wrap"] if isinstance(block.get("auto_wrap"), bool) else auto_wrap
            if btype == "stats":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("stats", block) != "native":
                    fname = f"stats-{bid}.svg"
                    emit_pair(
                        fname,
                        render_stats(block, palette, surface=default_surface),
                        lambda lp, b=block: render_stats(b, lp, surface=default_surface),
                    )
            elif btype == "section":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("section", block) != "native":
                    fname = f"section-{bid}.svg"
                    emit_pair(
                        fname,
                        render_section(block, palette, surface=default_surface),
                        lambda lp, b=block: render_section(b, lp, surface=default_surface),
                    )
            elif btype == "diagram":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_diagram_variant(block, preference=diagram_pref) != "native":
                    fname = f"diagram-{bid}.svg"
                    emit_pair(
                        fname,
                        render_diagram(block, palette, preference=diagram_pref, surface=default_surface),
                        lambda lp, b=block: render_diagram(b, lp, preference=diagram_pref, surface=default_surface),
                    )
            elif btype == "callout":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("callout", block) != "native":
                    fname = f"callout-{bid}.svg"
                    emit_pair(
                        fname,
                        render_callout(block, palette, auto_wrap=bwrap, surface=default_surface),
                        lambda lp, b=block, bw=bwrap: render_callout(b, lp, auto_wrap=bw, surface=default_surface),
                    )
            elif btype == "table":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("table", block) != "native":
                    fname = f"table-{bid}.svg"
                    emit_pair(
                        fname,
                        render_table(block, palette, surface=default_surface),
                        lambda lp, b=block: render_table(b, lp, surface=default_surface),
                    )
            elif btype == "code":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("code", block) != "native":
                    fname = f"code-{bid}.svg"
                    emit_pair(
                        fname,
                        render_code(block, palette, surface=default_surface),
                        lambda lp, b=block: render_code(b, lp, surface=default_surface),
                    )
            elif btype == "prose":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("prose", block) != "native":
                    fname = f"prose-{bid}.svg"
                    emit_pair(
                        fname,
                        render_prose(block, palette, surface=default_surface),
                        lambda lp, b=block: render_prose(b, lp, surface=default_surface),
                    )
            elif btype == "list":
                resolve_surface(block, default_surface=default_surface, field=f"blocks.{bid}.surface")
                if resolve_variant("list", block) != "native":
                    fname = f"list-{bid}.svg"
                    emit_pair(
                        fname,
                        render_list(block, palette, surface=default_surface),
                        lambda lp, b=block: render_list(b, lp, surface=default_surface),
                    )
            elif btype == "feature":
                if resolve_variant("feature", block) != "native":
                    fname = f"feature-{bid}.svg"
                    emit_pair(
                        fname,
                        render_feature(block, palette, auto_wrap=bwrap),
                        lambda lp, b=block, bw=bwrap: render_feature(b, lp, auto_wrap=bw),
                    )
            elif btype == "cards":
                b_cards = block.get("cards") or []
                if not isinstance(b_cards, list) or not b_cards:
                    raise ValueError(f"blocks.{bid}.cards must be a non-empty list")
                bvar = resolve_variant("cards", block)
                for ci, card in enumerate(b_cards):
                    if not isinstance(card, dict) or not str(card.get("title", "")).strip():
                        raise ValueError(f"blocks.{bid}.cards[{ci}] requires a non-empty 'title'")
                    if bvar != "native":
                        cfname = f"card-{bid}-{slugify(card.get('slug') or str(card['title']))}.svg"
                        emit_pair(
                            cfname,
                            render_card(card, palette, auto_wrap=bwrap),
                            lambda lp, c=card, bw=bwrap: render_card(c, lp, auto_wrap=bw),
                        )
            else:
                valid = ", ".join(sorted(BLOCK_TYPES))
                raise ValueError(f"blocks.{bid}.type {btype!r} invalid; expected one of: {valid}")
            block_snippets[bid] = _render_single_block_html(
                bid, block, prefix, has_light=has_light, diagram_preference=diagram_pref
            )

    readme_block = render_readme(
        spec,
        asset_prefix,
        nav_files,
        card_files,
        has_light=has_light,
        section_files=section_files,
    )
    return svgs, readme_block, block_snippets


def render_bundle(
    spec: dict[str, Any],
    asset_prefix: str = "./assets",
    check: bool = False,
    base_dir: Path | None = None,
) -> tuple[dict[str, str], str]:
    """Render all SVG modules and README markdown block in memory."""
    svgs, readme_block, _ = _render_bundle_full(
        spec, asset_prefix=asset_prefix, check=check, base_dir=base_dir
    )
    return svgs, readme_block


def verify_from_spec(
    spec: dict[str, Any],
    out_dir: Path,
    readme_path: Path | None = None,
    update_readme_path: Path | None = None,
    asset_prefix: str = "./assets",
    check: bool = True,
    base_dir: Path | None = None,
    check_links: bool = False,
    repo_root: Path | None = None,
    check_contrast: bool = False,
    min_contrast: float = 4.5,
) -> list[str]:
    """Verify rendered SVGs and README match spec.json byte-for-byte without writing."""
    if readme_path is not None and update_readme_path is not None:
        raise ValueError("pass either readme_path or update_readme_path, not both")

    svgs, readme_block, block_snippets = _render_bundle_full(
        spec, asset_prefix=asset_prefix, check=check, base_dir=base_dir
    )
    if check_contrast:
        contrast_errors = validate_spec_contrast(spec, min_ratio=min_contrast)
        if contrast_errors:
            joined = "\n  - ".join(contrast_errors)
            raise ValueError(f"contrast check failed:\n  - {joined}")
    protected_marks = _protected_mark_paths(spec, base_dir)
    drifts: list[str] = []

    for fname, expected in svgs.items():
        dest = out_dir / fname
        if not dest.is_file():
            drifts.append(f"missing SVG: {dest}")
        elif dest.read_text(encoding="utf-8") != expected:
            drifts.append(f"drifted SVG: {dest}")

    if out_dir.is_dir():
        for existing in sorted(out_dir.iterdir()):
            if _is_orphan_candidate(existing, svgs, protected_marks):
                drifts.append(f"orphaned SVG: {existing}")

    footer_block = render_footer_block(spec)
    readme_text: str | None = None
    if readme_path is not None:
        if not readme_path.is_file():
            drifts.append(f"missing README: {readme_path}")
        else:
            readme_text = readme_path.read_text(encoding="utf-8")
            expected_standalone = (
                (readme_block.rstrip("\n") + "\n\n" + footer_block) if (footer_block and readme_block) else (readme_block or footer_block)
            )
            if readme_text != expected_standalone:
                drifts.append(f"drifted README: {readme_path}")
    elif update_readme_path is not None:
        if not update_readme_path.is_file():
            drifts.append(f"missing README: {update_readme_path}")
        else:
            readme_text = update_readme_path.read_text(encoding="utf-8")
            expected_readme = _apply_readme_updates(
                readme_text, readme_block, block_snippets, footer_block=footer_block
            )
            if readme_text != expected_readme:
                drifts.append(f"drifted README block: {update_readme_path}")

    if check_links:
        link_root = repo_root
        if link_root is None:
            target_md = readme_path or update_readme_path
            link_root = target_md.resolve().parent if target_md is not None else (base_dir or Path.cwd())
        drifts.extend(validate_links(spec, link_root, readme_text=readme_text))

    return drifts


def _write_if_changed(dest: Path, content: str) -> bool:
    """Write UTF-8 text to dest only when missing or byte contents differ."""
    payload = content.encode("utf-8")
    try:
        if dest.is_file() and dest.read_bytes() == payload:
            return False
    except OSError:
        pass
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(payload)
    return True


def build_from_spec(
    spec: dict[str, Any],
    out_dir: Path,
    readme_path: Path | None = None,
    update_readme_path: Path | None = None,
    asset_prefix: str = "./assets",
    check: bool = False,
    base_dir: Path | None = None,
    clean: bool = False,
    check_links: bool = False,
    repo_root: Path | None = None,
    check_contrast: bool = False,
    min_contrast: float = 4.5,
) -> list[Path]:
    if readme_path is not None and update_readme_path is not None:
        raise ValueError("pass either readme_path or update_readme_path, not both")

    svgs, rendered_block, block_snippets = _render_bundle_full(
        spec, asset_prefix=asset_prefix, check=check, base_dir=base_dir
    )
    if check_contrast:
        contrast_errors = validate_spec_contrast(spec, min_ratio=min_contrast)
        if contrast_errors:
            joined = "\n  - ".join(contrast_errors)
            raise ValueError(f"contrast check failed:\n  - {joined}")

    footer_block = render_footer_block(spec)
    final_readme: str | None = None
    if readme_path is not None:
        final_readme = (
            (rendered_block.rstrip("\n") + "\n\n" + footer_block) if (footer_block and rendered_block) else (rendered_block or footer_block)
        )
    elif update_readme_path is not None:
        existing = update_readme_path.read_text(encoding="utf-8") if update_readme_path.is_file() else ""
        final_readme = _apply_readme_updates(existing, rendered_block, block_snippets, footer_block=footer_block)

    if check_links:
        link_root = repo_root
        if link_root is None:
            target_md = readme_path or update_readme_path
            link_root = target_md.resolve().parent if target_md is not None else (base_dir or Path.cwd())
        link_errors = validate_links(spec, link_root, readme_text=final_readme)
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
        protected_marks = _protected_mark_paths(spec, base_dir)
        for existing in sorted(out_dir.iterdir()):
            if _is_orphan_candidate(existing, svgs, protected_marks):
                existing.unlink()

    if readme_path is not None and final_readme is not None:
        _write_if_changed(readme_path, final_readme)
    elif update_readme_path is not None and final_readme is not None:
        _write_if_changed(update_readme_path, final_readme)

    return written

