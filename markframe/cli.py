#!/usr/bin/env python3
"""markframe -- Render webpage-grade, GitHub-safe SVG modules and README layouts.

Zero third-party dependencies (Python 3.9+ standard library only).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any

from markframe import __version__
from markframe.compile import (
    COMPILE_HEADING_VARIANTS,
    COMPILE_LINK_MODES,
    COMPILE_MODES,
    build_from_markdown,
    compile_markdown,
    parse_markdown_blocks,
    resolve_compile_mode,
    verify_from_markdown,
    warn_compile_mobile,
)
from markframe.components.boxed import (
    render_callout,
    render_callout_boxed,
    render_code,
    render_diagram,
    render_diagram_boxed,
    render_list,
    render_prose,
    render_section,
    render_section_boxed,
    render_stats,
    render_stats_boxed,
    render_table,
)
from markframe.components.callout import (
    CALLOUT_PRESETS,
    CALLOUT_VARIANTS,
    CALLOUT_WIDTH,
    collect_callout_urls,
    derive_callout_alt,
    render_callout_native,
    render_callout_svg,
    validate_callout_layout,
)
from markframe.components.code import (
    CODE_VARIANTS,
    CODE_WIDTH,
    DIFF_OPS,
    TERMINAL_KINDS,
    collect_code_urls,
    derive_code_alt,
    render_code_native,
    render_code_svg,
    validate_code_layout,
)
from markframe.components.diagram import (
    DIAGRAM_KINDS,
    DIAGRAM_PREFERENCES,
    DIAGRAM_VARIANTS,
    DIAGRAM_WIDTH,
    collect_diagram_urls,
    derive_diagram_alt,
    render_diagram_layers_svg,
    render_diagram_native,
    render_diagram_schematic_svg,
    resolve_diagram_variant,
    validate_diagram_layout,
    validate_diagram_preference,
)
from markframe.components.elist import (
    LIST_VARIANTS,
    LIST_WIDTH,
    collect_list_urls,
    derive_list_alt,
    render_list_native,
    render_list_svg,
    resolve_list_anchor,
    validate_list_layout,
)
from markframe.components.hero import (
    render_card,
    render_feature,
    render_hero,
    render_nav_pill,
)
from markframe.components.prose import (
    PROSE_VARIANTS,
    PROSE_WIDTH,
    collect_prose_urls,
    derive_prose_alt,
    render_prose_native,
    render_prose_svg,
    resolve_prose_anchor,
    validate_prose_layout,
)
from markframe.components.richtext import (
    RICHTEXT_WIDTH,
    parse_inline_spans,
    render_richtext_list_svg,
    render_richtext_paragraph_svg,
)
from markframe.components.section import (
    SECTION_LEVELS,
    SECTION_VARIANTS,
    SECTION_WIDTH,
    collect_section_urls,
    derive_section_alt,
    render_section_inline_badge_svg,
    render_section_inline_md,
    render_section_native,
    render_section_svg,
    resolve_section_anchor,
    resolve_section_level,
    validate_section_layout,
)
from markframe.components.stats import (
    STATS_VARIANTS,
    STATS_WIDTH,
    collect_stats_urls,
    derive_stats_alt,
    render_stats_native,
    render_stats_svg,
    validate_stats_layout,
)
from markframe.components.table import (
    TABLE_ALIGNS,
    TABLE_STYLES,
    TABLE_VARIANTS,
    TABLE_WIDTH,
    collect_table_urls,
    derive_table_alt,
    render_table_native,
    render_table_svg,
    validate_table_layout,
)
from markframe.metrics import (
    BLOCK_ANY_MARKER_RE,
    BLOCK_ID_RE,
    BLOCK_TYPES,
    CROSS_PLATFORM_MARGIN,
    MANAGED_SVG_RE,
    FOOTER_MARKER_RE,
    MONO,
    MONO_ADVANCE_EM,
    README_END_MARKER,
    README_FOOTER_END_MARKER,
    README_FOOTER_START_MARKER,
    README_START_MARKER,
    SANS,
    SANS_WIDTHS,
    SERIF,
    SERIF_WIDTHS,
    TOP_MARKER_RE,
    _has_control_char,
    _opt_str,
    _single_line_opt,
    _strip_inline_code_spans,
    chip_width,
    derive_hero_alt,
    diagram_arrow_gap,
    esc,
    extract_markdown_anchors,
    feature_cta_width,
    github_heading_slug,
    is_managed_svg_name,
    is_safe_url,
    measure_text_px,
    nav_pill_width,
    resolve_lines,
    section_meta_width,
    slugify,
    wrap_text_lines,
)
from markframe.native import (
    render_cards_native,
    render_feature_native,
    render_hero_native,
    render_nav_native,
)
from markframe.palettes import (
    CONTRAST_SURFACE_TOKENS,
    CONTRAST_TEXT_TOKENS,
    PALETTES,
    _deep_merge_spec,
    _hex_luminance,
    _is_light_preset,
    _looks_dark_palette,
    _looks_light_palette,
    _resolve_relative_mark_paths,
    adjust_color_for_contrast,
    color_of,
    contrast_ratio,
    enforce_palette_contrast,
    fix_theme_contrast,
    has_light_mode,
    load_spec,
    load_spec_with_deps,
    resolve_palette,
    validate_palette_contrast,
    validate_spec_contrast,
)
from markframe.preview import (
    _render_preview_body,
    _render_preview_bold_and_links,
    _render_preview_footer_line,
    _render_preview_inline_md,
    _render_preview_native_md,
    _render_preview_parts,
    _render_preview_readme,
    _spec_watch_paths,
    _split_gfm_row,
    _watch_fingerprint,
    build_preview_html,
    create_preview_server,
    handle_preview_request,
)
from markframe.brand import apply_brand, brand_theme, load_brand, validate_brand
from markframe.registry import (
    COMPONENT_REGISTRY,
    get_component,
    list_components,
    resolve_variant,
)
from markframe.scaffold import (
    _BRAND_CSS_CANDIDATES,
    _MARKFRAME_THEME_ALLOWED_KEYS,
    _MARKFRAME_THEME_REQUIRED_ANY,
    _detect_repo_metadata,
    _discover_brand_css,
    _discover_brand_mark,
    _discover_brand_theme,
    _extract_css_for_palette,
    _fit_single_line,
    _fit_wrapped_lines,
    _is_within_dir,
    _parse_readme_summary,
    _parse_readme_tables,
    _strip_markdown_inline,
    find_readme_file,
    insert_full_init_markers,
    scaffold_spec_from_repo,
)
from markframe.splicer import (
    ATTRIBUTION_LINE,
    _apply_readme_updates,
    _find_markers_outside_code_spans,
    _has_light_mode,
    _img_tag,
    _is_orphan_candidate,
    _light_svg_name,
    _protected_mark_path,
    _render_bundle_full,
    _render_cards_html,
    _render_code_html,
    _render_diagram_html,
    _render_fullwidth_html,
    _render_list_html,
    _render_prose_html,
    _render_section_html,
    _render_single_block_html,
    _render_table_html,
    _scan_markdown_markers,
    build_from_spec,
    render_block_snippets,
    render_bundle,
    render_footer_block,
    render_readme,
    resolve_attribution_mode,
    splice_footer_markers,
    splice_named_blocks,
    splice_readme_markers,
    verify_from_spec,
)
from markframe.surface import (
    DEFAULT_SURFACE,
    SURFACES,
    resolve_surface,
    validate_surface,
)
from markframe.theme import (
    CSS_TOKEN_ALIASES,
    _extract_svg_brand_colors,
    _parse_css_var_call,
    _parse_css_vars,
    _partition_css_blocks,
    _resolve_css_vars,
    extract_dual_palette_from_css,
    extract_dual_palette_from_svg,
    extract_palette_from_css,
    extract_palette_from_svg,
    normalize_css_color,
)
from markframe.validate import (
    FORBIDDEN_STYLE_PATTERNS,
    FORBIDDEN_SVG_PATTERNS,
    SAFE_ANIMATE_ATTRS,
    SAFE_ARTWORK_ATTRS,
    SAFE_ARTWORK_TAGS,
    SAFE_ATTR_VAL_RE,
    SAFE_CLASS_RE,
    SAFE_ID_RE,
    SAFE_PATH_D_RE,
    SAFE_TRANSFORM_RE,
    SAFE_VIEWBOX_RE,
    SKIP_GEOMETRY_CONTAINERS,
    URL_REF_RE,
    _check_variant,
    _collect_visible_paths,
    _local_tag,
    _sanitize_artwork_element,
    _sanitize_style_text,
    _validate_callout_boxed_layout,
    _validate_callout_layout,
    _validate_cards_layout,
    _validate_diagram_boxed_layout,
    _validate_diagram_layout,
    _validate_feature_layout,
    _validate_section_boxed_layout,
    _validate_section_layout,
    _validate_stats_boxed_layout,
    _validate_stats_layout,
    load_mark_artwork,
    load_mark_geometry,
    validate_layout,
    validate_links,
    validate_svg,
    warn_mobile_readability,
)

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="markframe",
        description="Render webpage-grade, GitHub-safe SVG modules and README layouts.",
        epilog=(
            "subcommands:\n"
            "  render <spec.json>   Render SVGs and README (default when a spec path is passed)\n"
            "  compile <source.md>  Compile Markdown source into dark/light SVGs (--mode hybrid|editorial)\n"
            "  init [repo]          Deterministically scaffold a starter spec.json from repo files\n"
            "  theme --from-css F   Extract a reusable theme JSON from CSS custom properties\n"
            "  preview <spec.json>  Serve a live-reloading GitHub-styled local preview\n"
            "\n"
            "Pass --json with any subcommand to report the run as one JSON object with\n"
            "seven fields: tool, version, command, ok, outputs, errors, warnings."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("spec", nargs="?", help="Path to markframe JSON spec file.")
    parser.add_argument("-o", "--out", default="./assets", help="Directory for generated SVG files.")
    parser.add_argument("--readme", default=None, help="Optional path to overwrite with generated README.md.")
    parser.add_argument(
        "--update-readme",
        default=None,
        help="Optional path to update non-destructively between markframe start/end HTML comment markers.",
    )
    parser.add_argument(
        "--asset-prefix",
        default="./assets",
        help="Relative path prefix used inside generated README.md (default: ./assets).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate every generated SVG for XML, GitHub safety, and deterministic layout bounds.",
    )
    parser.add_argument(
        "--check-links",
        action="store_true",
        help="Verify local relative URLs and README heading anchors exist.",
    )
    parser.add_argument(
        "--check-contrast",
        action="store_true",
        help="Enforce WCAG AA contrast ratios across dark and light surfaces and text/accent tokens.",
    )
    parser.add_argument(
        "--min-contrast",
        type=float,
        default=4.5,
        help="Minimum WCAG contrast ratio enforced by --check-contrast (default: 4.5).",
    )
    parser.add_argument(
        "--warn-mobile",
        action="store_true",
        help="Emit non-fatal readability warnings for modules that scale tightly at 390px mobile width.",
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="Optional root directory for --check-links (defaults to README parent or spec directory).",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Check committed SVGs and README match spec.json byte-for-byte without writing files.",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove stale markframe-generated SVGs in --out no longer referenced by spec.json.",
    )
    parser.add_argument(
        "--brand",
        default=None,
        help="Path to a shared brand file (brand.schema.json); wins over the spec's own \"brand\" key.",
    )
    parser.add_argument(
        "--list-palettes",
        action="store_true",
        help="Print built-in palette names and exit.",
    )
    parser.add_argument(
        "--list-components",
        action="store_true",
        help="Print registered components with their default and supported variants and exit.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser.parse_args(argv)


def _brand_flag_path(value: str | None) -> Path | None:
    """Return the --brand flag as a path, refusing a blank value instead of ignoring it."""
    if value is None:
        return None
    if not value.strip():
        raise ValueError(f"brand file {value!r} is not a file")
    return Path(value)


# Paths written by the current command, reported under "outputs" by --json.
_JSON_OUTPUTS: list[Path] = []
_JSON_EPILOG = "Pass --json to report the run as one JSON object in place of the text output."


def _json_report(command: str, code: int, stderr_text: str, usage_error: bool = False) -> str:
    """Summarize one finished command as the JSON object emitted by --json."""
    errors: list[str] = []
    warnings: list[str] = []
    for line in stderr_text.splitlines():
        if not line.strip():
            continue
        if usage_error:
            # argparse prints usage lines, then one "<prog>: error: <message>" line.
            if ": error: " in line and not line.startswith(" "):
                errors.append(line.split(": error: ", 1)[1])
        elif line.startswith("warning: "):
            warnings.append(line[len("warning: ") :])
        elif line.startswith("note: "):
            warnings.append(line[len("note: ") :])
        elif line.startswith("error: "):
            errors.append(line[len("error: ") :])
        elif line.startswith("drift: "):
            errors.append(line[len("drift: ") :])
        elif line.startswith("  - ") and errors:
            errors.append(line[4:])
        elif code != 0:
            errors.append(line)
        else:
            warnings.append(line)
    report = {
        "tool": "markframe",
        "version": __version__,
        "command": command,
        "ok": code == 0,
        "outputs": [str(p.resolve()) for p in _JSON_OUTPUTS],
        "errors": errors,
        "warnings": warnings,
    }
    return json.dumps(report, indent=2)


def cmd_preview(argv: list[str], json_mode: bool = False) -> int:
    parser = argparse.ArgumentParser(
        prog="markframe preview",
        description="Serve a live-reloading GitHub-styled local preview or export a standalone HTML snapshot.",
        epilog=_JSON_EPILOG + " With --json, preview requires --export-html.",
    )
    parser.add_argument("spec", help="Path to markframe JSON spec file.")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=4173, help="TCP port to listen on (default: 4173).")
    parser.add_argument(
        "--readme",
        default=None,
        help="Optional README.md path to weave live Markframe modules into full Markdown prose.",
    )
    parser.add_argument(
        "--export-html",
        default=None,
        help="Write a self-contained HTML preview snapshot to this path and exit instead of serving.",
    )
    args = parser.parse_args(argv)

    if json_mode and not args.export_html:
        print("error: preview --json requires --export-html (a live server never finishes)", file=sys.stderr)
        return 2
    spec_path = Path(args.spec)
    if not spec_path.is_file():
        print(f"error: spec file not found: {spec_path}", file=sys.stderr)
        return 2
    readme_path = Path(args.readme) if args.readme else None
    if readme_path is not None and not readme_path.is_file():
        print(f"error: README file not found: {readme_path}", file=sys.stderr)
        return 2

    if args.export_html:
        html_doc, _ = build_preview_html(spec_path, standalone=True, readme_path=readme_path)
        dest = Path(args.export_html)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(html_doc, encoding="utf-8")
        _JSON_OUTPUTS.append(dest)
        print(f"wrote preview snapshot to {dest}")
        return 0

    server = create_preview_server(spec_path, host=args.host, port=args.port, readme_path=readme_path)
    print(f"markframe preview listening on http://{args.host}:{args.port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def cmd_init(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="markframe init",
        description="Deterministically scaffold a starter spec.json from repository files.",
        epilog=_JSON_EPILOG,
    )
    parser.add_argument("repo", nargs="?", default=".", help="Repository directory to inspect (default: .).")
    parser.add_argument(
        "-o",
        "--out",
        default=None,
        help="Path for generated spec.json (default: <repo>/brand/readme/spec.json).",
    )
    parser.add_argument("--palette", default="spectral-navy", help="Built-in palette name (default: spectral-navy).")
    parser.add_argument("--extends", default=None, help="Optional relative path to a shared theme JSON.")
    parser.add_argument(
        "--from-css",
        default=None,
        help="Optional CSS file containing :root custom properties to extract project brand colors from.",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Scaffold full-page blocks (monograph H2 headers, compact booktabs tables) and managed footer attribution.",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing spec.json if present.")
    parser.add_argument("--render", action="store_true", help="Immediately render SVGs with --check after scaffolding.")
    parser.add_argument(
        "--update-readme",
        default=None,
        help="Optional README.md path to update non-destructively when --render is set.",
    )
    args = parser.parse_args(argv)

    repo_dir = Path(args.repo).resolve()
    if not repo_dir.is_dir():
        print(f"error: repository directory not found: {repo_dir}", file=sys.stderr)
        return 2
    if args.extends and args.from_css:
        print("error: --extends and --from-css cannot be combined", file=sys.stderr)
        return 2
    if args.palette not in PALETTES and not args.extends:
        valid = ", ".join(sorted(PALETTES))
        print(f"error: unknown palette {args.palette!r}; expected one of: {valid}", file=sys.stderr)
        return 2
    from_css_path: Path | None = None
    if args.from_css:
        from_css_path = Path(args.from_css)
        if not from_css_path.is_file():
            print(f"error: CSS file not found: {from_css_path}", file=sys.stderr)
            return 2

    spec_out = Path(args.out) if args.out else (repo_dir / "brand" / "readme" / "spec.json")
    if spec_out.exists() and not args.force:
        print(f"error: {spec_out} already exists (pass --force to overwrite)", file=sys.stderr)
        return 1

    try:
        spec = scaffold_spec_from_repo(
            repo_dir,
            palette=args.palette,
            extends=args.extends,
            spec_out=spec_out,
            from_css=from_css_path,
            full=args.full,
        )
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    spec_out.parent.mkdir(parents=True, exist_ok=True)
    spec_out.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    _JSON_OUTPUTS.append(spec_out)
    print(f"scaffolded {spec_out}")
    if from_css_path is not None:
        dark_n = len(spec.get("palette_overrides") or {})
        light_n = len(spec.get("light_palette_overrides") or {})
        if dark_n or light_n:
            print(f"extracted brand CSS from {from_css_path} ({dark_n} dark, {light_n} light token override(s))")
        else:
            print(f"warning: no recognized Markframe CSS tokens found in {from_css_path}", file=sys.stderr)
    elif not args.extends:
        if "extends" in spec:
            print(f"detected shared brand theme: {spec['extends']}")
        elif spec.get("palette_overrides") or spec.get("light_palette_overrides"):
            dark_n = len(spec.get("palette_overrides") or {})
            light_n = len(spec.get("light_palette_overrides") or {})
            print(f"detected repo brand CSS ({dark_n} dark, {light_n} light token override(s))")

    if args.render:
        orig_readme_text: str | None = None
        update_md = Path(args.update_readme) if args.update_readme else None
        try:
            loaded = load_spec(spec_out)
            out_dir = spec_out.resolve().parent
            prefix_anchor = update_md.resolve().parent if update_md is not None else repo_dir
            rel_raw = Path(os.path.relpath(out_dir, prefix_anchor)).as_posix()
            if rel_raw == ".":
                rel_prefix = "."
            elif rel_raw.startswith(("./", "../")):
                rel_prefix = rel_raw
            else:
                rel_prefix = f"./{rel_raw}"
            if args.full and update_md is not None and update_md.is_file():
                orig_readme_text = update_md.read_text(encoding="utf-8")
                marked = insert_full_init_markers(orig_readme_text, loaded)
                if marked != orig_readme_text:
                    update_md.write_text(marked, encoding="utf-8")
            written = build_from_spec(
                loaded,
                out_dir,
                update_readme_path=update_md,
                asset_prefix=rel_prefix,
                check=True,
                check_links=True,
                base_dir=out_dir,
                repo_root=repo_dir,
            )
            _JSON_OUTPUTS.extend(written)
            if update_md is not None:
                _JSON_OUTPUTS.append(update_md)
            print(f"rendered {len(written)} SVG module(s) into {out_dir}")
        except (ValueError, OSError) as exc:
            if orig_readme_text is not None and update_md is not None:
                update_md.write_text(orig_readme_text, encoding="utf-8")
            print(f"error: {exc}", file=sys.stderr)
            return 1
    return 0


def cmd_theme(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="markframe theme",
        description="Extract or audit a reusable Markframe theme JSON from CSS custom properties or an SVG mark.",
        epilog=_JSON_EPILOG + " Pass -o as well, since the theme printed to stdout is not reported.",
    )
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--from-css", default=None, help="Path to a CSS file containing :root custom properties.")
    src_group.add_argument("--from-svg", default=None, help="Path to an SVG logo/icon to extract brand hues from.")
    src_group.add_argument(
        "--check",
        dest="check_file",
        default=None,
        help="Path to an existing theme.json or spec.json to audit (and optionally --fix-contrast).",
    )
    parser.add_argument(
        "--base",
        default="spectral-navy",
        help="Built-in base palette to inherit unmatched tokens from (default: spectral-navy).",
    )
    parser.add_argument(
        "--dual",
        action="store_true",
        help="Extract both dark and light overrides (protecting dark SVGs from light-only stylesheets).",
    )
    parser.add_argument(
        "--light-base",
        default=None,
        help="Built-in light palette used with --dual (default: warm-paper).",
    )
    parser.add_argument(
        "--check-contrast",
        action="store_true",
        help="Fail non-zero if any resolved dark/light text or accent token falls below --min-contrast.",
    )
    parser.add_argument(
        "--fix-contrast",
        action="store_true",
        help="Hue-preserve adjust failing text/accent tokens until dark & light palettes clear --min-contrast.",
    )
    parser.add_argument(
        "--min-contrast",
        type=float,
        default=4.5,
        help="Minimum WCAG contrast ratio for --check-contrast / --fix-contrast (default: 4.5).",
    )
    parser.add_argument("-o", "--out", default=None, help="Optional output path for theme JSON (prints to stdout if omitted).")
    args = parser.parse_args(argv)

    if args.min_contrast < 1.0 or args.min_contrast > 21.0:
        print("error: --min-contrast must be between 1.0 and 21.0", file=sys.stderr)
        return 2
    if args.light_base is not None and not args.dual:
        print("error: --light-base requires --dual", file=sys.stderr)
        return 2
    if args.base not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        print(f"error: unknown base palette {args.base!r}; expected one of: {valid}", file=sys.stderr)
        return 2
    light_base = args.light_base if args.light_base is not None else "warm-paper"
    if args.dual and light_base not in PALETTES:
        valid = ", ".join(sorted(PALETTES))
        print(f"error: unknown light palette {light_base!r}; expected one of: {valid}", file=sys.stderr)
        return 2

    if args.check_file:
        check_path = Path(args.check_file)
        if not check_path.is_file():
            print(f"error: theme/spec file not found: {check_path}", file=sys.stderr)
            return 2
        try:
            loaded = load_spec(check_path)
            if args.fix_contrast:
                raw_data = json.loads(check_path.read_text(encoding="utf-8"))
                if not isinstance(raw_data, dict):
                    raise ValueError(f"{check_path}: expected a JSON object")
                parent_merged: dict[str, Any] | None = None
                raw_extends = raw_data.get("extends")
                if raw_extends:
                    parent_refs = [raw_extends] if isinstance(raw_extends, str) else list(raw_extends)
                    parent_merged = {}
                    for pref in parent_refs:
                        p_path = Path(str(pref))
                        if not p_path.is_absolute():
                            p_path = (check_path.resolve().parent / p_path).resolve()
                        p_spec, _ = load_spec_with_deps(p_path)
                        parent_merged = _deep_merge_spec(parent_merged, p_spec)
                fixed_resolved = fix_theme_contrast(
                    loaded, min_ratio=args.min_contrast, parent_spec=parent_merged
                )
                output_obj = dict(raw_data)
                if "palette_overrides" in fixed_resolved:
                    output_obj["palette_overrides"] = fixed_resolved["palette_overrides"]
                else:
                    output_obj.pop("palette_overrides", None)
                if has_light_mode(loaded):
                    if "light_palette_overrides" in fixed_resolved:
                        output_obj["light_palette_overrides"] = fixed_resolved["light_palette_overrides"]
                    else:
                        output_obj.pop("light_palette_overrides", None)
                final_effective = (
                    _deep_merge_spec(parent_merged, output_obj) if parent_merged is not None else output_obj
                )
                if "brand" in raw_data:
                    # Keep only overrides the spec had or the fix changed, so the spec still follows its brand.
                    for ov_key in ("palette_overrides", "light_palette_overrides"):
                        own = raw_data.get(ov_key) or {}
                        before = loaded.get(ov_key) or {}
                        kept = {
                            tok: val
                            for tok, val in (fixed_resolved.get(ov_key) or {}).items()
                            if tok in own or val.lower() != str(before.get(tok, "")).lower()
                        }
                        if kept:
                            output_obj[ov_key] = kept
                        else:
                            output_obj.pop(ov_key, None)
                    final_effective = fixed_resolved
                remaining = validate_spec_contrast(final_effective, min_ratio=args.min_contrast)
                if remaining:
                    print("error: contrast check still fails after --fix-contrast (adjust surface colors):", file=sys.stderr)
                    for err in remaining:
                        print(f"  - {err}", file=sys.stderr)
                    return 1
                rendered_json = json.dumps(output_obj, indent=2) + "\n"
                if args.out:
                    out_path = Path(args.out)
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_text(rendered_json, encoding="utf-8")
                    _JSON_OUTPUTS.append(out_path)
                    print(f"wrote contrast-fixed theme to {out_path}")
                else:
                    sys.stdout.write(rendered_json)
                return 0
            errors = validate_spec_contrast(loaded, min_ratio=args.min_contrast)
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if errors:
            print("error: contrast check failed:", file=sys.stderr)
            for err in errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print(f"contrast OK (>= {args.min_contrast:.2f}:1): {check_path}")
        return 0

    if args.from_svg:
        svg_path = Path(args.from_svg)
        if not svg_path.is_file():
            print(f"error: SVG file not found: {svg_path}", file=sys.stderr)
            return 2
        try:
            svg_text = svg_path.read_text(encoding="utf-8")
            if args.dual:
                theme = extract_dual_palette_from_svg(
                    svg_text,
                    base_palette=args.base,
                    light_palette=light_base,
                    fix_contrast=True,
                    min_ratio=args.min_contrast,
                )
            else:
                theme = extract_palette_from_svg(
                    svg_text,
                    base_palette=args.base,
                    fix_contrast=True,
                    min_ratio=args.min_contrast,
                )
        except (ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    else:
        css_path = Path(args.from_css)
        if not css_path.is_file():
            print(f"error: CSS file not found: {css_path}", file=sys.stderr)
            return 2
        try:
            css_text = css_path.read_text(encoding="utf-8")
            if args.dual:
                theme = extract_dual_palette_from_css(
                    css_text,
                    base_palette=args.base,
                    light_palette=light_base,
                )
            else:
                theme = extract_palette_from_css(css_text, base_palette=args.base)
            if args.fix_contrast:
                theme = fix_theme_contrast(theme, min_ratio=args.min_contrast)
        except (ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    if args.check_contrast:
        contrast_errors = validate_spec_contrast(theme, min_ratio=args.min_contrast)
        if contrast_errors:
            print("error: contrast check failed:", file=sys.stderr)
            for err in contrast_errors:
                print(f"  - {err}", file=sys.stderr)
            return 1

    rendered_json = json.dumps(theme, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered_json, encoding="utf-8")
        _JSON_OUTPUTS.append(out_path)
        dark_n = len(theme.get("palette_overrides") or {})
        light_n = len(theme.get("light_palette_overrides") or {})
        if args.dual:
            print(f"wrote {out_path} ({dark_n} dark, {light_n} light token override(s))")
        else:
            print(f"wrote {out_path} ({dark_n} token override(s))")
    else:
        sys.stdout.write(rendered_json)
    return 0


def cmd_render(argv: list[str], json_mode: bool = False) -> int:
    args = parse_args(argv)
    if json_mode and (args.list_palettes or args.list_components):
        flag = "--list-palettes" if args.list_palettes else "--list-components"
        print(f"error: {flag} prints text and takes no --json", file=sys.stderr)
        return 2
    if args.list_palettes:
        for name in sorted(PALETTES):
            print(name)
        return 0
    if args.list_components:
        for comp in list_components():
            variants = ", ".join(comp.variants)
            print(f"{comp.name} (default: {comp.default_variant}) -- variants: {variants}")
        return 0
    if not args.spec:
        print("error: spec path is required (or pass --list-palettes / --list-components)", file=sys.stderr)
        return 2

    spec_path = Path(args.spec)
    if not spec_path.is_file():
        print(f"error: spec file not found: {spec_path}", file=sys.stderr)
        return 2

    try:
        spec = load_spec(spec_path, brand_path=_brand_flag_path(args.brand))
        out_dir = Path(args.out)
        readme_path = Path(args.readme) if args.readme else None
        update_readme_path = Path(args.update_readme) if args.update_readme else None
        repo_root = Path(args.repo_root) if args.repo_root else None
        base_dir = spec_path.resolve().parent

        if args.min_contrast < 1.0 or args.min_contrast > 21.0:
            print("error: --min-contrast must be between 1.0 and 21.0", file=sys.stderr)
            return 2

        if args.warn_mobile:
            for msg in warn_mobile_readability(spec):
                print(f"warning: {msg}", file=sys.stderr)

        if args.verify:
            drifts = verify_from_spec(
                spec,
                out_dir,
                readme_path=readme_path,
                update_readme_path=update_readme_path,
                asset_prefix=args.asset_prefix,
                check=True,
                base_dir=base_dir,
                check_links=args.check_links,
                repo_root=repo_root,
                check_contrast=args.check_contrast,
                min_contrast=args.min_contrast,
            )
            if drifts:
                for item in drifts:
                    print(f"drift: {item}", file=sys.stderr)
                return 1
            print(f"verified {out_dir} matches {spec_path}")
            return 0

        written = build_from_spec(
            spec,
            out_dir,
            readme_path=readme_path,
            update_readme_path=update_readme_path,
            asset_prefix=args.asset_prefix,
            check=args.check,
            base_dir=base_dir,
            clean=args.clean,
            check_links=args.check_links,
            repo_root=repo_root,
            check_contrast=args.check_contrast,
            min_contrast=args.min_contrast,
        )
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    _JSON_OUTPUTS.extend(written)
    _JSON_OUTPUTS.extend(p for p in (readme_path, update_readme_path) if p is not None)
    print(f"rendered {len(written)} SVG module(s) into {args.out}")
    if args.readme:
        print(f"wrote {args.readme}")
    if args.update_readme:
        print(f"updated {args.update_readme}")
    return 0


def cmd_compile(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="markframe compile",
        description=(
            "Compile a Markdown source document into GitHub-safe dark/light SVG modules "
            "using hybrid (engineering repo) or editorial (full visual) mode."
        ),
        epilog=_JSON_EPILOG + " Pass --readme as well, since Markdown printed to stdout is not reported.",
    )
    parser.add_argument("source", help="Path to source Markdown file (e.g. README.src.md).")
    parser.add_argument(
        "--mode",
        choices=COMPILE_MODES,
        default=None,
        help="Compilation mode: 'hybrid' (default, native prose + styled headers/tables/alerts) or 'editorial' (all bands as SVG).",
    )
    parser.add_argument(
        "--spec",
        default=None,
        help="Optional spec.json or theme.json providing palette, hero/nav top block, named blocks, or footer attribution.",
    )
    parser.add_argument(
        "--palette",
        default=None,
        help="Dark/base palette name override (default: spec palette or 'spectral-navy').",
    )
    parser.add_argument(
        "--light-palette",
        default=None,
        help="Light palette name override, or 'none' to disable light-mode SVGs (default: spec or 'warm-paper').",
    )
    parser.add_argument(
        "--surface",
        choices=SURFACES,
        default=None,
        help="SVG surface backdrop mode override ('canvas' or 'transparent').",
    )
    parser.add_argument(
        "--heading-variant",
        choices=COMPILE_HEADING_VARIANTS,
        default=None,
        help="Section heading variant (default: 'inline' in hybrid mode, 'monograph' in editorial mode).",
    )
    parser.add_argument(
        "--link-mode",
        choices=COMPILE_LINK_MODES,
        default="extract",
        help="Editorial mode inline-link handling: 'extract' (link bar below SVG) or 'native' (keep linked paragraphs native Markdown).",
    )
    fb_group = parser.add_mutually_exclusive_group()
    fb_group.add_argument(
        "--copy-fallback",
        action="store_true",
        default=None,
        help="Emit collapsible <details> copyable Markdown drawers under all compiled SVG tables, code, prose, and lists.",
    )
    fb_group.add_argument(
        "--no-copy-fallback",
        action="store_true",
        help="Suppress collapsible <details> copyable Markdown drawers on compiled SVG blocks.",
    )
    parser.add_argument(
        "--brand",
        default=None,
        help="Path to a shared brand file (brand.schema.json); wins over the --spec file's own \"brand\" key.",
    )
    parser.add_argument("-o", "--out", default="./assets", help="Directory for generated SVG files.")
    parser.add_argument(
        "--readme",
        default=None,
        help="Output README path to write or verify (must differ from source; prints compiled Markdown to stdout if omitted).",
    )
    parser.add_argument(
        "--asset-prefix",
        default="./assets",
        help="Relative path prefix used inside compiled Markdown (default: ./assets).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate every generated SVG for XML well-formedness, GitHub safety, and layout bounds.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Check committed SVGs and --readme match the compiled source byte-for-byte without writing files.",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove stale markframe-managed SVGs in --out no longer referenced by the compiled output.",
    )
    parser.add_argument(
        "--check-links",
        action="store_true",
        help="Verify local relative URLs and #anchor links resolve in the compiled output.",
    )
    parser.add_argument(
        "--check-contrast",
        action="store_true",
        help="Enforce WCAG AA contrast ratios across dark and light surfaces and text/accent tokens.",
    )
    parser.add_argument(
        "--min-contrast",
        type=float,
        default=4.5,
        help="Minimum WCAG contrast ratio enforced by --check-contrast (default: 4.5).",
    )
    parser.add_argument(
        "--warn-mobile",
        action="store_true",
        help="Emit non-fatal readability warnings for compiled modules that scale tightly at 390px mobile width.",
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="Optional root directory for --check-links (defaults to --readme parent or source directory).",
    )
    args = parser.parse_args(argv)

    source_path = Path(args.source)
    if not source_path.is_file():
        print(f"error: source Markdown file not found: {source_path}", file=sys.stderr)
        return 2

    if args.min_contrast < 1.0 or args.min_contrast > 21.0:
        print("error: --min-contrast must be between 1.0 and 21.0", file=sys.stderr)
        return 2

    spec: dict[str, Any] | None = None
    base_dir = source_path.resolve().parent
    if args.spec:
        spec_path = Path(args.spec)
        if not spec_path.is_file():
            print(f"error: spec file not found: {spec_path}", file=sys.stderr)
            return 2
        try:
            spec = load_spec(spec_path, brand_path=_brand_flag_path(args.brand))
            base_dir = spec_path.resolve().parent
        except (ValueError, json.JSONDecodeError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    elif args.brand is not None:
        try:
            spec, _ = load_brand({}, _brand_flag_path(args.brand))
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    copy_fb: bool | None = True if args.copy_fallback else (False if args.no_copy_fallback else None)
    out_dir = Path(args.out)
    readme_path = Path(args.readme) if args.readme else None
    repo_root = Path(args.repo_root) if args.repo_root else None

    try:
        eff_mode = resolve_compile_mode(spec, args.mode)
        if args.verify:
            mobile_warnings: list[str] | None = [] if args.warn_mobile else None
            drifts = verify_from_markdown(
                source_path,
                out_dir,
                readme_path=readme_path,
                mode=eff_mode,
                spec=spec,
                palette_name=args.palette,
                light_palette_name=args.light_palette,
                surface=args.surface,
                heading_variant=args.heading_variant,
                copy_fallback=copy_fb,
                link_mode=args.link_mode,
                asset_prefix=args.asset_prefix,
                check=True,
                check_links=args.check_links,
                check_contrast=args.check_contrast,
                min_contrast=args.min_contrast,
                repo_root=repo_root,
                base_dir=base_dir,
                mobile_warnings_out=mobile_warnings,
            )
            if mobile_warnings:
                for msg in mobile_warnings:
                    print(f"warning: {msg}", file=sys.stderr)
            if drifts:
                for item in drifts:
                    print(f"drift: {item}", file=sys.stderr)
                return 1
            print(f"verified {out_dir} matches {source_path} ({eff_mode} mode)")
            return 0

        written, compiled_md, notes, eff_spec = build_from_markdown(
            source_path,
            out_dir,
            readme_path=readme_path,
            mode=eff_mode,
            spec=spec,
            palette_name=args.palette,
            light_palette_name=args.light_palette,
            surface=args.surface,
            heading_variant=args.heading_variant,
            copy_fallback=copy_fb,
            link_mode=args.link_mode,
            asset_prefix=args.asset_prefix,
            check=args.check,
            clean=args.clean,
            check_links=args.check_links,
            check_contrast=args.check_contrast,
            min_contrast=args.min_contrast,
            repo_root=repo_root,
            base_dir=base_dir,
        )
        if args.warn_mobile:
            svg_names = {p.name: "" for p in written}
            for msg in warn_compile_mobile(
                mode=eff_mode,
                copy_fallback=copy_fb,
                svgs=svg_names,
                spec=eff_spec if spec is not None else None,
            ):
                print(f"warning: {msg}", file=sys.stderr)
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    _JSON_OUTPUTS.extend(written)
    if readme_path is not None:
        _JSON_OUTPUTS.append(readme_path)
    for note in notes:
        print(f"note: {note}", file=sys.stderr)
    if readme_path is None:
        sys.stdout.write(compiled_md)
    else:
        print(f"compiled {source_path} ({eff_mode} mode): rendered {len(written)} SVG(s) into {args.out}")
        print(f"wrote {readme_path}")
    return 0


def _dispatch(args_list: list[str], json_mode: bool = False) -> int:
    if args_list and args_list[0] == "preview":
        return cmd_preview(args_list[1:], json_mode=json_mode)
    if args_list and args_list[0] == "compile":
        return cmd_compile(args_list[1:])
    if args_list and args_list[0] == "init":
        return cmd_init(args_list[1:])
    if args_list and args_list[0] == "theme":
        return cmd_theme(args_list[1:])
    if args_list and args_list[0] == "render":
        return cmd_render(args_list[1:], json_mode=json_mode)
    return cmd_render(args_list, json_mode=json_mode)


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    del _JSON_OUTPUTS[:]
    if "--json" not in args_list:
        try:
            return _dispatch(args_list)
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    # --json: run the command with its text output captured and print exactly one JSON object.
    args_list = [a for a in args_list if a != "--json"]
    command = args_list[0] if args_list and args_list[0] in ("preview", "compile", "init", "theme") else "render"
    err_buf = io.StringIO()
    usage_error = False
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err_buf):
        try:
            code = _dispatch(args_list, json_mode=True)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 2)
            usage_error = code != 0
            if code == 0:
                # argparse exits 0 only after printing help or the version, however the flag was spelled.
                print("error: --help and --version print text and take no --json", file=sys.stderr)
                code = 2
        except Exception as exc:  # --json always answers with one object, never a traceback.
            print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
            code = 1
    print(_json_report(command, code, err_buf.getvalue(), usage_error=usage_error))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
