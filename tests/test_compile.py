"""Tests for dual-mode Markdown compiler (`markframe compile --mode hybrid|editorial`) and richtext SVGs."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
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
                if mode == "hybrid":
                    self.assertIn("## <picture>", compiled_md)
                    self.assertIn("```bash", compiled_md)
                else:
                    self.assertIn('<a id="quickstart"></a>', compiled_md)
                    self.assertIn("<sub>Links: [SKILL.md](../../SKILL.md)</sub>", compiled_md)


if __name__ == "__main__":
    unittest.main()
