"""Tests for dual-mode Markdown compiler (`markframe compile --mode hybrid|editorial`) and richtext SVGs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402


SAMPLE_SOURCE = """\
# Demo Engine

Fast zero-dependency tooling with inline `code_flag` chips, **bold `cmd` text**, *italics*, and a [local guide](./GUIDE.md).

## Features

| Module | Mode | Status |
| :--- | :--- | ---: |
| Compiler | Hybrid + Editorial | Ready |
| Validator | Fail-closed | Ready |

> [!TIP]
> **Pick the right mode** — Use `hybrid` for engineering repos and `editorial` for showcases.

> A quiet editorial blockquote with `inline_tokens` inside.

- **Zero servers** — commits dark and light SVGs under `assets/`
- **Deterministic CI** — enforces pixel bounds via `--verify` ([docs](./GUIDE.md))

1. Run `markframe compile README.src.md`
2. Inspect output in dark and light themes

```bash
$ python3 -m markframe compile README.src.md -o ./assets --readme README.md
```

```mermaid
flowchart LR
  A[Markdown] --> B[SVGs]
```

<!-- markframe:raw -->
Raw paragraph with **preserved** `syntax` and [anchor](#features).

<!-- markframe:raw:start -->
<details>
<summary>Raw HTML passthrough</summary>

Custom block untouched by the compiler.

</details>
<!-- markframe:raw:end -->
"""


class TestMarkdownCompiler(unittest.TestCase):
    def test_parse_inline_spans_code_bold_italic_links_and_safety(self) -> None:
        spans, links = render.parse_inline_spans(
            "Use ``a ` b`` with **bold `cmd`** and snake_case_name plus "
            "[C guide](https://en.wikipedia.org/wiki/C_(programming_language)) "
            "and [bad](javascript:alert(1))."
        )
        kinds = [(s["kind"], s["text"], s.get("bold", False), s.get("italic", False)) for s in spans]
        self.assertIn(("code", "a ` b", False, False), kinds)
        self.assertIn(("code", "cmd", True, False), kinds)
        self.assertTrue(any(s["kind"] == "text" and "snake_case_name" in s["text"] and not s["italic"] for s in spans))
        self.assertEqual(links, [("C guide", "https://en.wikipedia.org/wiki/C_(programming_language)")])
        self.assertFalse(any(s["kind"] == "link" and "javascript:" in s.get("url", "") for s in spans))

        with self.assertRaises(ValueError):
            render.parse_inline_spans("bad\x00control")

    def test_richtext_svg_pixel_bounds_dark_light_and_surfaces(self) -> None:
        dark = render.PALETTES["spectral-navy"]
        light = render.PALETTES["warm-paper"]
        long_tok = "x" * 120
        text = f"Lead with `inline_chip`, **strong**, *em*, ~~old~~, [link](./a.md), and {long_tok}."
        for palette, label in ((dark, "dark"), (light, "light")):
            for surf, expected_w in (("canvas", 'width="860"'), ("transparent", 'width="820"')):
                svg_p, links_p = render.render_richtext_paragraph_svg(
                    text,
                    palette,
                    sans=render.SANS,
                    mono=render.MONO,
                    measure_fn=render.measure_text_px,
                    color_fn=render.color_of,
                    esc_fn=render.esc,
                    surface=surf,
                )
                self.assertIn(expected_w, svg_p)
                self.assertEqual(links_p, [("link", "./a.md")])
                render.validate_svg(svg_p, f"para-{label}-{surf}.svg")
                # Verify real pixel bounds: long_tok wrapped across multiple lines and every element stays <= 820px.
                root_el = ET.fromstring(svg_p)
                ns = "{http://www.w3.org/2000/svg}"
                ys = sorted({float(el.attrib["y"]) for el in root_el.iter(f"{ns}text")})
                self.assertGreaterEqual(len(ys), 3, "long unbreakable token failed to wrap across multiple lines")
                for rect in root_el.iter(f"{ns}rect"):
                    if rect.attrib.get("rx") == "4.5":
                        right_edge = float(rect.attrib["x"]) + float(rect.attrib["width"])
                        self.assertLessEqual(right_edge, render.RICHTEXT_WIDTH + 0.5)
                for txt_el in root_el.iter(f"{ns}text"):
                    if txt_el.attrib.get("text-anchor") == "middle":
                        continue
                    x_pos = float(txt_el.attrib["x"])
                    fsize = float(txt_el.attrib.get("font-size", "13.8"))
                    is_bold = txt_el.attrib.get("font-weight") == "600"
                    txt_w = render.measure_text_px(txt_el.text or "", fsize, family="sans", bold=is_bold)
                    self.assertLessEqual(
                        x_pos + txt_w,
                        render.RICHTEXT_WIDTH + 1.0,
                        f"text overflowed 820px: {txt_el.text!r}",
                    )

                svg_q, _ = render.render_richtext_paragraph_svg(
                    "Quoted `flag` line.",
                    palette,
                    sans=render.SANS,
                    mono=render.MONO,
                    measure_fn=render.measure_text_px,
                    color_fn=render.color_of,
                    esc_fn=render.esc,
                    blockquote=True,
                    surface=surf,
                )
                render.validate_svg(svg_q, f"quote-{label}-{surf}.svg")

                for ordered in (False, True):
                    svg_l, links_l = render.render_richtext_list_svg(
                        ["**One** — uses `flag` ([doc](./a.md))", f"Two with {long_tok}"],
                        palette,
                        sans=render.SANS,
                        mono=render.MONO,
                        measure_fn=render.measure_text_px,
                        color_fn=render.color_of,
                        esc_fn=render.esc,
                        ordered=ordered,
                        surface=surf,
                    )
                    self.assertIn(expected_w, svg_l)
                    self.assertEqual(links_l, [("doc", "./a.md")])
                    render.validate_svg(svg_l, f"list-{ordered}-{label}-{surf}.svg")

    def test_compile_hybrid_mode_preserves_prose_and_promotes_headers_tables_alerts(self) -> None:
        svgs, compiled, notes, _ = render.compile_markdown(SAMPLE_SOURCE, mode="hybrid")
        self.assertEqual(notes, [])

        # Headings use `inline` tiny dark/light SVG badges inside real Markdown headings.
        self.assertIn("# <picture>", compiled)
        self.assertIn("Demo Engine", compiled)
        self.assertIn("## <picture>", compiled)
        self.assertIn("Features", compiled)

        # Table and GFM alert promoted to dark + light SVGs.
        self.assertTrue(any("-table.svg" in k for k in svgs))
        self.assertTrue(any("-table-light.svg" in k for k in svgs))
        self.assertTrue(any("-callout-tip.svg" in k for k in svgs))
        self.assertIn("<summary>Copy as Markdown</summary>", compiled)

        # Regular prose, blockquote, lists, bash fence, and Mermaid stay native Markdown!
        self.assertFalse(any("-prose.svg" in k for k in svgs))
        self.assertFalse(any("-list.svg" in k for k in svgs))
        self.assertFalse(any("-code-" in k for k in svgs))
        self.assertIn("Fast zero-dependency tooling with inline `code_flag` chips", compiled)
        self.assertIn("- **Zero servers**", compiled)
        self.assertIn("```bash", compiled)
        self.assertIn("```mermaid", compiled)
        self.assertIn("<summary>Raw HTML passthrough</summary>", compiled)

        # Opt-in pragmas promote ONLY the annotated blocks in hybrid mode.
        opt_in = (
            "Normal native paragraph.\n\n"
            "<!-- markframe:prose -->\n"
            "Promoted paragraph with `chip`.\n\n"
            "<!-- markframe:list:grid -->\n"
            "- **Fast** — zero deps\n"
            "- **Safe** — XML checked\n\n"
            "<!-- markframe:code -->\n"
            "```bash\n$ make check\n```\n"
        )
        opt_svgs, opt_md, _, _ = render.compile_markdown(opt_in, mode="hybrid")
        self.assertIn("Normal native paragraph.", opt_md)
        self.assertTrue(any("-prose.svg" in k for k in opt_svgs))
        self.assertTrue(any("-list.svg" in k for k in opt_svgs))
        self.assertTrue(any("-code-bash.svg" in k for k in opt_svgs))

    def test_compile_editorial_mode_compiles_full_document_with_links_and_raw_escape(self) -> None:
        svgs, compiled, notes, _ = render.compile_markdown(
            SAMPLE_SOURCE, mode="editorial", copy_fallback=True
        )
        self.assertEqual(notes, [])

        # Headings default to monograph SVG with HTML jump anchors.
        self.assertIn('<a id="features"></a>', compiled)
        self.assertTrue(any("-sec-features.svg" in k for k in svgs))
        # Prose, quote, list, table, callout, and bash fence all compile to dark + light SVGs.
        self.assertTrue(any("-prose.svg" in k for k in svgs))
        self.assertTrue(any("-quote.svg" in k for k in svgs))
        self.assertTrue(any("-list.svg" in k for k in svgs))
        self.assertTrue(any("-table.svg" in k for k in svgs))
        self.assertTrue(any("-callout-tip.svg" in k for k in svgs))
        self.assertTrue(any("-code-bash.svg" in k for k in svgs))

        # Default --link-mode extract emits clickable links bar below SVG bands.
        self.assertIn("<sub>Links: [local guide](./GUIDE.md)</sub>", compiled)
        self.assertIn("<sub>Links: [docs](./GUIDE.md)</sub>", compiled)
        # Copy fallback drawers enabled on prose + list + table + code.
        self.assertIn("<summary>Copy text</summary>", compiled)
        self.assertIn("<summary>Copy list</summary>", compiled)
        self.assertIn("<summary>Copy runnable commands</summary>", compiled)
        # Raw blocks and Mermaid pass through verbatim.
        self.assertIn("Raw paragraph with **preserved** `syntax` and [anchor](#features).", compiled)
        self.assertIn("```mermaid", compiled)
        self.assertIn("<summary>Raw HTML passthrough</summary>", compiled)

        # --link-mode native keeps linked paragraphs/lists as native Markdown.
        svgs_nat, md_nat, _, _ = render.compile_markdown(
            "Plain prose without links.\n\nProse with [a link](./GUIDE.md).\n",
            mode="editorial",
            link_mode="native",
        )
        self.assertEqual(len([k for k in svgs_nat if not k.endswith("-light.svg")]), 1)
        self.assertIn("Prose with [a link](./GUIDE.md).", md_nat)
        self.assertNotIn("<sub>Links:", md_nat)

        # Forbidden SVG text pattern (`@import`) falls back gracefully to native Markdown with note.
        _, fb_md, fb_notes, _ = render.compile_markdown(
            "Do not use @import inside GitHub SVGs.\n", mode="editorial"
        )
        self.assertIn("Do not use @import inside GitHub SVGs.", fb_md)
        self.assertTrue(any("fell back to native Markdown" in n for n in fb_notes))

        # Unclosed raw:start fails closed.
        with self.assertRaises(ValueError):
            render.compile_markdown("<!-- markframe:raw:start -->\nunclosed\n", mode="editorial")

    def test_compile_with_spec_top_block_named_blocks_footer_and_pure_theme(self) -> None:
        # Pure theme spec must NOT inject a stray top attribution block.
        theme_only = {"palette": "obsidian-emerald", "light_palette": "warm-paper"}
        svgs_t, md_t, _, _ = render.compile_markdown("## Intro\n\nHello.\n", mode="hybrid", spec=theme_only)
        self.assertNotIn("Built with [markframe]", md_t)
        self.assertNotIn("<!-- markframe:start -->", md_t)
        self.assertTrue(any("-sec-intro.svg" in k for k in svgs_t))

        # Full spec with hero, referenced + unreferenced blocks, footer, and compile_mode.
        full_spec = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "compile_mode": "editorial",
            "attribution": "footer",
            "hero": {
                "wordmark": "Demo",
                "headline": ["Demo headline"],
                "subtitle": ["Short subtitle"],
            },
            "blocks": {
                "used-stats": {
                    "type": "stats",
                    "variant": "monograph",
                    "items": [
                        {"label": "Tests", "value": "77"},
                        {"label": "Deps", "value": "0"},
                    ],
                },
                "unused-callout": {
                    "type": "callout",
                    "variant": "rule",
                    "kind": "note",
                    "title": "Never referenced",
                },
            },
        }
        src = "## Overview\n\nCompiled paragraph.\n\n<!-- markframe:block:used-stats -->\n"
        # Default mode resolved from spec.compile_mode == "editorial".
        svgs_f, md_f, _, _ = render.compile_markdown(src, spec=full_spec)
        self.assertIn("<!-- markframe:start -->", md_f)
        self.assertIn("<!-- markframe:block:used-stats:start -->", md_f)
        self.assertIn("<!-- markframe:footer:start -->", md_f)
        self.assertIn("hero.svg", svgs_f)
        self.assertIn("stats-used-stats.svg", svgs_f)
        self.assertNotIn("callout-unused-callout.svg", svgs_f)
        self.assertTrue(any("-prose.svg" in k for k in svgs_f))

        # Explicit mode="hybrid" overrides spec.compile_mode.
        svgs_ovr, md_ovr, _, _ = render.compile_markdown(src, mode="hybrid", spec=full_spec)
        self.assertFalse(any("-prose.svg" in k for k in svgs_ovr))
        self.assertIn("Compiled paragraph.", md_ovr)

        # Unknown block ID fails closed.
        with self.assertRaises(ValueError):
            render.compile_markdown("<!-- markframe:block:missing -->\n", spec=full_spec)

    def test_compile_cli_build_verify_clean_links_contrast_mobile_and_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "GUIDE.md").write_text("# Guide\n", encoding="utf-8")
            src = root / "README.src.md"
            src.write_text(SAMPLE_SOURCE, encoding="utf-8")
            out_dir = root / "assets"
            readme = root / "README.md"

            # Guard: refusing source == --readme.
            bad_same = subprocess.run(
                [sys.executable, "-m", "markframe", "compile", str(src), "-o", str(out_dir), "--readme", str(src)],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
            )
            self.assertEqual(bad_same.returncode, 1)
            self.assertIn("must differ", bad_same.stderr)

            # --check-contrast fails closed on default un-fixed accents at 4.5:1, and passes on contrast-fixed theme.
            bad_contrast = subprocess.run(
                [
                    sys.executable, "-m", "markframe", "compile", str(src),
                    "--mode", "editorial",
                    "-o", str(out_dir),
                    "--readme", str(readme),
                    "--check-contrast",
                ],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
            )
            self.assertEqual(bad_contrast.returncode, 1)
            self.assertIn("contrast check failed", bad_contrast.stderr)

            aa_theme_path = root / "theme.json"
            aa_theme = render.fix_theme_contrast({"palette": "spectral-navy", "light_palette": "warm-paper"}, min_ratio=4.5)
            aa_theme_path.write_text(json.dumps(aa_theme), encoding="utf-8")

            # Build editorial mode with AA-fixed theme + check + links + contrast + warn-mobile.
            res = subprocess.run(
                [
                    sys.executable, "-m", "markframe", "compile", str(src),
                    "--mode", "editorial",
                    "--spec", str(aa_theme_path),
                    "-o", str(out_dir),
                    "--asset-prefix", "./assets",
                    "--readme", str(readme),
                    "--check", "--check-links", "--check-contrast", "--warn-mobile",
                ],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("editorial mode emitted", res.stderr)
            self.assertTrue(readme.is_file())

            # --verify passes cleanly right after build.
            ver_ok = subprocess.run(
                [
                    sys.executable, "-m", "markframe", "compile", str(src),
                    "--mode", "editorial",
                    "--spec", str(aa_theme_path),
                    "-o", str(out_dir),
                    "--asset-prefix", "./assets",
                    "--readme", str(readme),
                    "--verify", "--check-links", "--check-contrast",
                ],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
            )
            self.assertEqual(ver_ok.returncode, 0, ver_ok.stderr)

            # Orphaned compile-*.svg triggers drift under --verify and is pruned under --clean,
            # while user-owned mark.svg is preserved.
            orphan = out_dir / "compile-999-stale.svg"
            orphan.write_text("<svg/>", encoding="utf-8")
            user_mark = out_dir / "mark.svg"
            user_mark.write_text("<svg/>", encoding="utf-8")

            ver_drift = subprocess.run(
                [
                    sys.executable, "-m", "markframe", "compile", str(src),
                    "--mode", "editorial",
                    "--spec", str(aa_theme_path),
                    "-o", str(out_dir),
                    "--asset-prefix", "./assets",
                    "--readme", str(readme),
                    "--verify",
                ],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
            )
            self.assertEqual(ver_drift.returncode, 1)
            self.assertIn("orphaned SVG", ver_drift.stderr)

            clean_run = subprocess.run(
                [
                    sys.executable, "-m", "markframe", "compile", str(src),
                    "--mode", "editorial",
                    "--spec", str(aa_theme_path),
                    "-o", str(out_dir),
                    "--asset-prefix", "./assets",
                    "--readme", str(readme),
                    "--clean", "--copy-fallback", "--warn-mobile",
                ],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
            )
            self.assertEqual(clean_run.returncode, 0, clean_run.stderr)
            self.assertFalse(orphan.exists())
            self.assertTrue(user_mark.exists())
            # --copy-fallback silences the editorial mobile warning.
            self.assertNotIn("warning:", clean_run.stderr)

            # Broken relative link fails --check-links.
            broken_src = root / "BROKEN.src.md"
            broken_src.write_text("See [missing](./DOES-NOT-EXIST.md) or [bad](#no-such-anchor).\n", encoding="utf-8")
            bad_links = subprocess.run(
                [
                    sys.executable, "-m", "markframe", "compile", str(broken_src),
                    "--mode", "editorial",
                    "-o", str(root / "bad_assets"),
                    "--readme", str(root / "BROKEN.md"),
                    "--check-links",
                ],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
            )
            self.assertEqual(bad_links.returncode, 1)
            self.assertIn("local target not found", bad_links.stderr)
            self.assertIn("anchor #no-such-anchor not found", bad_links.stderr)

        # Schema parity for compileMode + validate_layout check.
        schema = json.loads((ROOT / "spec.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(set(schema["$defs"]["compileMode"]["enum"]), set(render.COMPILE_MODES))
        errs_bad_mode = render.validate_layout({"compile_mode": "unknown"})
        self.assertTrue(any("compile_mode" in e for e in errs_bad_mode))

    def test_example_markdown_compile_both_modes_and_verify(self) -> None:
        src = ROOT / "examples" / "markdown-compile" / "README.src.md"
        self.assertTrue(src.is_file())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Symlink SKILL.md so ../../SKILL.md resolves relative to a nested dir matching examples/markdown-compile/.
            sub = root / "examples" / "markdown-compile"
            sub.mkdir(parents=True)
            (root / "SKILL.md").write_text("# Skill\n", encoding="utf-8")
            src_copy = sub / "README.src.md"
            src_copy.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            for mode in ("hybrid", "editorial"):
                out_dir = sub / f"assets-{mode}"
                out_md = sub / f"README-{mode}.md"
                written, compiled_md, notes, _ = render.build_from_markdown(
                    src_copy,
                    out_dir,
                    readme_path=out_md,
                    mode=mode,
                    asset_prefix=f"./assets-{mode}",
                    check=True,
                    clean=True,
                    check_links=True,
                    repo_root=root,
                )
                self.assertGreater(len(written), 0)
                self.assertEqual(notes, [])
                drifts = render.verify_from_markdown(
                    src_copy,
                    out_dir,
                    readme_path=out_md,
                    mode=mode,
                    asset_prefix=f"./assets-{mode}",
                    check=True,
                    check_links=True,
                    repo_root=root,
                )
                self.assertEqual(drifts, [], f"drifts in {mode}: {drifts}")
                names = {p.name for p in written}
                # Shipped example's table (with `<a id>` code span) and [!TIP] alert must compile in BOTH modes!
                self.assertTrue(any("-table.svg" in n for n in names), f"missing table.svg in {mode}: {names}")
                self.assertTrue(any("-callout-tip.svg" in n for n in names), f"missing callout-tip.svg in {mode}: {names}")
                if mode == "hybrid":
                    self.assertIn("## <picture>", compiled_md)
                    self.assertIn("```bash", compiled_md)
                else:
                    self.assertIn('<a id="quickstart"></a>', compiled_md)
                    self.assertIn("<sub>Links: [SKILL.md](../../SKILL.md)</sub>", compiled_md)
                    self.assertTrue(any("-code-bash.svg" in n for n in names), f"missing code-bash.svg in editorial: {names}")

    def test_compile_long_heading_degrades_to_inline(self) -> None:
        # Blocker 1: validate_layout({"sections": [sec_spec]}) catches overflow and degrades to inline.
        long_h2 = "## " + ("Very Long Chapter Title " * 8).strip() + "\n"
        svgs_e, md_e, _, _ = render.compile_markdown(long_h2, mode="editorial")
        self.assertIn("## <picture>", md_e)
        self.assertTrue(any("-sec-" in k for k in svgs_e))

        split_h2 = "## Architecture and Deterministic Layout Engine Overview\n"
        _, md_split, _, _ = render.compile_markdown(split_h2, mode="editorial", heading_variant="split")
        self.assertIn("## <picture>", md_split)

        # Single heading link is preserved on section url; multi-link heading falls back natively so links aren't dropped.
        _, md_linked, _, _ = render.compile_markdown("## [Guide](./GUIDE.md)\n", mode="hybrid")
        self.assertIn("[Guide](./GUIDE.md)", md_linked)
        svgs_multi, md_multi, _, _ = render.compile_markdown("## [One](./A.md) and [Two](./B.md)\n", mode="editorial")
        self.assertEqual(svgs_multi, {})
        self.assertIn("[One](./A.md)", md_multi)
        self.assertIn("[Two](./B.md)", md_multi)

    def test_compile_alert_wraps_long_line_no_truncation_and_preserves_links(self) -> None:
        # Blocker 2: long single-paragraph alert wraps cleanly; >3-line alert falls back natively without truncation;
        # links inside alerts are never erased.
        long_single = (
            "> [!TIP]\n"
            "> **Escape hatch anywhere** — Prefix any single block with `<!-- markframe:raw -->` "
            "or wrap a multi-block region in raw start and end markers to pass raw Markdown through untouched.\n"
        )
        svgs_w, md_w, _, _ = render.compile_markdown(long_single, mode="hybrid")
        self.assertTrue(any("-callout-tip.svg" in k for k in svgs_w), md_w)

        five_line = (
            "> [!NOTE]\n"
            "> Title line\n"
            "> Body 1\n"
            "> Body 2\n"
            "> Body 3\n"
            "> Body 4 CRITICAL WARNING\n"
        )
        svgs_5, md_5, _, _ = render.compile_markdown(five_line, mode="editorial")
        self.assertFalse(any("callout" in k for k in svgs_5))
        self.assertIn("Body 4 CRITICAL WARNING", md_5)

        linked_alert = "> [!TIP]\n> Read the [Guide](./GUIDE.md) before pushing.\n"
        svgs_lh, md_lh, _, _ = render.compile_markdown(linked_alert, mode="hybrid")
        self.assertFalse(any("callout" in k for k in svgs_lh))
        self.assertIn("[Guide](./GUIDE.md)", md_lh)

        svgs_le, md_le, _, _ = render.compile_markdown(linked_alert, mode="editorial", link_mode="extract")
        self.assertTrue(any("-callout-tip.svg" in k for k in svgs_le))
        self.assertIn("<sub>Links: [Guide](./GUIDE.md)</sub>", md_le)

    def test_compile_table_preserves_inline_links_and_gfm_edge_cases(self) -> None:
        # Blocker 3: tables with inline links stay native in hybrid / --link-mode native, and extract links in editorial.
        linked_tbl = "| Item | Doc |\n| - | - |\n| Core | [API Guide](./GUIDE.md) |\n"
        svgs_h, md_h, _, _ = render.compile_markdown(linked_tbl, mode="hybrid")
        self.assertFalse(any("-table.svg" in k for k in svgs_h))
        self.assertIn("[API Guide](./GUIDE.md)", md_h)

        svgs_en, md_en, _, _ = render.compile_markdown(linked_tbl, mode="editorial", link_mode="native")
        self.assertFalse(any("-table.svg" in k for k in svgs_en))
        self.assertIn("[API Guide](./GUIDE.md)", md_en)

        svgs_ee, md_ee, _, _ = render.compile_markdown(linked_tbl, mode="editorial", link_mode="extract")
        self.assertTrue(any("-table.svg" in k for k in svgs_ee))
        self.assertIn("<sub>Links: [API Guide](./GUIDE.md)</sub>", md_ee)
        self.assertIn("| Core | [API Guide](./GUIDE.md) |", md_ee)

        # Code spans containing `<...>` (e.g. generics or `<a id>`) MUST compile to SVG table,
        # while raw HTML tags outside backticks stay native Markdown.
        code_angle_tbl = "| Type | Range |\n|---|---|\n| `Vec<u8>` | `0 < x < 10` |\n"
        svgs_ang, _, _, _ = render.compile_markdown(code_angle_tbl, mode="hybrid")
        self.assertTrue(any("-table.svg" in k for k in svgs_ang), svgs_ang.keys())

        raw_html_tbl = "| Item | Style |\n|---|---|\n| Core | <b>Bold</b> |\n"
        svgs_raw_h, md_raw_h, _, _ = render.compile_markdown(raw_html_tbl, mode="hybrid")
        self.assertFalse(any("-table.svg" in k for k in svgs_raw_h))
        self.assertIn("<b>Bold</b>", md_raw_h)

        # Escaped pipe inside code span & heading directly after table (no blank line) must not corrupt rows.
        edge_tbl = "| Expr | Meaning |\n| - | - |\n| `a \\| b` | Bitwise OR |\n## Next | Heading\n"
        parsed = render.parse_markdown_blocks(edge_tbl)
        self.assertEqual([b["kind"] for b in parsed], ["table", "heading"])
        self.assertEqual(parsed[0]["rows"], [["`a | b`", "Bitwise OR"]])
        self.assertEqual(parsed[1]["text"], "Next | Heading")

    def test_compile_shell_fence_with_comments_renders_svg(self) -> None:
        # Blocker 4: `#` comment lines in shell fences map to valid `out` entries and render SVGs.
        shell_md = "<!-- markframe:code -->\n```bash\n# Install & check\n$ make check\n```\n"
        for mode in ("hybrid", "editorial"):
            svgs, md, _, _ = render.compile_markdown(shell_md, mode=mode)
            self.assertTrue(any("-code-bash.svg" in k for k in svgs), f"mode={mode}: {svgs.keys()}")
            self.assertIn("<summary>Copy runnable commands</summary>", md)
            self.assertIn("make check", md)
            # Comment line is shown in SVG output (with &#160; spaces) but omitted from runnable commands drawer.
            svg_body = next(v for k, v in svgs.items() if k.endswith("-code-bash.svg"))
            self.assertIn("#&#160;Install", svg_body)

    def test_compile_extracted_links_escape_html(self) -> None:
        # Blocker 5: link labels inside <sub>Links: ...</sub> must escape `<` and `>`.
        payload = "Click [a </sub><img src=x onerror=alert(1)>](https://example.com) now.\n"
        _, md, _, _ = render.compile_markdown(payload, mode="editorial", link_mode="extract")
        self.assertNotIn("<img src=x", md)
        self.assertNotIn("a </sub>", md)
        self.assertIn("&lt;/sub&gt;&lt;img src=x onerror=alert(1)&gt;", md)

    def test_compile_check_links_unquote_abs_crossfile_and_code_spans(self) -> None:
        # Blocker 6: percent-encoded paths unquote cleanly; leading `/` rejected; cross-file anchors validated;
        # CommonMark multi-backtick code spans & indented code blocks handled accurately.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "C_(guide).md").write_text("# C Guide\n\n## Usage\n", encoding="utf-8")
            (root / "my doc.md").write_text("# My Doc\n", encoding="utf-8")
            src = root / "README.src.md"
            src.write_text(
                "Read [C guide](./C_(guide).md#usage) and [my doc](./my%20doc.md).\n\n"
                "    [indented code](./NOT-A-FILE.md)\n",
                encoding="utf-8",
            )
            out_md = root / "README.md"
            written, _, _, _ = render.build_from_markdown(
                src, root / "assets", readme_path=out_md, mode="editorial", check_links=True, repo_root=root
            )
            self.assertGreater(len(written), 0)

            # Leading `/` path rejected.
            abs_src = root / "ABS.src.md"
            abs_src.write_text("See [root](/C_(guide).md).\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_abs:
                render.build_from_markdown(abs_src, root / "a1", readme_path=root / "ABS.md", mode="hybrid", check_links=True, repo_root=root)
            self.assertIn("absolute local path", str(ctx_abs.exception))

            # Cross-file missing `#anchor` rejected.
            cf_src = root / "CF.src.md"
            cf_src.write_text("See [bad](./C_(guide).md#nonexistent).\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_cf:
                render.build_from_markdown(cf_src, root / "a2", readme_path=root / "CF.md", mode="hybrid", check_links=True, repo_root=root)
            self.assertIn("anchor #nonexistent not found", str(ctx_cf.exception))

            # Multi-backtick code-span bypass caught: link outside code spans must still be checked!
            mb_src = root / "MB.src.md"
            mb_src.write_text("`a` `` [broken](./MISSING.md) `` `b` and [real-broken](./MISSING2.md)\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_mb:
                render.build_from_markdown(mb_src, root / "a3", readme_path=root / "MB.md", mode="hybrid", check_links=True, repo_root=root)
            self.assertIn("MISSING2.md", str(ctx_mb.exception))
            self.assertNotIn("MISSING.md'", str(ctx_mb.exception))

            # CommonMark §6.1 code-span parity:
            # 1) Link inside single-backtick span wrapping `` is ignored;
            # 2) Link after an unclosed backtick + paired ``code`` span is NOT hidden!
            cm_ok_src = root / "CM_OK.src.md"
            cm_ok_src.write_text("`a `` [ignored](./MISSING.md) `` b`\n", encoding="utf-8")
            render.build_from_markdown(cm_ok_src, root / "a4", readme_path=root / "CM_OK.md", mode="hybrid", check_links=True, repo_root=root)

            unclosed_src = root / "UC.src.md"
            unclosed_src.write_text("``a ` b`` `unclosed [broken](./MISSING.md)\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_uc:
                render.build_from_markdown(unclosed_src, root / "a5", readme_path=root / "UC.md", mode="hybrid", check_links=True, repo_root=root)
            self.assertIn("MISSING.md", str(ctx_uc.exception))

    def test_compile_check_links_catches_editorial_linked_heading_and_raw_html_anchor(self) -> None:
        # New Blocker B: `--check-links` must check `<a href="...">` emitted by editorial linked headings and raw HTML.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_h = root / "HEADING.src.md"
            bad_h.write_text("## [Broken Guide](./DOES-NOT-EXIST.md)\n\nHello.\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_h:
                render.build_from_markdown(
                    bad_h, root / "a1", readme_path=root / "HEADING.md", mode="editorial", check_links=True, repo_root=root
                )
            self.assertIn("DOES-NOT-EXIST.md", str(ctx_h.exception))

            bad_raw = root / "RAW.src.md"
            bad_raw.write_text('<p><a href="./MISSING-RAW.md">broken</a> and <a href="javascript:alert(1)">xss</a></p>\n', encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_r:
                render.build_from_markdown(
                    bad_raw, root / "a2", readme_path=root / "RAW.md", mode="editorial", check_links=True, repo_root=root
                )
            err_text = str(ctx_r.exception)
            self.assertIn("MISSING-RAW.md", err_text)
            self.assertIn("disallowed URL scheme", err_text)

    def test_compile_rejects_samefile_hardlink_and_case_alias(self) -> None:
        # Blocker 7: hardlinks and case-insensitive FS aliases must never overwrite source Markdown.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "README.src.md"
            original = "# Keep Me\n\nOriginal content.\n"
            src.write_text(original, encoding="utf-8")
            hardlink = root / "hardlink.md"
            os.link(src, hardlink)

            with self.assertRaises(ValueError):
                render.build_from_markdown(src, root / "assets", readme_path=hardlink, mode="hybrid")
            with self.assertRaises(ValueError):
                render.verify_from_markdown(src, root / "assets", readme_path=hardlink, mode="hybrid")
            self.assertEqual(src.read_text(encoding="utf-8"), original)

            # On case-insensitive filesystems (e.g. macOS APFS), case-alias path must also be rejected.
            case_alias = root / "readme.src.md"
            if case_alias.exists() and src.samefile(case_alias):
                with self.assertRaises(ValueError):
                    render.build_from_markdown(src, root / "assets", readme_path=case_alias, mode="hybrid")
                self.assertEqual(src.read_text(encoding="utf-8"), original)

    def test_parse_rejects_orphan_end_markers_and_self_closing_html(self) -> None:
        # Blocker 8: orphan closing markers and invalid pragma variants fail closed; self-closing HTML doesn't swallow doc.
        for bad_md in (
            "<!-- markframe:raw:end -->\n\nNormal.\n",
            "<!-- markframe:end -->\n",
            "<!-- markframe:footer:end -->\n",
            "<!-- markframe:block:foo:end -->\n",
            "<!-- markframe:code:diff -->\n```bash\necho hi\n```\n",
        ):
            with self.assertRaises(ValueError, msg=f"should reject: {bad_md!r}"):
                render.parse_markdown_blocks(bad_md)

        doc = '<a id="top"/>\n\n## Section\n\nBody paragraph.\n\n<div><div>\nhi\n</div>\n</div>\n\nAfter div.\n'
        parsed = render.parse_markdown_blocks(doc)
        self.assertEqual([b["kind"] for b in parsed], ["raw", "heading", "paragraph", "raw", "paragraph"])
        self.assertEqual(parsed[1]["text"], "Section")
        self.assertEqual(parsed[4]["text"], "After div.")

    def test_richtext_no_eol_word_fusion_distinct_links_and_nested_emphasis(self) -> None:
        # Blocker 9a: word after an overflowing trailing space wraps cleanly instead of fusing onto previous word.
        palette = render.PALETTES["spectral-navy"]
        # prefix_word measures ~816.26px so space (3.99px) overflows 820px while "i" (3.19px) alone fits.
        prefix_word = ("a" * 95) + ("c" * 5) + ("i" * 7)
        sw = render.measure_text_px(" ", 13.8, family="sans")
        iw = render.measure_text_px("i", 13.8, family="sans")
        pw = render.measure_text_px(prefix_word, 13.8, family="sans")
        self.assertLessEqual(pw, 820.0)
        self.assertGreater(pw + sw, 820.0)
        self.assertLessEqual(pw + iw, 820.0)
        svg, _ = render.render_richtext_paragraph_svg(
            f"{prefix_word} i next",
            palette,
            sans=render.SANS,
            mono=render.MONO,
            measure_fn=render.measure_text_px,
            color_fn=render.color_of,
            esc_fn=render.esc,
        )
        root_el = ET.fromstring(svg)
        ns = "{http://www.w3.org/2000/svg}"
        texts = [el.text or "" for el in root_el.iter(f"{ns}text")]
        self.assertFalse(any(f"{prefix_word}i" in t for t in texts), f"word fused: {texts}")
        self.assertEqual(texts, [prefix_word, "i next"])

        # Blocker 9b: distinct links and distinct strikethrough spans must not merge across unstyled spaces.
        svg_links, _ = render.render_richtext_paragraph_svg(
            "[one](./a.md) [two](./b.md) and ~~old1~~ ~~old2~~",
            palette,
            sans=render.SANS,
            mono=render.MONO,
            measure_fn=render.measure_text_px,
            color_fn=render.color_of,
            esc_fn=render.esc,
        )
        root_l = ET.fromstring(svg_links)
        t_els = [(el.text or "", el.attrib.get("text-decoration", "")) for el in root_l.iter(f"{ns}text")]
        self.assertIn(("one", "underline"), t_els)
        self.assertIn(("two", "underline"), t_els)
        self.assertIn(("old1", "line-through"), t_els)
        self.assertIn(("old2", "line-through"), t_els)
        self.assertNotIn(("one two", "underline"), t_els)
        self.assertNotIn(("old1 old2", "line-through"), t_els)

        # Blocker 9c: nested emphasis, code spans containing `**`, triple `***`, and escaped `\*`.
        s1, _ = render.parse_inline_spans("**bold `a**b` end**")
        self.assertEqual([(s["kind"], s["text"], s.get("bold")) for s in s1], [("text", "bold ", True), ("code", "a**b", True), ("text", " end", True)])

        s2, _ = render.parse_inline_spans("*italic with **bold** inside*")
        self.assertEqual(
            [(s["text"], s.get("bold"), s.get("italic")) for s in s2],
            [("italic with ", False, True), ("bold", True, True), (" inside", False, True)],
        )

        s3, _ = render.parse_inline_spans("***bold and italic***")
        self.assertEqual([(s["text"], s.get("bold"), s.get("italic")) for s in s3], [("bold and italic", True, True)])

        s4, _ = render.parse_inline_spans(r"*italic \* still italic*")
        self.assertEqual([(s["text"], s.get("italic")) for s in s4], [("italic * still italic", True)])

    def test_compile_nits_mobile_heading_slug_light_none_and_unreferenced_spec_blocks(self) -> None:
        # Heading named `## Prose Style` must NOT trigger mobile prose/list warning.
        svgs, _, _, _ = render.compile_markdown("## Prose Style\n", mode="editorial")
        self.assertEqual(render.warn_compile_mobile(mode="editorial", copy_fallback=None, svgs=svgs), [])

        # `--light-palette none` disables light SVGs; `--surface transparent` uses 820px width.
        svgs_nl, md_nl, _, _ = render.compile_markdown(
            "## Solo Dark\n\nParagraph.\n", mode="editorial", light_palette_name="none", surface="transparent"
        )
        self.assertFalse(any(k.endswith("-light.svg") for k in svgs_nl))
        self.assertNotIn("<picture>", md_nl)
        self.assertTrue(all('width="820"' in v for v in svgs_nl.values()))

        # Unreferenced spec block with broken anchor must not fail compile --check-links.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = {
                "palette": "spectral-navy",
                "blocks": {
                    "unused": {"type": "callout", "variant": "rule", "kind": "note", "title": "Unused", "url": "#nowhere"}
                },
            }
            src = root / "README.src.md"
            src.write_text("## Clean\n\nBody.\n", encoding="utf-8")
            written, _, _, _ = render.build_from_markdown(
                src, root / "assets", readme_path=root / "README.md", mode="hybrid", spec=spec, check_links=True, repo_root=root
            )
            self.assertGreater(len(written), 0)


if __name__ == "__main__":
    unittest.main()
