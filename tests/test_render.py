"""Unit tests for markframe SVG rendering, escaping, and GitHub safety validation."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402


class TestMarkframe(unittest.TestCase):
    def setUp(self) -> None:
        self.example_spec = json.loads(
            (ROOT / "examples" / "security-architect" / "spec.json").read_text(encoding="utf-8")
        )

    def test_all_builtin_palettes_render_valid_svgs(self) -> None:
        for palette_name in render.PALETTES:
            spec = dict(self.example_spec, palette=palette_name)
            with tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp) / "assets"
                readme = Path(tmp) / "README.md"
                written = render.build_from_spec(spec, out_dir, readme_path=readme, check=True)
                self.assertGreaterEqual(len(written), 7)
                readme_text = readme.read_text(encoding="utf-8")
                self.assertIn("./assets/hero.svg", readme_text)
                self.assertIn('width="48.8%"', readme_text)
                self.assertIn("Built with [markframe]", readme_text)

    def test_palette_override_validation(self) -> None:
        spec = dict(self.example_spec, palette_overrides={"cyan": "#00ffcc"})
        resolved = render.resolve_palette(spec)
        self.assertEqual(resolved["cyan"], "#00ffcc")

        bad = dict(self.example_spec, palette_overrides={"cyan": "not-a-hex"})
        with self.assertRaises(ValueError):
            render.resolve_palette(bad)

    def test_xml_escaping_special_characters(self) -> None:
        spec = {
            "palette": "github-slate",
            "hero": {
                "eyebrow": "R&D <TEST> \"QUOTED\"",
                "headline": ["A & B", "C < D > E"],
                "subtitle": ["Escapes & < > cleanly."],
                "chips": [{"label": "Go & Rust", "accent": "cyan"}],
            },
            "cards": [
                {
                    "eyebrow": "A & B",
                    "title": "X < Y",
                    "url": "https://example.com/?a=1&b=2",
                    "lines": ["Line 1 & 2", "Line 3 > 4"],
                    "footer": "TAG -> OK",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "assets"
            readme = Path(tmp) / "README.md"
            written = render.build_from_spec(spec, out_dir, readme_path=readme, check=True)
            self.assertEqual(len(written), 2)
            self.assertIn("&amp;", (out_dir / "hero.svg").read_text(encoding="utf-8"))

    def test_validate_svg_rejects_unsafe_constructs(self) -> None:
        unsafe_samples = [
            '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            '<svg xmlns="http://www.w3.org/2000/svg"><foreignObject/></svg>',
            '<svg xmlns="http://www.w3.org/2000/svg"><a href="javascript:alert(1)"/></svg>',
            '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>',
            '<svg xmlns="http://www.w3.org/2000/svg"><style>@import url(x);</style></svg>',
            "<not-closed",
        ]
        for sample in unsafe_samples:
            with self.assertRaises(ValueError):
                render.validate_svg(sample, "unsafe.svg")

    def test_cli_list_palettes_and_render_check(self) -> None:
        res = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "render.py"), "--list-palettes"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("spectral-navy", res.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "assets"
            readme = Path(tmp) / "README.md"
            run = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "render.py"),
                    str(ROOT / "spec.json"),
                    "-o",
                    str(out_dir),
                    "--readme",
                    str(readme),
                    "--check",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("rendered", run.stdout)
            self.assertTrue((out_dir / "hero.svg").is_file())
            self.assertTrue(readme.is_file())

    def test_hero_mark_inline_and_svg_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            logo_svg = tmp_path / "logo.svg"
            logo_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                '<path fill="#000000" fill-rule="evenodd" d="M 10 10 L 90 10 L 50 90 Z"/>'
                "</svg>",
                encoding="utf-8",
            )
            spec = {
                "palette": "spectral-navy",
                "hero": {
                    "wordmark": "ACME",
                    "eyebrow": "LOCAL ENGINE  ·  OPEN CORE",
                    "mark": {
                        "svg_file": "logo.svg",
                        "fill": "#ffffff",
                        "tile_from": "#2a3a5c",
                        "tile_to": "#141e33",
                    },
                    "headline": ["Fast builds.", "Zero drift."],
                    "subtitle": ["Self-hosted vector branding with a real logo tile."],
                    "chips": [{"label": "Static Binary", "accent": "cyan"}],
                },
                "attribution": False,
                "divider": True,
            }
            out_dir = tmp_path / "assets"
            written = render.build_from_spec(
                spec, out_dir, check=True, base_dir=tmp_path
            )
            self.assertEqual(len(written), 1)
            hero_svg = (out_dir / "hero.svg").read_text(encoding="utf-8")
            self.assertIn('height="238"', hero_svg)
            self.assertIn('id="markTile"', hero_svg)
            self.assertIn('viewBox="0 0 100 100"', hero_svg)
            self.assertIn("ACME", hero_svg)
            self.assertIn('fill-rule="evenodd"', hero_svg)

    def test_hero_mark_rejects_unsafe_svg_file_and_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bad_svg = tmp_path / "bad.svg"
            bad_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                "<script>alert(1)</script><path d=\"M 0 0 L 10 10\"/></svg>",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                render.load_mark_geometry({"svg_file": "bad.svg"}, base_dir=tmp_path)

            with self.assertRaises(ValueError):
                render.load_mark_geometry({"view_box": "0 0 10 10", "path": "M 0 0 <script>"})

    def test_hero_mark_skips_defs_and_supports_preserve_colors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            layered_svg = tmp_path / "layered.svg"
            layered_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                '<defs>'
                '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
                '<stop offset="0%" stop-color="#1e3a5f"/>'
                '<stop offset="100%" stop-color="#38bdf8"/>'
                '</linearGradient>'
                '<clipPath id="clip0"><path d="M 0 0 L 100 0 L 100 100 Z"/></clipPath>'
                '</defs>'
                '<g clip-path="url(#clip0)">'
                '<path d="M 10 10 L 90 10 L 50 90 Z" fill="url(#bg)"/>'
                '</g>'
                "</svg>",
                encoding="utf-8",
            )
            # Monochrome mode must skip paths inside <defs>/<clipPath>.
            _, paths = render.load_mark_geometry({"svg_file": "layered.svg"}, base_dir=tmp_path)
            self.assertEqual(len(paths), 1)
            self.assertEqual(paths[0][0], "M 10 10 L 90 10 L 50 90 Z")

            # preserve_colors mode must prefix IDs so they cannot collide with hero's id="bg".
            spec = {
                "palette": "spectral-navy",
                "hero": {
                    "wordmark": "COMPASS",
                    "eyebrow": "MULTICOLOR EMBLEM",
                    "mark": {
                        "svg_file": "layered.svg",
                        "preserve_colors": True,
                        "tile_from": "#1b2a4a",
                        "tile_to": "#0e172a",
                    },
                    "headline": ["Full color mark."],
                    "subtitle": ["Preserves safe gradients with scoped IDs."],
                },
                "attribution": False,
            }
            out_dir = tmp_path / "assets"
            render.build_from_spec(spec, out_dir, check=True, base_dir=tmp_path)
            hero_svg = (out_dir / "hero.svg").read_text(encoding="utf-8")
            self.assertIn('id="mfm-bg"', hero_svg)
            self.assertIn('url(#mfm-bg)', hero_svg)
            self.assertIn('url(#mfm-clip0)', hero_svg)

            # Unsafe elements inside preserve_colors must be rejected.
            bad_embed = tmp_path / "bad_embed.svg"
            bad_embed.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                '<image href="https://evil.example/x.png" width="10" height="10"/></svg>',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                render.load_mark_artwork({"svg_file": "bad_embed.svg"}, base_dir=tmp_path)

    def test_hero_mark_supports_safe_svg_animation_and_rejects_unsafe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            anim_svg = tmp_path / "anim.svg"
            anim_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
                '<defs><style>@keyframes tilt { 0%, 100% { transform: rotate(0deg); } 50% { transform: rotate(20deg); } } .shape { animation: tilt 6s infinite; }</style></defs>'
                '<g class="shape"><path d="M 5 5 L 35 5 L 20 35 Z" fill="#38bdf8">'
                '<animate attributeName="d" values="M 5 5 L 35 5 L 20 35 Z;M 5 8 L 35 8 L 20 32 Z;M 5 5 L 35 5 L 20 35 Z" keyTimes="0;0.5;1" dur="6s" repeatCount="indefinite"/>'
                '</path></g></svg>',
                encoding="utf-8",
            )
            spec = {
                "palette": "spectral-navy",
                "hero": {
                    "wordmark": "BEACON",
                    "eyebrow": "ANIMATED MARK",
                    "mark": {
                        "svg_file": "anim.svg",
                        "preserve_colors": True,
                        "tile_sheen": "#e2e8f0",
                        "tile_sheen_dur": "7.5s",
                    },
                    "headline": ["Calm motion."],
                    "subtitle": ["Pure CSS and SMIL inside a GitHub-safe SVG."],
                    "schematic": {"status": "alive", "status_pulse": True},
                },
                "attribution": False,
            }
            out_dir = tmp_path / "assets"
            render.build_from_spec(spec, out_dir, check=True, base_dir=tmp_path)
            hero_svg = (out_dir / "hero.svg").read_text(encoding="utf-8")
            self.assertIn("@keyframes tilt", hero_svg)
            self.assertIn('attributeName="d"', hero_svg)
            self.assertIn("mfTileSheen", hero_svg)
            self.assertIn("mfStatusRing", hero_svg)

            bad_css = tmp_path / "bad_css.svg"
            bad_css.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                '<style>.x { background: url(https://evil.example/a.png); }</style></svg>',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                render.load_mark_artwork({"svg_file": "bad_css.svg"}, base_dir=tmp_path)

            bad_anim = tmp_path / "bad_anim.svg"
            bad_anim.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                '<path d="M 0 0 L 10 10"><animate attributeName="href" values="javascript:alert(1)" dur="1s"/></path></svg>',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                render.load_mark_artwork({"svg_file": "bad_anim.svg"}, base_dir=tmp_path)

    def test_update_readme_preserves_body_and_is_idempotent(self) -> None:
        spec = {
            "palette": "github-slate",
            "hero": {
                "eyebrow": "PROJECT",
                "headline": ["Header line"],
                "subtitle": ["Sub line"],
            },
            "attribution": False,
            "divider": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            readme = tmp_path / "README.md"
            readme.write_text("## Install\n\nRun `make`.\n", encoding="utf-8")

            render.build_from_spec(
                spec,
                tmp_path / "brand" / "readme",
                update_readme_path=readme,
                asset_prefix="./brand/readme",
                check=True,
            )
            first = readme.read_text(encoding="utf-8")
            self.assertIn(render.README_START_MARKER, first)
            self.assertIn(render.README_END_MARKER, first)
            self.assertIn("./brand/readme/hero.svg", first)
            self.assertIn("## Install\n\nRun `make`.\n", first)
            self.assertIn("\n---\n", first)
            self.assertNotIn("Built with [markframe]", first)

            # Second run must be byte-for-byte idempotent.
            render.build_from_spec(
                spec,
                tmp_path / "brand" / "readme",
                update_readme_path=readme,
                asset_prefix="./brand/readme",
                check=True,
            )
            second = readme.read_text(encoding="utf-8")
            self.assertEqual(first, second)

    def test_glyph_metrics_auto_wrap_and_alt_derivation(self) -> None:
        narrow = render.measure_text_px("iiiiii", 12, family="sans")
        wide = render.measure_text_px("WWWWWW", 12, family="sans")
        self.assertLess(narrow, wide * 0.4)

        spec = {
            "palette": "spectral-navy",
            "hero": {
                "wordmark": "RELAY",
                "eyebrow": "DETERMINISTIC ENGINE",
                "headline": ["Built to fit.", "Never clipped."],
                "subtitle": (
                    "Plain string subtitles wrap cleanly across two lines "
                    "using proportional glyph metrics before SVG emission."
                ),
                "chips": [{"label": "Zero Deps", "accent": "cyan"}],
                "schematic": {"status": "layout: verified"},
            },
            "cards": [
                {
                    "eyebrow": "WRAP TEST",
                    "title": "Measured Wrapping",
                    "url": "https://example.com/wrap",
                    "lines": (
                        "Card body paragraphs wrap deterministically into two "
                        "lines that fit within the 378px card column."
                    ),
                    "footer": "AUTO-WRAPPED",
                }
            ],
            "attribution": False,
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "assets"
            readme = tmp_path / "README.md"
            render.build_from_spec(spec, out_dir, readme_path=readme, check=True)
            hero_svg = (out_dir / "hero.svg").read_text(encoding="utf-8")
            self.assertIn('y="148"', hero_svg)
            self.assertIn('y="167"', hero_svg)
            readme_text = readme.read_text(encoding="utf-8")
            self.assertIn('alt="RELAY -- Built to fit. Never clipped."', readme_text)
            self.assertNotIn('alt="Header"', readme_text)

    def test_validate_layout_rejects_collisions_and_overflows(self) -> None:
        bad_spec = {
            "palette": "spectral-navy",
            "hero": {
                "eyebrow": "TEST",
                "headline": ["Short."],
                "subtitle": [
                    "This single explicit subtitle line is deliberately far too long to fit left of the schematic box."
                ],
                "chips": [
                    {"label": "Very Wide Chip Number One"},
                    {"label": "Very Wide Chip Number Two"},
                    {"label": "Very Wide Chip Number Three"},
                ],
                "schematic": {
                    "status": "status: this monospace string overflows the 264px status bar"
                },
            },
            "cards": [
                {
                    "eyebrow": "CARD",
                    "title": "An Excessively Long Card Title That Overflows The 422px Card",
                    "lines": ["Ok."],
                    "footer": "OK",
                }
            ],
        }
        errors = render.validate_layout(bad_spec)
        joined = "\n".join(errors)
        self.assertIn("hero.subtitle[0]", joined)
        self.assertIn("hero.chips", joined)
        self.assertIn("hero.schematic.status", joined)
        self.assertIn("cards[0].title", joined)

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                render.build_from_spec(bad_spec, Path(tmp) / "assets", check=True)

    def test_verify_clean_and_check_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "docs").mkdir()
            (tmp_path / "docs" / "GUIDE.md").write_text("# Guide\n\n## Setup Steps\n", encoding="utf-8")
            readme = tmp_path / "README.md"
            readme.write_text("## Install Guide\n\nRun it.\n", encoding="utf-8")
            out_dir = tmp_path / "assets"
            out_dir.mkdir()
            # Unmanaged logo file must survive --clean; stale nav pill must be deleted.
            (out_dir / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
            (out_dir / "nav-old-link.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")

            spec = {
                "palette": "github-slate",
                "hero": {
                    "wordmark": "KIT",
                    "eyebrow": "VERIFY GATE",
                    "headline": ["Zero drift."],
                    "subtitle": ["Byte-for-byte sync check."],
                },
                "nav": [
                    {"label": "Install", "url": "#install-guide", "accent": "cyan"},
                    {"label": "Guide", "url": "./docs/GUIDE.md#setup-steps", "accent": "teal"},
                ],
                "attribution": False,
                "divider": True,
            }
            spec_path = tmp_path / "spec.json"
            spec_path.write_text(json.dumps(spec), encoding="utf-8")

            # Before clean render, verify detects missing SVGs and orphan.
            drifts = render.verify_from_spec(
                spec, out_dir, update_readme_path=readme, asset_prefix="./assets", check_links=True
            )
            self.assertTrue(any("missing SVG" in d for d in drifts))
            self.assertTrue(any("orphaned SVG" in d for d in drifts))

            # Render with --clean removes nav-old-link.svg but keeps logo.svg.
            render.build_from_spec(
                spec,
                out_dir,
                update_readme_path=readme,
                asset_prefix="./assets",
                check=True,
                clean=True,
                check_links=True,
            )
            self.assertTrue((out_dir / "logo.svg").is_file())
            self.assertFalse((out_dir / "nav-old-link.svg").exists())

            # CLI --verify passes cleanly.
            res = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "render.py"),
                    str(spec_path),
                    "-o",
                    str(out_dir),
                    "--update-readme",
                    str(readme),
                    "--asset-prefix",
                    "./assets",
                    "--verify",
                    "--check-links",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)

            # Mutating one SVG causes --verify to fail non-zero without rewriting.
            hero_file = out_dir / "hero.svg"
            hero_file.write_text(hero_file.read_text(encoding="utf-8") + "\n<!-- drift -->\n", encoding="utf-8")
            bad = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "render.py"),
                    str(spec_path),
                    "-o",
                    str(out_dir),
                    "--update-readme",
                    str(readme),
                    "--verify",
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("drifted SVG", bad.stderr)

            # Broken local link fails --check-links.
            spec["nav"].append({"label": "Missing", "url": "./docs/NOPE.md"})
            link_errs = render.validate_links(spec, tmp_path, readme_text=readme.read_text(encoding="utf-8"))
            self.assertEqual(len(link_errs), 1)
            self.assertIn("NOPE.md", link_errs[0])

    def test_extends_theme_inheritance_cycle_detection_and_light_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            shared_dir = tmp_path / "org-brand"
            repo_dir = tmp_path / "repo" / "brand" / "readme"
            shared_dir.mkdir(parents=True)
            repo_dir.mkdir(parents=True)

            (shared_dir / "emblem.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                '<path d="M 2 12 L 12 2 L 22 12 L 12 22 Z"/></svg>',
                encoding="utf-8",
            )
            theme = {
                "palette": "obsidian-emerald",
                "palette_overrides": {"cyan": "#22d3ee"},
                "light_palette": "warm-paper",
                "attribution": False,
                "divider": True,
                "hero": {
                    "mark": {
                        "svg_file": "emblem.svg",
                        "fill": "#ffffff",
                        "tile_from": "#1e3a5f",
                        "tile_to": "#0f172a",
                    }
                },
            }
            (shared_dir / "theme.json").write_text(json.dumps(theme), encoding="utf-8")

            child = {
                "extends": "../../../org-brand/theme.json",
                "palette_overrides": {"amber": "#f59e0b"},
                "hero": {
                    "wordmark": "RELAY",
                    "eyebrow": "SHARED ORG THEME",
                    "headline": ["Inherited tokens."],
                    "subtitle": ["Parent mark path resolves relative to theme.json."],
                },
                "nav": [{"label": "Docs", "url": "https://example.com/docs"}],
            }
            spec_path = repo_dir / "spec.json"
            spec_path.write_text(json.dumps(child), encoding="utf-8")

            loaded = render.load_spec(spec_path)
            self.assertEqual(loaded["palette"], "obsidian-emerald")
            self.assertEqual(loaded["palette_overrides"]["cyan"], "#22d3ee")
            self.assertEqual(loaded["palette_overrides"]["amber"], "#f59e0b")

            out_dir = tmp_path / "out"
            readme = tmp_path / "README.md"
            written = render.build_from_spec(loaded, out_dir, readme_path=readme, check=True)
            names = {p.name for p in written}
            self.assertEqual(names, {"hero.svg", "hero-light.svg", "nav-docs.svg", "nav-docs-light.svg"})
            readme_text = readme.read_text(encoding="utf-8")
            self.assertIn("<picture>", readme_text)
            self.assertIn("prefers-color-scheme: light", readme_text)
            self.assertIn("hero-light.svg", readme_text)
            self.assertIn("#faf8f5", (out_dir / "hero-light.svg").read_text(encoding="utf-8"))

            # Cycle detection must fail clearly.
            cyc_a = tmp_path / "a.json"
            cyc_b = tmp_path / "b.json"
            cyc_a.write_text(json.dumps({"extends": "b.json"}), encoding="utf-8")
            cyc_b.write_text(json.dumps({"extends": "a.json"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                render.load_spec(cyc_a)

    def test_theme_cli_extracts_css_tokens(self) -> None:
        css = """
        /* Brand tokens */
        :root {
          --raw-accent: #38bdf8;
          --background: #0a101d;
          --surface: #121c2e;
          --border: rgb(36, 51, 86);
          --text-primary: #fff;
          --accent: var(--raw-accent);
        }
        """
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            css_file = tmp_path / "tokens.css"
            out_file = tmp_path / "theme.json"
            css_file.write_text(css, encoding="utf-8")

            res = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "render.py"),
                    "theme",
                    "--from-css",
                    str(css_file),
                    "--base",
                    "github-slate",
                    "-o",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("5 token override(s)", res.stdout)
            theme = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(theme["palette"], "github-slate")
            self.assertEqual(theme["palette_overrides"]["bg"], "#0a101d")
            self.assertEqual(theme["palette_overrides"]["card"], "#121c2e")
            self.assertEqual(theme["palette_overrides"]["border"], "#243356")
            self.assertEqual(theme["palette_overrides"]["fg"], "#ffffff")
            self.assertEqual(theme["palette_overrides"]["cyan"], "#38bdf8")

    def test_init_scaffolds_valid_spec_and_renders_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "sample-tool"
            (repo / "src").mkdir(parents=True)
            (repo / "tests").mkdir()
            (repo / "docs").mkdir()
            (repo / "brand").mkdir()
            (repo / "src" / "main.rs").write_text("fn main() {}\n", encoding="utf-8")
            (repo / "tests" / "basic.rs").write_text("", encoding="utf-8")
            (repo / "Cargo.toml").write_text(
                '[package]\nname = "sample-tool"\ndescription = "Fast local CLI."\n',
                encoding="utf-8",
            )
            (repo / "Makefile").write_text("check:\n\tcargo test\n", encoding="utf-8")
            (repo / "LICENSE").write_text("MIT License\n", encoding="utf-8")
            (repo / "docs" / "DESIGN.md").write_text("# Design\n", encoding="utf-8")
            (repo / "brand" / "mark.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                '<path d="M 4 28 L 16 4 L 28 28 Z" fill="#ffffff"/></svg>',
                encoding="utf-8",
            )
            readme = repo / "README.md"
            readme.write_text(
                "# Sample Tool\n\n"
                "Deterministic command-line utility for structured checks with zero external dependencies.\n\n"
                "## Quick Start\n\nRun `make check`.\n",
                encoding="utf-8",
            )

            res = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "render.py"),
                    "init",
                    str(repo),
                    "--render",
                    "--update-readme",
                    str(readme),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("scaffolded", res.stdout)
            spec_file = repo / "brand" / "readme" / "spec.json"
            self.assertTrue(spec_file.is_file())
            self.assertTrue((repo / "brand" / "readme" / "hero.svg").is_file())
            spec_data = json.loads(spec_file.read_text(encoding="utf-8"))
            self.assertEqual(spec_data["hero"]["mark"]["svg_file"], "../mark.svg")
            self.assertEqual(len(spec_data["cards"]), 2)
            self.assertIn(render.README_START_MARKER, readme.read_text(encoding="utf-8"))

            # Resulting scaffold must immediately pass --verify --check-links.
            verify = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "render.py"),
                    str(spec_file),
                    "-o",
                    str(repo / "brand" / "readme"),
                    "--asset-prefix",
                    "./brand/readme",
                    "--update-readme",
                    str(readme),
                    "--verify",
                    "--check-links",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(verify.returncode, 0, verify.stderr)

    def test_preview_export_html_and_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_html = tmp_path / "preview.html"
            res = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "render.py"),
                    "preview",
                    str(ROOT / "spec.json"),
                    "--export-html",
                    str(out_html),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("wrote preview snapshot", res.stdout)
            html_text = out_html.read_text(encoding="utf-8")
            self.assertIn("All checks passing", html_text)
            self.assertIn("data:image/svg+xml;base64,", html_text)
            self.assertIn("Desktop 896px", html_text)

            # Broken layout shows diagnostics banner instead of crashing preview.
            bad_spec = tmp_path / "bad.json"
            bad_spec.write_text(
                json.dumps(
                    {
                        "palette": "spectral-navy",
                        "hero": {
                            "eyebrow": "BAD",
                            "headline": ["Test"],
                            "schematic": {
                                "status": "status string far too wide for the 264px schematic bar"
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            bad_html, _ = render.build_preview_html(bad_spec, standalone=True)
            self.assertIn("Layout / Validation Issues", bad_html)
            self.assertIn("hero.schematic.status", bad_html)

    def test_json_schema_matches_palettes_and_bundled_specs(self) -> None:
        schema = json.loads((ROOT / "spec.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(
            set(schema["$defs"]["paletteName"]["enum"]),
            set(render.PALETTES.keys()),
        )
        allowed_top = set(schema["properties"].keys())
        for spec_file in (ROOT / "spec.json", ROOT / "examples" / "security-architect" / "spec.json"):
            data = json.loads(spec_file.read_text(encoding="utf-8"))
            self.assertTrue(set(data.keys()).issubset(allowed_top), f"unexpected keys in {spec_file}")


if __name__ == "__main__":
    unittest.main()
