"""Unit tests for markframe SVG rendering, escaping, and GitHub safety validation."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import threading
import time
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
            self.assertIn(">RELAY<", hero_svg)
            self.assertIn('y="159"', hero_svg)
            self.assertIn('y="178"', hero_svg)
            card_svg = (out_dir / "card-measured-wrapping.svg").read_text(encoding="utf-8")
            self.assertIn('y="80"', card_svg)
            self.assertIn('y="98"', card_svg)
            readme_text = readme.read_text(encoding="utf-8")
            self.assertIn('alt="RELAY -- Built to fit. Never clipped."', readme_text)
            self.assertNotIn('alt="Header"', readme_text)

            # auto_wrap=True re-wraps array inputs and feature pillars cleanly.
            wrapped_spec = {
                "palette": "spectral-navy",
                "auto_wrap": True,
                "hero": {
                    "eyebrow": "WRAP",
                    "headline": ["Clean", "wrapping."],
                    "subtitle": ["A long first line that should flow", "smoothly across two lines."],
                },
                "feature": {
                    "eyebrow": "FEATURE",
                    "title": "Auto-wrap pillars",
                    "lead": "Testing pillar wrapping.",
                    "lead_emphasis": "Zero clipping.",
                    "pillars": [
                        {
                            "label": "01 WRAP",
                            "lines": ["Pillar text wraps cleanly into three narrow lines inside each box."],
                        },
                        {"label": "02 FIT", "lines": ["Short line."]},
                        {"label": "03 CHECK", "lines": ["Short line."]},
                        {"label": "04 PASS", "lines": ["Short line."]},
                    ],
                },
                "attribution": False,
            }
            out_dir2 = tmp_path / "assets2"
            render.build_from_spec(wrapped_spec, out_dir2, check=True)
            feat_svg = (out_dir2 / "feature.svg").read_text(encoding="utf-8")
            self.assertIn('y="63"', feat_svg)
            self.assertIn('y="79"', feat_svg)

        # wrap_text_lines must preserve trailing overflow so validate_layout flags it.
        overflow = render.wrap_text_lines(
            "word " * 40,
            max_px=120,
            max_lines=2,
            font_size=12,
            family="sans",
        )
        self.assertEqual(len(overflow), 2)
        self.assertGreater(render.measure_text_px(overflow[-1], 12, family="sans"), 120)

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

            # Mutating one SVG causes --verify to fail non-zero without rewriting disk.
            hero_file = out_dir / "hero.svg"
            drifted_content = hero_file.read_text(encoding="utf-8") + "\n<!-- drift -->\n"
            hero_file.write_text(drifted_content, encoding="utf-8")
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
            self.assertEqual(hero_file.read_text(encoding="utf-8"), drifted_content)

            # Re-render cleanly, then mutate README block to verify README drift detection.
            render.build_from_spec(
                spec, out_dir, update_readme_path=readme, asset_prefix="./assets", check=True
            )
            readme_orig = readme.read_text(encoding="utf-8")
            readme.write_text(readme_orig.replace("hero.svg", "stale-hero.svg"), encoding="utf-8")
            md_drifts = render.verify_from_spec(
                spec, out_dir, update_readme_path=readme, asset_prefix="./assets"
            )
            self.assertTrue(any("drifted README block" in d for d in md_drifts))

    def test_validate_links_rejects_escape_and_broken_anchors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (root / "docs").mkdir()
            (root / "docs" / "GUIDE.md").write_text(
                "# Guide\n\n## _Italic_ Heading\n\n    # indented code comment\n",
                encoding="utf-8",
            )
            outside = Path(tmp) / "secret.md"
            outside.write_text("# Outside\n", encoding="utf-8")
            readme_text = "# Title\n\n## Real Section\n\n```sh\n# not a heading\n~~~\n```\n"

            # Valid query string + italic anchor pass.
            ok_spec = {
                "nav": [
                    {"label": "Section", "url": "#real-section"},
                    {"label": "Guide", "url": "./docs/GUIDE.md?plain=1#italic-heading"},
                ]
            }
            self.assertEqual(render.validate_links(ok_spec, root, readme_text=readme_text), [])

            # Absolute path, parent traversal, javascript:, missing README & file anchors all fail.
            bad_spec = {
                "nav": [
                    {"label": "Abs", "url": "/etc/hosts"},
                    {"label": "Escape", "url": "../secret.md"},
                    {"label": "XSS", "url": "javascript:alert(1)"},
                    {"label": "BadAnch", "url": "#missing-anchor"},
                    {"label": "CodeAnch", "url": "#not-a-heading"},
                    {"label": "BadFileAnch", "url": "./docs/GUIDE.md#missing-anchor"},
                    {"label": "IndentedAnch", "url": "./docs/GUIDE.md#indented-code-comment"},
                ]
            }
            errs = render.validate_links(bad_spec, root, readme_text=readme_text)
            joined = "\n".join(errs)
            self.assertEqual(len(errs), 7, joined)
            self.assertIn("absolute local path", joined)
            self.assertIn("escapes repository root", joined)
            self.assertIn("disallowed URL scheme", joined)
            self.assertIn("#missing-anchor", joined)

    def test_duplicate_slugs_and_light_suffix_collisions_rejected(self) -> None:
        dup_nav = {
            "palette": "spectral-navy",
            "hero": {"eyebrow": "TEST", "headline": ["Dup."]},
            "nav": [
                {"label": "Design", "url": "https://example.com/a"},
                {"label": "Design", "url": "https://example.com/b"},
            ],
        }
        with self.assertRaises(ValueError) as ctx:
            render.render_bundle(dup_nav, check=True)
        self.assertIn("duplicate SVG output filename", str(ctx.exception))

        light_clash = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "hero": {"eyebrow": "TEST", "headline": ["Light."]},
            "nav": [
                {"label": "Docs", "url": "https://example.com/a"},
                {"label": "Docs Light", "url": "https://example.com/b"},
            ],
        }
        with self.assertRaises(ValueError) as ctx2:
            render.render_bundle(light_clash, check=True)
        self.assertIn("nav-docs-light.svg", str(ctx2.exception))

    def test_validate_svg_allows_harmless_text_and_clean_preserves_mark(self) -> None:
        # Harmless prose containing '--only=fast' must not trigger event-handler rejection.
        spec = {
            "palette": "spectral-navy",
            "hero": {
                "eyebrow": "CLI",
                "headline": ["Safe text."],
                "subtitle": ["Run with --only=fast and --onboard=true cleanly."],
            },
        }
        svgs, _ = render.render_bundle(spec, check=True)
        self.assertIn("--only=fast", svgs["hero.svg"])

        # Clean & verify must not unlink hero.mark.svg_file or symlinks in --out.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "assets"
            out_dir.mkdir()
            mark_file = out_dir / "feature.svg"
            mark_file.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                '<path d="M 1 1 L 9 1 L 5 9 Z"/></svg>',
                encoding="utf-8",
            )
            outside_svg = tmp_path / "external.svg"
            outside_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
            sym = out_dir / "nav-sym.svg"
            sym.symlink_to(outside_svg)

            mark_spec = {
                "palette": "spectral-navy",
                "hero": {
                    "wordmark": "MARK",
                    "eyebrow": "PROTECT",
                    "mark": {"svg_file": "feature.svg"},
                    "headline": ["Safe mark."],
                },
            }
            render.build_from_spec(mark_spec, out_dir, check=True, clean=True, base_dir=out_dir)
            self.assertTrue(mark_file.is_file())
            self.assertTrue(sym.is_symlink())
            self.assertEqual(render.verify_from_spec(mark_spec, out_dir, base_dir=out_dir), [])

    def test_narrow_explicit_pill_width_rejected(self) -> None:
        spec = {
            "palette": "spectral-navy",
            "hero": {
                "eyebrow": "TEST",
                "headline": ["Widths."],
                "chips": [{"label": "Long Chip Label", "width": 40}],
            },
            "nav": [{"label": "Documentation", "url": "https://example.com", "width": 40}],
        }
        errs = render.validate_layout(spec)
        joined = "\n".join(errs)
        self.assertIn("hero.chips[0] explicit width", joined)
        self.assertIn("nav[0] explicit width", joined)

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
            self.assertIn('media="(prefers-color-scheme: dark)"', readme_text)
            self.assertIn('media="(prefers-color-scheme: light)"', readme_text)
            self.assertIn("hero-light.svg", readme_text)
            self.assertIn("#faf8f5", (out_dir / "hero-light.svg").read_text(encoding="utf-8"))

            # Cycle detection must fail clearly.
            cyc_a = tmp_path / "a.json"
            cyc_b = tmp_path / "b.json"
            cyc_a.write_text(json.dumps({"extends": "b.json"}), encoding="utf-8")
            cyc_b.write_text(json.dumps({"extends": "a.json"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                render.load_spec(cyc_a)

            # List-form extends, inline mark override clearing parent svg_file, light_palette_overrides, and bad types.
            extra_theme = tmp_path / "extra.json"
            extra_theme.write_text(
                json.dumps({"light_palette_overrides": {"cyan": "#0369a1"}}),
                encoding="utf-8",
            )
            inline_child = tmp_path / "inline.json"
            inline_child.write_text(
                json.dumps(
                    {
                        "extends": ["org-brand/theme.json", "extra.json"],
                        "hero": {
                            "wordmark": "INLINE",
                            "eyebrow": "OVERRIDE",
                            "mark": {"view_box": "0 0 10 10", "path": "M 0 0 L 10 10 L 0 10 Z"},
                            "headline": ["Inline path."],
                        },
                    }
                ),
                encoding="utf-8",
            )
            loaded_inline = render.load_spec(inline_child)
            self.assertNotIn("svg_file", loaded_inline["hero"]["mark"])
            self.assertNotIn("preserve_colors", loaded_inline["hero"]["mark"])
            svgs_inline, _ = render.render_bundle(loaded_inline, check=True)
            self.assertIn("#0369a1", svgs_inline["hero-light.svg"])

            for bad_ext in (123, {"a": 1}):
                bad_file = tmp_path / "bad_ext.json"
                bad_file.write_text(json.dumps({"extends": bad_ext}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    render.load_spec(bad_file)

    def test_theme_cli_extracts_css_tokens(self) -> None:
        css = """
        /* Brand tokens */
        :root {
          --raw-accent: #38bdf8;
          --background: #0a101d !important;
          --surface: #121c2e;
          --border: rgb(36, 51, 86);
          --border-light: rgba(255, 255, 255, 0.08);
          --text-primary: #fff;
          --accent: var(--raw-accent, rgb(1, 2, 3));
          --blue: var(--missing-var, rgb(10, 20, 30))
        }
        [data-theme="light"] {
          --background: #ffffff;
          --text-primary: #000000;
        }
        @media (prefers-color-scheme: light) {
          :root { --surface: #fafafa; }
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
            self.assertIn("6 token override(s)", res.stdout)
            theme = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(theme["palette"], "github-slate")
            self.assertEqual(theme["palette_overrides"]["bg"], "#0a101d")
            self.assertEqual(theme["palette_overrides"]["card"], "#121c2e")
            self.assertEqual(theme["palette_overrides"]["border"], "#243356")
            self.assertNotIn("border_light", theme["palette_overrides"])
            self.assertEqual(theme["palette_overrides"]["fg"], "#ffffff")
            self.assertEqual(theme["palette_overrides"]["cyan"], "#38bdf8")
            self.assertEqual(theme["palette_overrides"]["blue"], "#0a141e")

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

    def test_init_deduplicates_slugs_and_clamps_long_unbreakable_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "edge-repo"
            (repo / "src").mkdir(parents=True)
            (repo / "SKILL.md").write_text("# Skill\n", encoding="utf-8")
            (repo / "README.md").write_text(
                "# https://example.com/organization/very-long-repository-name-exceeding-480px-width\n\n"
                "https://example.com/organization/another-extremely-long-unbreakable-url-exceeding-480px-width tail.\n\n"
                "## Skill\n\n## Src\n\n## Src\n",
                encoding="utf-8",
            )
            spec = render.scaffold_spec_from_repo(repo)
            self.assertEqual(render.validate_layout(spec), [])
            svgs, _ = render.render_bundle(spec, check=True)
            self.assertIn("hero.svg", svgs)
            self.assertEqual(
                render.validate_links(spec, repo, readme_text=(repo / "README.md").read_text(encoding="utf-8")),
                [],
            )

    def test_preview_sanitizes_footer_urls_and_serves_live_http(self) -> None:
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

            # Untrusted spec: XSS in footer, javascript: URL, markdown link inside alt, invalid layout.
            xss_spec = tmp_path / "untrusted.json"
            xss_spec.write_text(
                json.dumps(
                    {
                        "palette": "spectral-navy",
                        "light_palette": "warm-paper",
                        "hero": {
                            "eyebrow": "TEST",
                            "headline": ["Safe preview."],
                            "alt": "See [docs](https://example.com) now",
                            "url": "javascript:alert(1)",
                            "schematic": {
                                "status": "status string far too wide for the 264px schematic bar"
                            },
                        },
                        "footer_lines": [
                            "<script>alert('xss')</script>",
                            "[bad](javascript:alert(2)) and [good](https://example.com)",
                        ],
                    }
                ),
                encoding="utf-8",
            )
            bad_html, safe_svgs = render.build_preview_html(xss_spec, standalone=True)
            self.assertIn("Layout / Validation Issues", bad_html)
            self.assertIn("hero.schematic.status", bad_html)
            self.assertNotIn("<script>alert('xss')</script>", bad_html)
            self.assertIn("&lt;script&gt;alert('xss')&lt;/script&gt;", bad_html)
            self.assertNotIn('href="javascript:', bad_html)
            self.assertIn('alt="See [docs](https://example.com) now"', bad_html)
            self.assertIn('<a href="https://example.com">good</a>', bad_html)
            self.assertIn("applyTheme(initialTheme);", bad_html)
            self.assertIn("hero.svg", safe_svgs)

            # Malformed mid-edit spec surfaces cleanly in diagnostics instead of raising.
            malformed = tmp_path / "malformed.json"
            malformed.write_text(json.dumps({"nav": [{"label": "NoUrl"}]}), encoding="utf-8")
            mal_html, mal_svgs = render.build_preview_html(malformed, standalone=True)
            self.assertIn("Layout / Validation Issues", mal_html)
            self.assertEqual(mal_svgs, {})

            # Exercise preview HTTP request handler hermetically (/, /assets/hero.svg, /api/version, 404, CSP headers).
            cache: dict[str, object] = {}
            lock = threading.Lock()
            st, hdrs, payload = render.handle_preview_request(ROOT / "spec.json", "/api/version", cache, lock)
            self.assertEqual(st, 200)
            self.assertIn("version", json.loads(payload.decode("utf-8")))

            st, hdrs, payload = render.handle_preview_request(ROOT / "spec.json", "/", cache, lock)
            self.assertEqual(st, 200)
            self.assertIn("All checks passing", payload.decode("utf-8"))
            self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")

            st, hdrs, payload = render.handle_preview_request(
                ROOT / "spec.json", "/assets/hero.svg?v=1", cache, lock
            )
            self.assertEqual(st, 200)
            self.assertIn("<svg", payload.decode("utf-8"))
            self.assertEqual(hdrs.get("Content-Security-Policy"), "sandbox")
            self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")

            st, _, _ = render.handle_preview_request(
                ROOT / "spec.json", "/assets/does-not-exist.svg", cache, lock
            )
            self.assertEqual(st, 404)

            # An SVG failing validate_svg must be omitted from /assets/ rather than served.
            bad_svg_spec = tmp_path / "bad_svg.json"
            bad_svg_spec.write_text(
                json.dumps(
                    {
                        "palette": "spectral-navy",
                        "hero": {
                            "eyebrow": "UNSAFE",
                            "headline": ["Test"],
                            "subtitle": ["javascript:alert(1)"],
                        },
                    }
                ),
                encoding="utf-8",
            )
            bad_cache: dict[str, object] = {}
            st, _, bad_body = render.handle_preview_request(bad_svg_spec, "/", bad_cache, lock)
            self.assertEqual(st, 200)
            self.assertIn("blocked invalid SVG: hero.svg", bad_body.decode("utf-8"))
            st, _, _ = render.handle_preview_request(bad_svg_spec, "/assets/hero.svg", bad_cache, lock)
            self.assertEqual(st, 404)

    def test_body_modules_render_dark_and_light_all_palettes(self) -> None:
        base_spec: dict[str, object] = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "hero": {
                "eyebrow": "FULL PAGE",
                "headline": ["Complete framing."],
                "subtitle": ["All four body modules in dark and light."],
            },
            "stats": {
                "eyebrow": "METRICS  ·  R&D <TEST>",
                "url": "https://example.com/metrics",
                "items": [
                    {"label": "DEPS", "value": "0", "detail": "Stdlib only", "accent": "cyan"},
                    {"label": "MODES", "value": "Dark & Light", "detail": "Auto swap", "accent": "teal"},
                    {"label": "GATE", "value": "100%", "accent": "violet"},
                ],
            },
            "diagram": {
                "title": "DATA FLOW",
                "caption": "2-5 STAGES",
                "url": "https://example.com/flow",
                "nodes": [
                    {"title": "IN", "sub": "raw", "accent": "cyan", "arrow_label": "JSON"},
                    {"title": "CHECK", "sub": "bounds", "accent": "blue", "arrow_label": "OK"},
                    {
                        "title": "CORE",
                        "sub1": "render",
                        "sub2": "sanitize",
                        "accent": "violet",
                        "highlight": True,
                        "arrow_label": "SVG",
                    },
                    {"title": "OUT", "sub": "hosted", "accent": "teal"},
                ],
                "status": "pipeline: nominal & verified",
                "status_accent": "teal",
                "status_pulse": True,
            },
            "callout": {
                "kind": "tip",
                "title": "Zero-drift verification <CI>",
                "lines": (
                    "Run render.py --verify --check-links on every pull request so both top-level "
                    "banners and mid-README named blocks stay byte-for-byte synced with spec.json."
                ),
                "cta": "GUIDE ↗",
                "url": "https://example.com/ci",
            },
            "sections": [
                {
                    "index": "01",
                    "eyebrow": "CHAPTER",
                    "title": "Architecture & Flow",
                    "meta": "ZERO DEPS",
                    "accent": "cyan",
                    "url": "https://example.com/arch",
                },
                {
                    "slug": "minimal-sec",
                    "title": "Minimal Ribbon Without Meta",
                    "accent": "amber",
                },
            ],
            "attribution": False,
            "divider": True,
        }

        for palette_name in render.PALETTES:
            spec = dict(base_spec, palette=palette_name)
            with tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp) / "assets"
                readme = Path(tmp) / "README.md"
                written = render.build_from_spec(spec, out_dir, readme_path=readme, check=True)
                names = {p.name for p in written}
                expected_stems = {
                    "hero",
                    "stats",
                    "diagram",
                    "callout",
                    "section-architecture-flow",
                    "section-minimal-sec",
                }
                for stem in expected_stems:
                    self.assertIn(f"{stem}.svg", names)
                    self.assertIn(f"{stem}-light.svg", names)

                diag_svg = (out_dir / "diagram.svg").read_text(encoding="utf-8")
                self.assertIn("mfDiagStatusRing", diag_svg)
                self.assertIn("prefers-reduced-motion: reduce", diag_svg)
                self.assertIn("&amp;", diag_svg)
                self.assertIn("JSON", diag_svg)

                callout_svg = (out_dir / "callout.svg").read_text(encoding="utf-8")
                self.assertIn("&lt;CI&gt;", callout_svg)
                self.assertIn("GUIDE ↗", callout_svg)
                self.assertIn('height="118"', callout_svg)

                readme_text = readme.read_text(encoding="utf-8")
                self.assertIn("stats-light.svg", readme_text)
                self.assertIn("diagram-light.svg", readme_text)
                self.assertIn("callout-light.svg", readme_text)
                self.assertIn("section-architecture-flow-light.svg", readme_text)

        # Exercise all callout kinds (including title-only 0-line height=76 and 1-line height=100)
        # plus 2-node and 5-node diagrams without status/arrow labels.
        for kind in render.CALLOUT_PRESETS:
            svg0 = render.render_callout({"kind": kind, "title": f"Kind {kind}"}, render.PALETTES["spectral-navy"])
            render.validate_svg(svg0, f"callout-{kind}.svg")
            self.assertIn('height="76"', svg0)
            svg1 = render.render_callout(
                {"kind": kind, "title": f"Kind {kind}", "lines": ["One clean line."]},
                render.PALETTES["warm-paper"],
            )
            render.validate_svg(svg1, f"callout-{kind}-1.svg")
            self.assertIn('height="100"', svg1)

        for count in (2, 5):
            diag = {"nodes": [{"title": f"S{i}", "sub": f"step {i}"} for i in range(1, count + 1)]}
            self.assertEqual(render.validate_layout({"diagram": diag}), [])
            dsvg = render.render_diagram(diag, render.PALETTES["spectral-navy"])
            render.validate_svg(dsvg, f"diag-{count}.svg")
            self.assertIn('height="166"', dsvg)

    def test_body_modules_layout_bounds_and_validation(self) -> None:
        bad_spec = {
            "palette": "spectral-navy",
            "stats": {
                "eyebrow": "E" * 120,
                "url": "javascript:alert(1)",
                "items": [
                    {"label": "A VERY LONG METRIC LABEL OVERFLOW", "value": "999999999999999999", "detail": "D" * 60},
                    {"label": "OK", "value": "1"},
                    {"label": "OK2", "value": "2"},
                    {"label": "OK3", "value": "3"},
                    {"label": "OK4", "value": "4"},
                ],
            },
            "sections": [
                {
                    "index": "LONGIDX",
                    "eyebrow": "EYEBROW",
                    "title": "An Extremely Long Editorial Section Heading That Collides With The Right Metadata Pill",
                    "meta": "META PILL TEXT THAT IS WAY TOO WIDE TO FIT INSIDE THREE HUNDRED PIXELS",
                    "url": "javascript:bad()",
                }
            ],
            "diagram": {
                "title": "A VERY LONG ARCHITECTURE HEADER TITLE FOR COLLISION TESTING",
                "caption": "RIGHT CAPTION THAT COLLIDES WITH HEADER TITLE ON THE SAME LINE",
                "url": "javascript:bad()",
                "nodes": [
                    {
                        "title": "OVERFLOWING_NODE_TITLE_TEXT",
                        "sub": "A subtitle way too wide for the node box",
                        "arrow_label": "WAYTOOLONGEDGE",
                    },
                    {"title": "NODE2", "sub1": "ok"},
                    {"title": "NODE3", "sub1": "ok"},
                    {"title": "NODE4", "sub1": "ok"},
                    {"title": "NODE5", "sub1": "ok"},
                ],
                "status": "status: " + "x" * 140,
            },
            "callout": {
                "kind": "bogus",
                "badge": "A" * 100,
                "cta": "OPEN GUIDE ↗",
                "title": "T" * 100,
                "lines": ["L1", "L2", "L3"],
                "url": "javascript:bad()",
            },
            "blocks": {
                "BAD_ID": {"type": "section", "title": "Nope"},
                "bad-type": {"type": "unknown"},
                "empty-cards": {"type": "cards", "cards": []},
            },
        }
        errors = render.validate_layout(bad_spec)
        joined = "\n".join(errors)
        for expected in (
            "stats.url",
            "stats.eyebrow",
            "stats.items[0].label",
            "stats.items[0].value",
            "stats.items[0].detail",
            "sections[0].url",
            "sections[0].index",
            "sections[0].meta",
            "sections[0].title",
            "diagram.url",
            "diagram.title collides with caption",
            "diagram.nodes[0].title",
            "diagram.nodes[0].sub",
            "diagram.nodes[0].arrow_label",
            "diagram.status",
            "callout.url",
            "callout.kind",
            "callout.badge collides with CTA pill",
            "callout.title",
            "callout.lines has 3 lines",
            "blocks.'BAD_ID'",
            "blocks.bad-type.type",
            "blocks.empty-cards.cards",
        ):
            self.assertIn(expected, joined)

        # Item/node count bounds (<2 and >5) plus non-dict/missing-required guards (M1, M2, Minor 4).
        count_errs = "\n".join(
            render.validate_layout(
                {
                    "stats": {"items": [{"label": "ONE", "value": "1"}]},
                    "diagram": {"nodes": [{"title": "ONLY"}]},
                    "feature": {"pillars": ["not-a-dict"]},
                    "cards": [{"eyebrow": "NO TITLE"}],
                    "blocks": {
                        "too-many-stats": {
                            "type": "stats",
                            "items": [{"label": f"M{i}", "value": str(i)} for i in range(6)],
                        },
                        "too-many-nodes": {
                            "type": "diagram",
                            "nodes": [{"title": f"N{i}"} for i in range(6)],
                        },
                        "bad-nodes": {"type": "diagram", "nodes": ["a", "b"]},
                        "bad-cards": {"type": "cards", "cards": [{"eyebrow": "MISSING"}]},
                        "bad-lines": {"type": "callout", "title": "Ok", "lines": 123},
                        "double--dash": {"type": "section", "title": "Nope"},
                    },
                }
            )
        )
        for expected in (
            "stats.items must have 2 to 5 items",
            "diagram.nodes must have 2 to 5 items",
            "feature.pillars[0] must be an object",
            "cards[0].title is required",
            "blocks.too-many-stats.items must have 2 to 5 items",
            "blocks.too-many-nodes.nodes must have 2 to 5 items",
            "blocks.bad-nodes.nodes[0] must be an object",
            "blocks.bad-cards.cards[0].title is required",
            "blocks.bad-lines.lines must be a string or list of strings",
            "blocks.'double--dash' ID must match",
        ):
            self.assertIn(expected, count_errs)

        # Whitespace-only callout badge falls back to preset label instead of rendering empty.
        ws_callout = render.render_callout(
            {"kind": "warning", "badge": "   ", "title": "Fallback badge"},
            render.PALETTES["spectral-navy"],
        )
        self.assertIn(">WARNING<", ws_callout)
        self.assertEqual(
            render.derive_callout_alt({"kind": "warning", "badge": "   ", "title": "Fallback badge"}),
            "WARNING: Fallback badge",
        )

        # Non-dict cards/blocks/sections/nav fail cleanly with ValueError (not KeyError/AttributeError) even without --check.
        with self.assertRaises(ValueError):
            render.render_bundle({"blocks": []}, check=False)
        with self.assertRaises(ValueError):
            render.render_bundle({"cards": [{"eyebrow": "E"}]}, check=False)
        with self.assertRaises(ValueError):
            render.render_bundle({"sections": [{}]}, check=False)
        with self.assertRaises(ValueError):
            render.render_bundle({"nav": [{"label": "MissingUrl"}]}, check=False)
        with self.assertRaises(ValueError):
            render.render_bundle(
                {"blocks": {"b1": {"type": "cards", "cards": [{"eyebrow": "E"}]}}},
                check=False,
            )

        # Malformed top-level hero/nav/chips produce layout errors instead of AttributeError.
        malformed_errs = "\n".join(
            render.validate_layout(
                {
                    "hero": None,
                    "nav": "not-a-list",
                }
            )
        )
        self.assertIn("hero must be an object", malformed_errs)
        self.assertIn("nav must be a list", malformed_errs)
        chip_errs = "\n".join(
            render.validate_layout(
                {"hero": {"eyebrow": "X", "chips": ["not-a-dict"], "schematic": "not-a-dict"}}
            )
        )
        self.assertIn("hero.chips[0] must be an object", chip_errs)
        self.assertIn("hero.schematic must be an object", chip_errs)

        # Diagram node with sub1/sub2 ignores an unused over-wide 'sub' field (matching render_diagram).
        diag_prec = {
            "diagram": {
                "nodes": [
                    {"title": "IN", "sub": "unused " * 20, "sub1": "used1", "sub2": "used2"},
                    {"title": "OUT", "sub": "done"},
                ]
            }
        }
        self.assertEqual(render.validate_layout(diag_prec), [])

        # Filename collisions across stats + blocks.light (light mode), sections vs blocks, and cards blocks.
        for colliding_spec in (
            {
                "palette": "spectral-navy",
                "light_palette": "warm-paper",
                "stats": {"items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]},
                "blocks": {
                    "light": {
                        "type": "stats",
                        "items": [{"label": "C", "value": "3"}, {"label": "D", "value": "4"}],
                    }
                },
            },
            {
                "palette": "spectral-navy",
                "sections": [{"slug": "intro", "title": "Intro"}],
                "blocks": {"intro": {"type": "section", "title": "Intro Block"}},
            },
            {
                "palette": "spectral-navy",
                "cards": [{"slug": "grp-one", "title": "Top Card"}],
                "blocks": {"grp": {"type": "cards", "cards": [{"slug": "one", "title": "Block Card"}]}},
            },
        ):
            with self.assertRaises(ValueError) as ctx:
                render.render_bundle(colliding_spec, check=True)
            self.assertIn("duplicate SVG output filename", str(ctx.exception))

        # Inheriting a block and changing its 'type' must replace instead of leaking stale parent keys.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            parent_f = tmp_path / "base.json"
            child_f = tmp_path / "child.json"
            parent_f.write_text(
                json.dumps(
                    {
                        "palette": "spectral-navy",
                        "blocks": {
                            "slot": {
                                "type": "callout",
                                "kind": "warning",
                                "title": "Old",
                                "url": "https://example.com/old",
                                "lines": ["Old line"],
                            },
                            "drop-me": {
                                "type": "section",
                                "title": "Removed in child",
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            child_f.write_text(
                json.dumps(
                    {
                        "extends": "base.json",
                        "blocks": {
                            "slot": {"type": "section", "title": "New Section"},
                            "drop-me": None,
                        },
                    }
                ),
                encoding="utf-8",
            )
            merged = render.load_spec(child_f)
            self.assertEqual(merged["blocks"]["slot"], {"type": "section", "title": "New Section"})
            self.assertNotIn("drop-me", merged["blocks"])
            self.assertEqual(render.validate_layout(merged), [])

    def test_named_blocks_splicing_idempotency_verify_clean_and_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "docs").mkdir()
            (tmp_path / "docs" / "ARCH.md").write_text("# Arch\n\n## Pipeline\n", encoding="utf-8")

            readme = tmp_path / "README.md"
            readme.write_text(
                "## Overview\n\n"
                "Inline doc mention: `<!-- markframe:block:not-real -->` must be ignored.\n\n"
                "```markdown\n"
                "<!-- markframe:block:also-ignored -->\n"
                "```\n\n"
                "<!-- markframe:block:kpi -->\n\n"
                "## Pipeline\n\n"
                "<!-- markframe:block:sec-pipe -->\n\n"
                "<!-- markframe:block:flow -->\n\n"
                "<!-- markframe:block:note-tip -->\n\n"
                "<!-- markframe:block:feat-mid -->\n\n"
                "<!-- markframe:block:extras -->\n",
                encoding="utf-8",
            )

            out_dir = tmp_path / "assets"
            out_dir.mkdir()
            # Unmanaged logo survives --clean; stale managed body/block SVGs get pruned.
            (out_dir / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
            for orphan in (
                "stats-stale.svg",
                "section-stale.svg",
                "diagram-stale.svg",
                "callout-stale.svg",
                "feature-stale.svg",
                "card-stale-item.svg",
            ):
                (out_dir / orphan).write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")

            spec = {
                "palette": "github-slate",
                "light_palette": "warm-paper",
                "hero": {
                    "eyebrow": "FULL PAGE",
                    "headline": ["Top and body."],
                    "subtitle": ["Named slots stay in sync."],
                },
                "blocks": {
                    "kpi": {
                        "type": "stats",
                        "items": [
                            {"label": "BLOCKS", "value": "5", "accent": "cyan"},
                            {"label": "DRIFT", "value": "0", "accent": "teal"},
                        ],
                    },
                    "sec-pipe": {
                        "type": "section",
                        "index": "01",
                        "title": "Pipeline Flow",
                        "url": "./docs/ARCH.md#pipeline",
                    },
                    "flow": {
                        "type": "diagram",
                        "nodes": [
                            {"title": "IN", "sub": "spec"},
                            {"title": "OUT", "sub": "readme"},
                        ],
                    },
                    "note-tip": {
                        "type": "callout",
                        "kind": "note",
                        "title": "Read the overview",
                        "lines": "Links inside blocks are verified.",
                        "cta": "TOP ↗",
                        "url": "#overview",
                    },
                    "feat-mid": {
                        "type": "feature",
                        "eyebrow": "MID-PAGE FEATURE",
                        "title": "Named Feature Block",
                        "lead": "Full feature modules also work in mid-README slots.",
                        "lead_emphasis": "Validated and dark/light paired.",
                        "url": "#pipeline",
                        "pillars": [
                            {"label": "01 FAST", "lines": ["Measured bounds."]},
                            {"label": "02 SAFE", "lines": ["GitHub XML check."]},
                        ],
                    },
                    "extras": {
                        "type": "cards",
                        "cards": [
                            {
                                "eyebrow": "DOC",
                                "title": "Architecture",
                                "url": "./docs/ARCH.md",
                                "lines": "Verified relative path inside a cards block.",
                                "footer": "VERIFIED",
                            }
                        ],
                    },
                },
                "attribution": False,
                "divider": True,
            }

            # Before rendering, verify flags missing SVGs, orphans, and unexpanded shorthand blocks.
            pre_drifts = render.verify_from_spec(
                spec, out_dir, update_readme_path=readme, asset_prefix="./assets", check_links=True
            )
            self.assertTrue(any("orphaned SVG" in d for d in pre_drifts))
            self.assertTrue(any("drifted README block" in d for d in pre_drifts))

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
            self.assertFalse((out_dir / "stats-stale.svg").exists())
            self.assertFalse((out_dir / "diagram-stale.svg").exists())
            self.assertTrue((out_dir / "stats-kpi.svg").is_file())
            self.assertTrue((out_dir / "stats-kpi-light.svg").is_file())
            self.assertTrue((out_dir / "feature-feat-mid.svg").is_file())
            self.assertTrue((out_dir / "feature-feat-mid-light.svg").is_file())
            self.assertTrue((out_dir / "card-extras-architecture.svg").is_file())

            first = readme.read_text(encoding="utf-8")
            self.assertIn("<!-- markframe:block:kpi:start -->", first)
            self.assertIn("<!-- markframe:block:kpi:end -->", first)
            self.assertIn("<!-- markframe:block:feat-mid:start -->", first)
            self.assertIn("./assets/feature-feat-mid-light.svg", first)
            self.assertIn("./assets/stats-kpi-light.svg", first)
            self.assertIn("`<!-- markframe:block:not-real -->`", first)
            self.assertIn("<!-- markframe:block:also-ignored -->", first)

            # Second run is byte-for-byte idempotent and passes --verify --check-links.
            render.build_from_spec(
                spec,
                out_dir,
                update_readme_path=readme,
                asset_prefix="./assets",
                check=True,
                clean=True,
                check_links=True,
            )
            self.assertEqual(first, readme.read_text(encoding="utf-8"))
            self.assertEqual(
                render.verify_from_spec(
                    spec, out_dir, update_readme_path=readme, asset_prefix="./assets", check_links=True
                ),
                [],
            )

            # Mutating one mid-README block is caught by --verify.
            readme.write_text(first.replace("diagram-flow.svg", "diagram-tampered.svg"), encoding="utf-8")
            tampered_drifts = render.verify_from_spec(
                spec, out_dir, update_readme_path=readme, asset_prefix="./assets"
            )
            self.assertTrue(any("drifted README block" in d for d in tampered_drifts))

            # Broken link inside a named block fails validate_links.
            bad_link_spec = json.loads(json.dumps(spec))
            bad_link_spec["blocks"]["note-tip"]["url"] = "#does-not-exist"
            link_errs = render.validate_links(bad_link_spec, tmp_path, readme_text=first)
            self.assertEqual(len(link_errs), 1)
            self.assertIn("blocks.note-tip.url", link_errs[0])

            # Blocks-only spec does not prepend an empty top marker block.
            blocks_only_md = tmp_path / "BLOCKS_ONLY.md"
            blocks_only_md.write_text("# Doc\n\n<!-- markframe:block:sec-only -->\n", encoding="utf-8")
            blocks_only_spec = {
                "palette": "spectral-navy",
                "blocks": {"sec-only": {"type": "section", "title": "Mid Section"}},
                "attribution": False,
                "divider": False,
            }
            render.build_from_spec(
                blocks_only_spec,
                tmp_path / "only-assets",
                update_readme_path=blocks_only_md,
                asset_prefix="./only-assets",
                check=True,
            )
            only_text = blocks_only_md.read_text(encoding="utf-8")
            self.assertNotIn(render.README_START_MARKER, only_text)
            self.assertIn("<!-- markframe:block:sec-only:start -->", only_text)

        # CommonMark §4.5 backtick fence & §6.1 multi-backtick code span edge cases (B2).
        cm_fence_inline = render.splice_named_blocks(
            "```<!-- markframe:block:doc -->```\n\n<!-- markframe:block:real -->\n",
            {"real": "<p>REAL</p>"},
        )
        self.assertIn("```<!-- markframe:block:doc -->```", cm_fence_inline)
        self.assertIn("<!-- markframe:block:real:start -->\n<p>REAL</p>\n<!-- markframe:block:real:end -->", cm_fence_inline)

        cm_fence_inner = render.splice_named_blocks(
            "```inline ` code``` then <!-- markframe:block:real -->\n",
            {"real": "<p>REAL</p>"},
        )
        self.assertIn("<!-- markframe:block:real:start -->\n<p>REAL</p>\n<!-- markframe:block:real:end -->", cm_fence_inner)

        cm_code_nested = render.splice_named_blocks(
            "Example: `wrap ```md <!-- markframe:block:kpi -->` here.\n",
            {"kpi": "<p>KPI</p>"},
        )
        self.assertEqual(cm_code_nested, "Example: `wrap ```md <!-- markframe:block:kpi -->` here.\n")

        cm_double_tick = render.splice_named_blocks(
            "See ``a ```b`` then <!-- markframe:block:kpi --> and `done`.\n",
            {"kpi": "<p>KPI</p>"},
        )
        self.assertIn("<!-- markframe:block:kpi:start -->\n<p>KPI</p>\n<!-- markframe:block:kpi:end -->", cm_double_tick)

        cm_unmatched_ticks = render.splice_named_blocks(
            "Literal ``` here, then <!-- markframe:block:kpi --> and `done`.\n",
            {"kpi": "<p>KPI</p>"},
        )
        self.assertIn("<!-- markframe:block:kpi:start -->\n<p>KPI</p>\n<!-- markframe:block:kpi:end -->", cm_unmatched_ticks)

        # CommonMark §4.4 indented code blocks (4 spaces or tab) must not be spliced.
        cm_indented = render.splice_named_blocks(
            "Example:\n\n    <!-- markframe:block:kpi -->\n\n\t<!-- markframe:block:kpi -->\n\n<!-- markframe:block:kpi -->\n",
            {"kpi": "<p>KPI</p>"},
        )
        self.assertIn("\n    <!-- markframe:block:kpi -->\n", cm_indented)
        self.assertIn("\n\t<!-- markframe:block:kpi -->\n", cm_indented)
        self.assertEqual(cm_indented.count("<!-- markframe:block:kpi:start -->"), 1)

        # Top-level markers inside code fences or inline backticks must be ignored.
        top_in_fence = "```markdown\n<!-- markframe:start -->\n<!-- markframe:end -->\n```\n\n## Body\n"
        spliced_top = render.splice_readme_markers(top_in_fence, "<p>HERO</p>\n")
        self.assertTrue(spliced_top.startswith("<!-- markframe:start -->\n<p>HERO</p>\n<!-- markframe:end -->\n\n```markdown"))

        blocks_only_mentioning_top = (
            "Use `<!-- markframe:start -->` for headers.\n\n<!-- markframe:block:kpi -->\n"
        )
        spliced_blocks_only = render._apply_readme_updates(
            blocks_only_mentioning_top, "", {"kpi": "<p>KPI</p>"}
        )
        self.assertNotIn("<!-- markframe:end -->", spliced_blocks_only)
        self.assertIn("`<!-- markframe:start -->`", spliced_blocks_only)
        self.assertIn("<!-- markframe:block:kpi:start -->\n<p>KPI</p>\n<!-- markframe:block:kpi:end -->", spliced_blocks_only)

        # Malformed/unknown/unbalanced block markers must raise clearly.
        for bad_md in (
            "<!-- markframe:block:unknown -->",
            "<!-- markframe:block:kpi:start -->\nno end",
            "<!-- markframe:block:kpi:end -->",
            "<!-- markframe:block:kpi:start -->\n<!-- markframe:block:kpi:start -->\n<!-- markframe:block:kpi:end -->",
            "<!-- markframe:block:INVALID_ID -->",
            "<!-- markframe:block:double--dash -->",
        ):
            with self.assertRaises(ValueError):
                render.splice_named_blocks(bad_md, {"kpi": "<p>ok</p>"})

    def test_component_registry_and_cli_list_components(self) -> None:
        comps = render.list_components()
        names = {c.name for c in comps}
        for expected in ("hero", "nav", "stats", "section", "diagram", "callout", "table", "code", "feature", "cards"):
            self.assertIn(expected, names)
        for comp in comps:
            self.assertIn("native", comp.variants, f"{comp.name} must support 'native' variant")
            self.assertIn(comp.default_variant, comp.variants)

        res = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "render.py"), "--list-components"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("table (default: booktabs) -- variants: booktabs, spec, matrix, native", res.stdout)
        self.assertIn("code (default: listing) -- variants: listing, terminal, diff, split, native", res.stdout)
        self.assertIn("diagram (default: boxed) -- variants: schematic, layers, boxed, auto, native", res.stdout)
        self.assertIn("callout (default: boxed) -- variants: rule, monograph, notice, boxed, native", res.stdout)
        self.assertIn(
            "section (default: boxed) -- variants: monograph, ledger, strip, split, kicker, inline, boxed, native",
            res.stdout,
        )
        self.assertIn("stats (default: boxed) -- variants: monograph, ticker, tiles, boxed, native", res.stdout)

    def test_table_all_variants_dark_and_light(self) -> None:
        base_table_rows = [
            {
                "highlight": True,
                "cells": [
                    {"text": "markframe", "sub": "Local SVG & GFM"},
                    "Self-hosted",
                    {"text": "0 ms", "accent": "teal", "bar": 0.04, "bar_accent": "teal"},
                    {"text": "VERIFIED", "accent": "teal", "badge": True},
                ],
            },
            [
                {"text": "native GFM", "sub": "Built-in Markdown", "url": "https://example.com/gfm"},
                "Built-in",
                {"text": "0 ms", "accent": "teal", "bar": 0.04},
                {"text": "baseline", "accent": "amber", "dot": True},
            ],
            {
                "summary": True,
                "cells": [
                    "External <widget> & A|B",
                    "3rd-party",
                    {"text": "480 ms", "accent": "coral", "bar": 1.0, "bar_accent": "coral"},
                    {"text": "slow", "accent": "coral"},
                ],
            },
        ]
        base_cols = [
            {"label": "Engine", "style": "mono"},
            {"label": "Host", "style": "dim"},
            {"label": "Cold P95", "align": "right", "style": "mono"},
            {"label": "Status", "align": "right", "style": "status"},
        ]

        for variant in ("booktabs", "spec", "matrix"):
            spec = {
                "palette": "spectral-navy",
                "light_palette": "warm-paper",
                "table": {
                    "variant": variant,
                    "caption": f"TABLE -- {variant.upper()} VARIANT",
                    "copy_fallback": True,
                    "groups": [{"label": "BENCHMARK", "start": 2, "end": 3}] if variant == "matrix" else None,
                    "columns": base_cols,
                    "rows": base_table_rows,
                },
                "attribution": False,
            }
            if spec["table"]["groups"] is None:
                del spec["table"]["groups"]

            with tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp) / "assets"
                readme = Path(tmp) / "README.md"
                written = render.build_from_spec(spec, out_dir, readme_path=readme, check=True)
                self.assertEqual({p.name for p in written}, {"table.svg", "table-light.svg"})
                dark_svg = (out_dir / "table.svg").read_text(encoding="utf-8")
                light_svg = (out_dir / "table-light.svg").read_text(encoding="utf-8")
                self.assertIn('width="860"', dark_svg)
                self.assertIn("&lt;widget&gt; &amp; A|B", dark_svg)
                # Default fail-safe canvas surface paints palette bg so mismatched host themes stay legible.
                self.assertIn('fill="#070d1d"', dark_svg)
                self.assertIn('fill="#faf8f5"', light_svg)
                self.assertIn("#18181b", light_svg)
                readme_text = readme.read_text(encoding="utf-8")
                self.assertIn('media="(prefers-color-scheme: dark)"', readme_text)
                self.assertIn("table-light.svg", readme_text)
                self.assertIn("<details>", readme_text)
                self.assertIn("<summary>Copy as Markdown</summary>", readme_text)
                self.assertIn("`External <widget> & A\\|B`", readme_text)
                self.assertIn("[native GFM](https://example.com/gfm)", readme_text)

        # Native table emits ZERO SVGs, encodes pipes/URLs safely, and links caption when table.url is set.
        native_spec = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "table": {
                "variant": "native",
                "url": "https://example.com/bench",
                "caption": "Native GFM <table\ncaption>",
                "columns": base_cols,
                "rows": [
                    *base_table_rows,
                    [
                        {"text": "a\\|b `tick`", "url": "https://example.com/a|b) [evil](https://evil.test"},
                        "Built-in",
                        "1 ms",
                        "a\\|b plain",
                    ],
                    [
                        "grep a|b `q`",
                        "a\\|b",
                        "2 ms",
                        "ok",
                    ],
                ],
            },
            "attribution": False,
        }
        svgs, md = render.render_bundle(native_spec, check=True)
        self.assertEqual(svgs, {})
        self.assertIn("| Engine | Host | Cold P95 | Status |", md)
        self.assertIn("| :--- | :--- | ---: | ---: |", md)
        # Inside GFM code spans, pipes use \\| (never literal &#124;); outside code spans, \\| uses &#92;&#124;.
        self.assertIn("`External <widget> & A\\|B`", md)
        self.assertNotIn("A&#124;B", md)
        self.assertIn("`` grep a\\|b `q` ``", md)
        self.assertIn("`a\\\\|b`", md)
        self.assertIn("a&#92;&#124;b plain", md)
        self.assertIn("https://example.com/a%7Cb%29%20[evil]%28https://evil.test", md)
        self.assertNotIn(") [evil](", md)
        self.assertIn("<sub>[Native GFM &lt;table caption&gt;](https://example.com/bench)</sub>", md)
        # Preview renders code-span pipes cleanly without decoding literal &#124; inside user code spans.
        preview_tbl_html = render._render_preview_native_md(md)
        self.assertIn("<code>External &lt;widget&gt; &amp; A|B</code>", preview_tbl_html)
        self.assertIn("<code>grep a|b `q`</code>", preview_tbl_html)
        self.assertIn("<code>a\\|b</code>", preview_tbl_html)
        self.assertIn("a\\|b plain", preview_tbl_html)
        self.assertIn("<sub><a href=\"https://example.com/bench\">Native GFM &lt;table caption&gt;</a></sub>", preview_tbl_html)
        self.assertNotIn("&amp;lt;table", preview_tbl_html)
        literal_ent_tbl = render._render_preview_native_md("| C | D |\n|---|---|\n| `a&#124;b` | x |")
        self.assertIn("<code>a&amp;#124;b</code>", literal_ent_tbl)

        # Auto-allocated columns with IEEE-754 float boundary (40 * 0.62 * 12.5) must not self-reject (B3),
        # and explicit variant=None must resolve to default 'booktabs' consistently (M4).
        tight_spec = {
            "palette": "spectral-navy",
            "table": {
                "variant": None,
                "columns": [
                    {"label": "A", "style": "mono", "align": "right"},
                    {"label": "B", "style": "mono", "align": "left"},
                ],
                "rows": [["a" * 40, "b" * 63]],
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(tight_spec), [])
        t_svgs, _ = render.render_bundle(tight_spec, check=True)
        self.assertIn("table.svg", t_svgs)

    def test_table_layout_validation_and_links(self) -> None:
        bad_cases: list[tuple[dict[str, object], str]] = [
            ({"table": {"variant": "bogus", "columns": ["A", "B"], "rows": [["1", "2"]]}}, "table.variant"),
            ({"table": {"columns": ["ONLY_ONE"], "rows": [["1"]]}}, "2 to 6 columns"),
            ({"table": {"columns": ["A", "B", "C", "D", "E", "F", "G"], "rows": [["1"] * 7]}}, "2 to 6 columns"),
            ({"table": {"columns": ["A", "B"], "rows": []}}, "1 to 20 rows"),
            ({"table": {"columns": ["A", "B"], "rows": [["1", "2"]] * 21}}, "1 to 20 rows"),
            ({"table": {"columns": ["A", "B"], "rows": [["1"]]}}, "expected 2"),
            ({"table": {"columns": [{"label": "A", "align": "justify"}, "B"], "rows": [["1", "2"]]}}, "columns[0].align"),
            ({"table": {"columns": [{"label": "A", "style": "neon"}, "B"], "rows": [["1", "2"]]}}, "columns[0].style"),
            ({"table": {"columns": [{"label": "A", "width": 20}, "B"], "rows": [["1", "2"]]}}, "between 40 and 780"),
            ({"table": {"columns": [{"label": "A", "width": 40}, "B"], "rows": [["Wide Cell Text", "2"]]}}, "narrower than content"),
            ({"table": {"columns": [{"label": "A", "width": 500}, {"label": "B", "width": 500}], "rows": [["1", "2"]]}}, "overflow 820px"),
            ({"table": {"columns": ["A", "B"], "rows": [["1", {"text": "2", "bar": 1.5}]]}}, "finite number between 0.0 and 1.0"),
            ({"table": {"columns": ["A", "B"], "rows": [["1", {"text": "2", "bar": float("nan")}]]}}, "finite number between 0.0 and 1.0"),
            ({"table": {"columns": ["A", "B"], "rows": [["1", {"text": "2", "bar": True}]]}}, "finite number between 0.0 and 1.0"),
            ({"table": {"columns": ["A", "B"], "rows": [["1", "2"]], "groups": [{"label": "X", "start": 0, "end": 5}]}}, "out of column range"),
            (
                {
                    "table": {
                        "columns": ["A", "B", "C"],
                        "rows": [["1", "2", "3"]],
                        "groups": [{"label": "G1", "start": 0, "end": 1}, {"label": "G2", "start": 1, "end": 2}],
                    }
                },
                "overlaps an earlier column group",
            ),
            (
                {
                    "table": {
                        "columns": [{"label": "A", "width": 60}, "B"],
                        "rows": [["1", "2"]],
                        "groups": [{"label": "OVERFLOWING SPANNER LABEL", "start": 0, "end": 0}],
                    }
                },
                "overflows spanner",
            ),
            ({"table": {"columns": ["A", "B"], "rows": [["X" * 80, "Y" * 80]]}}, "overflow 820px"),
            ({"table": {"columns": ["A", "B"], "rows": [["1", "2"]], "caption": "C" * 160}}, "table.caption overflows"),
            ({"table": {"url": "javascript:alert(1)", "columns": ["A", "B"], "rows": [["1", "2"]]}}, "table.url uses disallowed"),
            ({"table": {"alt": 123, "columns": ["A", "B"], "rows": [["1", "2"]]}}, "table.alt must be a string"),
            (
                {
                    "table": {
                        "columns": ["A", "B"],
                        "rows": [[{"text": "bad", "url": "javascript:alert(2)"}, "ok"]],
                    }
                },
                "table.rows[0][0].url uses disallowed",
            ),
            ({"nav_variant": "bogus"}, "nav_variant 'bogus' invalid"),
            (
                {"blocks": {"t1": {"type": "table", "columns": ["A"], "rows": [["1"]]}}},
                "blocks.t1.columns must have 2 to 6 columns",
            ),
        ]
        for idx, (spec, needle) in enumerate(bad_cases):
            errs = "\n".join(render.validate_layout(spec))
            self.assertIn(needle, errs, f"bad_cases[{idx}] expected {needle!r}, got {errs!r}")

        # Non-string alt / non-list columns do not crash derive_table_alt.
        self.assertEqual(render.derive_table_alt({"alt": 123, "columns": 456}), "Table")

        # Relative links inside top-level and block table cells are validated by validate_links.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec_links = {
                "table": {
                    "variant": "native",
                    "columns": ["Item", "Target"],
                    "rows": [[{"text": "Missing", "url": "./does-not-exist.md"}, {"text": "Bad", "url": "#missing"}]],
                },
                "blocks": {
                    "bt": {
                        "type": "table",
                        "variant": "booktabs",
                        "columns": ["Item", "Target"],
                        "rows": [[{"text": "Missing2", "url": "./nope.md"}, "ok"]],
                    }
                },
            }
            lerrs = render.validate_links(spec_links, root, readme_text="# Real\n")
            self.assertEqual(len(lerrs), 3, lerrs)

    def test_universal_native_variant_zero_svgs_clean_and_preview(self) -> None:
        all_native_spec = {
            "palette": "spectral-navy",
            "nav_variant": "native",
            "cards_variant": "native",
            "hero": {
                "variant": "native",
                "wordmark": "MARKFRAME",
                "eyebrow": "NATIVE MODE",
                "headline": ["Pure Markdown when you want it."],
                "subtitle": ["Zero SVGs generated when every component uses native."],
                "chips": [{"label": "Zero SVG"}, {"label": "has `tick`"}],
            },
            "nav": [
                {"label": "Overview", "url": "#overview"},
                {"label": "Table", "url": "#table-sec"},
            ],
            "stats": {
                "variant": "native",
                "eyebrow": "SNAPSHOT",
                "items": [
                    {"label": "SVGS", "value": "0", "detail": "pure GFM"},
                    {"label": "DEPS", "value": "0", "detail": "stdlib"},
                ],
            },
            "feature": {
                "variant": "native",
                "title": "Native Feature",
                "lead": "Clean bullet list.",
                "pillars": [{"label": "01 FAST", "lines": ["No SVG build needed."]}],
            },
            "diagram": {
                "variant": "native",
                "title": "FLOW",
                "nodes": [
                    {"title": "SPEC\rclick N0 https://evil.test", "sub": "json", "arrow_label": "PARSE\rX"},
                    {"title": "GFM", "sub": "native"},
                ],
                "status": "mode: mermaid",
            },
            "callout": {
                "variant": "native",
                "kind": "tip",
                "title": "Native GitHub alert",
                "lines": "Renders as a native GFM > [!TIP] block.",
                "cta": "Overview",
                "url": "#overview",
            },
            "table": {
                "variant": "native",
                "columns": ["Component", "Mode"],
                "rows": [["table", "native"]],
            },
            "sections": [{"variant": "native", "index": "01", "title": "Overview", "meta": "PURE MD"}],
            "cards": [{"title": "Docs", "url": "#overview", "lines": ["Clean bullet link."]}],
            "blocks": {
                "b-stats": {"type": "stats", "variant": "native", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]},
                "b-sec": {"type": "section", "variant": "native", "title": "Table Sec"},
                "b-diag": {"type": "diagram", "variant": "native", "nodes": [{"title": "IN"}, {"title": "OUT"}]},
                "b-call": {"type": "callout", "variant": "native", "kind": "warning", "title": "Watch out", "lines": "Body."},
                "b-tbl": {"type": "table", "variant": "native", "columns": ["K", "V"], "rows": [["x", "1"]]},
                "b-feat": {"type": "feature", "variant": "native", "title": "Feat", "pillars": [{"label": "P1", "lines": ["One."]}]},
                "b-cards": {"type": "cards", "variant": "native", "cards": [{"title": "Item", "lines": ["Desc."]}]},
            },
            "attribution": False,
        }
        svgs, readme_block = render.render_bundle(all_native_spec, check=True)
        self.assertEqual(svgs, {})
        self.assertIn("# MARKFRAME", readme_block)
        # B2: native nav uses <div align="center"> with blank lines so CommonMark parses links.
        self.assertIn('<div align="center">\n\n[Overview](#overview) · [Table](#table-sec)\n\n</div>', readme_block)
        self.assertNotIn('<p align="center">\n  [Overview]', readme_block)
        self.assertIn("`` has `tick` ``", readme_block)
        # M2: bare \r in diagram labels must be collapsed so it cannot inject Mermaid statements.
        self.assertIn("```mermaid", readme_block)
        self.assertNotIn("\r", readme_block)
        self.assertNotIn("\nclick N0", readme_block)
        self.assertIn("> [!TIP]", readme_block)
        self.assertIn("## 01 · Overview", readme_block)
        self.assertIn("| Component | Mode |", readme_block)

        # Verify all 7 native block types render cleanly via render_block_snippets.
        snippets = render.render_block_snippets(all_native_spec)
        self.assertEqual(set(snippets.keys()), {"b-stats", "b-sec", "b-diag", "b-call", "b-tbl", "b-feat", "b-cards"})
        self.assertIn("| A | B |", snippets["b-stats"])
        self.assertIn("## Table Sec", snippets["b-sec"])
        self.assertIn("```mermaid", snippets["b-diag"])
        self.assertIn("> [!WARNING]", snippets["b-call"])
        self.assertIn("| K | V |", snippets["b-tbl"])
        self.assertIn("### Feat", snippets["b-feat"])
        self.assertIn("- **Item** — Desc.", snippets["b-cards"])

        # Switching blocks from SVG to native: verify_from_spec flags stale SVG, --clean prunes it.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "assets"
            out_dir.mkdir()
            stale = out_dir / "table-b-tbl.svg"
            stale.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
            md_path = tmp_path / "README.md"
            md_path.write_text(
                "\n\n".join(f"<!-- markframe:block:{bid} -->" for bid in snippets) + "\n",
                encoding="utf-8",
            )
            pre = render.verify_from_spec(all_native_spec, out_dir, update_readme_path=md_path)
            self.assertTrue(any("orphaned SVG" in d for d in pre))
            render.build_from_spec(
                all_native_spec,
                out_dir,
                update_readme_path=md_path,
                check=True,
                clean=True,
            )
            self.assertFalse(stale.exists())
            self.assertEqual(render.verify_from_spec(all_native_spec, out_dir, update_readme_path=md_path), [])
            final_md = md_path.read_text(encoding="utf-8")
            self.assertIn("| K | V |", final_md)
            self.assertIn("> [!WARNING]", final_md)

            # Preview safely escapes XSS, handles ** in URLs, multi-backtick spans, and blocks token expansion DoS.
            xss_native = tmp_path / "xss_native.json"
            xss_native.write_text(
                json.dumps(
                    {
                        "palette": "spectral-navy",
                        "table": {
                            "variant": "native",
                            "columns": ["Col", "Link"],
                            "rows": [["<script>alert(1)</script>", {"text": "click", "url": "javascript:alert(2)"}]],
                        },
                        "callout": {
                            "variant": "native",
                            "kind": "tip",
                            "title": "<img src=x onerror=alert(3)>",
                            "lines": "Safe native alert.",
                        },
                    }
                ),
                encoding="utf-8",
            )
            p_html, p_svgs = render.build_preview_html(xss_native, standalone=True)
            self.assertEqual(p_svgs, {})
            self.assertNotIn("<script>alert(1)</script>", p_html)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", p_html)
            self.assertNotIn("<img src=x", p_html)
            self.assertIn("&lt;img src=x onerror=alert(3)&gt;", p_html)
            self.assertNotIn('href="javascript:', p_html)
            self.assertIn("mf-alert-tip", p_html)

            # M3 preview inline renderer hardening checks (ReDoS, bold-around-links, sentinel collision, multi-backtick).
            bold_url = render._render_preview_inline_md("[x](https://a.com/**foo**) **bold**")
            self.assertEqual(bold_url, '<a href="https://a.com/**foo**">x</a> <strong>bold</strong>')
            bold_link = render._render_preview_inline_md("**[Docs](https://a.com/**x**)**")
            self.assertEqual(bold_link, '<strong><a href="https://a.com/**x**">Docs</a></strong>')
            cards_prev = render._render_preview_native_md(
                render.render_cards_native([{"title": "Docs", "url": "#overview", "lines": ["Clean bullet link."]}])
            )
            self.assertIn('<strong><a href="#overview">Docs</a></strong>', cards_prev)
            self.assertNotIn("**<a", cards_prev)
            callout_prev = render._render_preview_native_md(
                render.render_callout_native({"kind": "tip", "title": "Read docs", "url": "#overview", "lines": "Body."})
            )
            self.assertIn('<strong><a href="#overview">Read docs</a></strong>', callout_prev)
            sentinel_safe = render._render_preview_inline_md("\x00MFLINK0\x00 **[Docs](#x)**")
            self.assertEqual(sentinel_safe, '\x00MFLINK0\x00 <strong><a href="#x">Docs</a></strong>')
            t0 = time.monotonic()
            redos_out = render._render_preview_bold_and_links("[" + "\\" * 200 + "x")
            self.assertLess(time.monotonic() - t0, 0.5)
            self.assertEqual(redos_out, "[" + "\\" * 200 + "x")
            dos_guard = render._render_preview_inline_md("`\x00CODE1\x00\x00CODE1\x00` `x`")
            self.assertEqual(dos_guard, "<code>\x00CODE1\x00\x00CODE1\x00</code> <code>x</code>")
            multi_tick = render._render_preview_inline_md("``double ` backtick``")
            self.assertEqual(multi_tick, "<code>double ` backtick</code>")

    def test_code_all_variants_dark_and_light(self) -> None:
        # 1. Listing variant (dark + light, default canvas surface, 3-digit line numbers, margin notes, copy_fallback + 4-backtick fence)
        listing_spec = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "code": {
                "variant": None,  # resolves to default 'listing'
                "title": "markframe/demo.py",
                "lang": "python",
                "start_line": 99,
                "caption": "LISTING 1 -- XML <safe> & DYNAMIC FENCE",
                "copy_fallback": True,
                "lines": [
                    "def emit(x: int) -> str:",
                    {"text": '    return "```" + str(x)  # <tag>', "highlight": True, "accent": "cyan", "note": "← embedded fence"},
                    "    # trailing comment",
                ],
            },
            "attribution": False,
        }
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "assets"
            readme = Path(tmp) / "README.md"
            written = render.build_from_spec(listing_spec, out_dir, readme_path=readme, check=True)
            self.assertEqual({p.name for p in written}, {"code.svg", "code-light.svg"})
            dark_svg = (out_dir / "code.svg").read_text(encoding="utf-8")
            light_svg = (out_dir / "code-light.svg").read_text(encoding="utf-8")
            self.assertIn('width="860"', dark_svg)
            self.assertIn("&lt;tag&gt;", dark_svg)
            self.assertIn(">99<", dark_svg)
            self.assertIn(">100<", dark_svg)
            self.assertIn("← embedded fence", dark_svg)
            # Default fail-safe canvas surface paints palette bg on dark and light SVGs.
            self.assertIn('fill="#070d1d"', dark_svg)
            self.assertIn('fill="#faf8f5"', light_svg)
            self.assertIn("#18181b", light_svg)
            md_text = readme.read_text(encoding="utf-8")
            self.assertIn("code-light.svg", md_text)
            self.assertIn("<summary>Copy code</summary>", md_text)
            # Embedded triple backtick must bump fence to 4 backticks per CommonMark §4.5.
            self.assertIn("````python\n", md_text)
            self.assertIn("\n````\n", md_text)

        # 2. Terminal variant: copy_fallback emits ONLY runnable commands (no $ prompt or stdout).
        term_spec = {
            "palette": "github-slate",
            "light_palette": "warm-paper",
            "code": {
                "variant": "terminal",
                "title": "bash · gate",
                "status": "EXIT 0",
                "status_accent": "teal",
                "copy_fallback": True,
                "entries": [
                    {"kind": "cmd", "text": "make check", "note": "run gate"},
                    {"kind": "out", "marker": "✓", "accent": "teal", "text": "31 tests ok", "right": "0.8s"},
                    {"kind": "sep"},
                    {"kind": "cmd", "text": "python3 scripts/render.py --list-components"},
                    "plain stdout line",
                ],
            },
            "attribution": False,
        }
        t_svgs, t_md = render.render_bundle(term_spec, check=True)
        self.assertEqual(set(t_svgs.keys()), {"code.svg", "code-light.svg"})
        self.assertIn("EXIT 0", t_svgs["code.svg"])
        self.assertIn("<summary>Copy runnable commands</summary>", t_md)
        self.assertIn("```bash\nmake check\npython3 scripts/render.py --list-components\n```", t_md)
        self.assertNotIn("31 tests ok", t_md)

        # 3. Diff variant (+N/-M header ledger, dual line numbers, copy_fallback emits ```diff).
        diff_spec = {
            "palette": "spectral-navy",
            "code": {
                "variant": "diff",
                "title": "spec.json",
                "lang": "json",
                "hunk": "@@ -10,3 +10,4 @@",
                "old_start": 10,
                "new_start": 10,
                "copy_fallback": True,
                "lines": [
                    ' "a": 1,',
                    {"op": "-", "text": ' "old": true,', "note": "removed"},
                    {"op": "+", "text": ' "new": false,', "note": "added"},
                    '+ "extra": "ok"',
                ],
            },
            "attribution": False,
        }
        d_svgs, d_md = render.render_bundle(diff_spec, check=True)
        self.assertIn("code.svg", d_svgs)
        self.assertIn(">+2<", d_svgs["code.svg"])
        self.assertIn(">-1<", d_svgs["code.svg"])
        self.assertIn("```diff\n", d_md)
        self.assertIn('- "old": true,', d_md)
        self.assertIn('+ "new": false,', d_md)

        # 4. Split variant (2-column \cmidrule spanners + native fallback with two titled fences).
        split_spec = {
            "palette": "spectral-navy",
            "code": {
                "variant": "split",
                "copy_fallback": True,
                "caption": "COMPARE -- GO VS YAML",
                "left": {"label": "Go", "lang": "go", "code": "func main() {\n    // hi\n}"},
                "right": {"label": "YAML", "lang": "yaml", "accent": "teal", "lines": ["mode: native", {"text": "deps: 0", "highlight": True}]},
            },
            "attribution": False,
        }
        s_svgs, s_md = render.render_bundle(split_spec, check=True)
        self.assertIn("code.svg", s_svgs)
        self.assertIn(">GO<", s_svgs["code.svg"])
        self.assertIn(">YAML<", s_svgs["code.svg"])
        self.assertIn("**Go**\n\n```go\n", s_md)
        self.assertIn("**YAML**\n\n```yaml\n", s_md)

        # 5. Native variant across all 4 data shapes emits ZERO SVGs and links caption safely.
        for shape_name, code_obj, needle in (
            (
                "listing",
                {"variant": "native", "lang": "sql", "code": "SELECT 1 -- ok", "caption": "SQL <q>", "url": "https://example.com/q"},
                "```sql\nSELECT 1 -- ok\n```\n\n<sub>[SQL &lt;q&gt;](https://example.com/q)</sub>",
            ),
            (
                "terminal",
                {"variant": "native", "entries": [{"kind": "cmd", "text": "make check"}, {"kind": "out", "marker": "✓", "text": "ok"}]},
                "```bash\n$ make check\n✓ ok\n```",
            ),
            (
                "diff",
                {"variant": "native", "lines": [{"op": "-", "text": "a"}, {"op": "+", "text": "b"}]},
                "```diff\n-a\n+b\n```",
            ),
            (
                "split",
                {"variant": "native", "left": {"label": "L", "lang": "toml", "code": "k = 1"}, "right": {"label": "R", "lang": "text", "code": "ok"}},
                "**L**\n\n```toml\nk = 1\n```\n\n**R**\n\n```text\nok\n```",
            ),
        ):
            n_svgs, n_md = render.render_bundle({"code": code_obj, "attribution": False}, check=True)
            self.assertEqual(n_svgs, {}, f"native {shape_name} emitted SVGs")
            self.assertIn(needle, n_md)

        # Multi-language tokenizer & strict O(N) ReDoS guard (B5: repeated escaped quotes on Python & JSON).
        evil_line = '"' + '\\"' * 5000
        for lg in ("python", "json"):
            t0 = time.monotonic()
            adv_svg = render.render_code(
                {"variant": "listing", "lang": lg, "lines": [evil_line]},
                render.PALETTES["spectral-navy"],
            )
            self.assertLess(time.monotonic() - t0, 0.25, f"{lg} tokenizer exceeded linear budget")
            self.assertIn("<svg", adv_svg)
        for lg, sample in (
            ("toml", "[pkg]\nname = \"x\" # c"),
            ("sql", "SELECT id FROM users -- c"),
            ("rust", "pub fn run<'a, 'b>(c: char) -> bool { c == 'x' } // c"),
            ("bash", "echo \"ok\" && make --check ./spec.json"),
        ):
            svg = render.render_code({"variant": "listing", "lang": lg, "code": sample}, render.PALETTES["spectral-navy"])
            render.validate_svg(svg, f"code-{lg}.svg")
            self.assertIn("<tspan", svg)

        # Singular '1 line' default meta & split left.accent honored (Minors 2 & 4).
        one_line_svg = render.render_code({"variant": "listing", "lang": "py", "lines": ["x = 1"]}, render.PALETTES["spectral-navy"])
        self.assertIn(">PY · 1 LINE<", one_line_svg)
        split_acc_svg = render.render_code(
            {
                "variant": "split",
                "left": {"label": "L", "accent": "amber", "lines": ["a"]},
                "right": {"label": "R", "accent": "teal", "lines": ["b"]},
            },
            render.PALETTES["spectral-navy"],
        )
        self.assertIn(f'fill="{render.PALETTES["spectral-navy"]["amber"]}"', split_acc_svg)

        # B1: copy_fallback dispatches strictly on explicit variant even with stale sibling keys or extends override.
        for b1_spec, expected_md, forbidden_md in (
            (
                {"code": {"variant": "listing", "copy_fallback": True, "lines": [{"op": "BOGUS", "text": "x = 1"}]}, "attribution": False},
                "```\nx = 1\n```",
                "BOGUS",
            ),
            (
                {
                    "code": {
                        "variant": "listing",
                        "copy_fallback": True,
                        "entries": [{"kind": "cmd", "text": "wrong"}],
                        "lines": ["right = 1"],
                    },
                    "attribution": False,
                },
                "```\nright = 1\n```",
                "wrong",
            ),
            (
                {"code": {"variant": "diff", "copy_fallback": True, "left": {}, "lines": ["+x"]}, "attribution": False},
                "```diff\n+x\n```",
                "**",
            ),
        ):
            self.assertEqual(render.validate_layout(b1_spec), [])
            _, b1_md = render.render_bundle(b1_spec, check=True)
            self.assertIn(expected_md, b1_md)
            self.assertNotIn(forbidden_md, b1_md)

        # B4: split labels with </details> and <!-- markframe:end --> stay escaped inside <details> and survive splicing.
        b4_spec = {
            "palette": "spectral-navy",
            "code": {
                "variant": "split",
                "copy_fallback": True,
                "left": {"label": "A </details> <img src=x>", "lang": "text", "lines": ["a"]},
                "right": {"label": "B <!-- markframe:end -->", "lang": "text", "lines": ["b"]},
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(b4_spec), [])
        _, b4_md = render.render_bundle(b4_spec, check=True)
        self.assertIn("**A &lt;/details&gt; &lt;img src=x&gt;**", b4_md)
        self.assertIn("**B &lt;!-- markframe:end --&gt;**", b4_md)
        self.assertNotIn("A </details>", b4_md)
        self.assertNotIn("B <!-- markframe:end -->", b4_md)
        spliced_once = render.splice_readme_markers("# Doc\n", b4_md)
        spliced_twice = render.splice_readme_markers(spliced_once, b4_md)
        self.assertEqual(spliced_once, spliced_twice)
        # Preview renders escaped split labels cleanly without raw HTML or &amp;lt; double-escaping.
        prev_split = render._render_preview_native_md(render.render_code_native(b4_spec["code"]))
        self.assertIn("<strong>A &lt;/details&gt; &lt;img src=x&gt;</strong>", prev_split)
        self.assertNotIn("&amp;lt;/details", prev_split)
        self.assertNotIn("<img src=x", prev_split)

        # M2: wide 2-char terminal marker dynamically shifts output text x (zero overlap).
        wide_marker_spec = {
            "code": {
                "variant": "terminal",
                "entries": [{"kind": "out", "marker": "警告", "text": "status line"}],
            }
        }
        self.assertEqual(render.validate_layout(wide_marker_spec), [])
        wm_svg = render.render_code(wide_marker_spec["code"], render.PALETTES["spectral-navy"])
        self.assertNotIn('<text x="30" y="61"', wm_svg)
        self.assertIn('<text x="46" y="61"', wm_svg)

    def test_code_layout_validation_blocks_clean_and_links(self) -> None:
        bad_cases: list[tuple[dict[str, object], str]] = [
            ({"code": {"variant": "bogus", "lines": ["x"]}}, "code.variant 'bogus' invalid"),
            ({"blocks": {"c1": {"type": "code", "variant": "bogus", "lines": ["x"]}}}, "blocks.c1.variant 'bogus' invalid"),
            ({"code": {"url": "javascript:alert(1)", "lines": ["x"]}}, "code.url uses disallowed"),
            ({"code": {"alt": 99, "lines": ["x"]}}, "code.alt must be a string"),
            ({"code": {"copy_fallback": "yes", "lines": ["x"]}}, "code.copy_fallback must be a boolean"),
            ({"code": {"line_numbers": "false", "lines": ["x"]}}, "code.line_numbers must be a boolean"),
            ({"code": {"accent": "neon-pink", "lines": ["x"]}}, "code.accent uses unknown color"),
            ({"code": {"accent": "   ", "lines": ["x"]}}, "code.accent uses unknown color"),
            ({"code": {"accent": " cyan ", "lines": ["x"]}}, "code.accent uses unknown color"),
            ({"code": {"lines": [{"text": "x", "accent": " teal "}]}}, "code.lines[0].accent uses unknown color"),
            ({"code": {"lines": []}}, "1 to 30 valid lines"),
            ({"code": {"lines": ["x"] * 31}}, "1 to 30 valid lines"),
            ({"code": {"lines": ["bad\nline"]}}, "1 to 30 valid lines"),
            ({"code": {"lines": ["bad\x00char"]}}, "1 to 30 valid lines"),
            ({"code": {"lines": ["bad\uffffchar"]}}, "1 to 30 valid lines"),
            ({"code": {"code": "a\x0cb"}}, "1 to 30 valid lines"),
            ({"code": {"title": "bad\x07title", "lines": ["x"]}}, "code.title contains XML-illegal"),
            ({"code": {"caption": "bad\x00cap", "lines": ["x"]}}, "code.caption contains XML-illegal"),
            ({"code": {"lines": [{"text": "ok", "note": "bad\x07note"}]}}, "1 to 30 valid lines"),
            ({"code": {"start_line": 0, "lines": ["x"]}}, "code.start_line must be an integer >= 1"),
            ({"code": {"start_line": True, "lines": ["x"]}}, "code.start_line must be an integer >= 1"),
            ({"code": {"lines": ["x" * 115]}}, "code.lines[0] overflows"),
            (
                {"code": {"lines": [{"text": "x" * 80, "note": "← way too wide margin note for 820px"}]}},
                "code + margin notes overflow 820px",
            ),
            ({"code": {"title": "T" * 120, "meta": "PYTHON", "lines": ["x"]}}, "collides with meta"),
            ({"code": {"meta": "M" * 160, "lines": ["x"]}}, "code.meta overflows"),
            ({"code": {"caption": "C" * 160, "lines": ["x"]}}, "code.caption overflows"),
            ({"code": {"variant": "terminal", "entries": [{"kind": "sep"}]}}, "at least one 'cmd' or 'out'"),
            ({"code": {"variant": "terminal", "entries": [{"kind": "bogus", "text": "x"}]}}, "valid terminal entries"),
            ({"code": {"variant": "terminal", "entries": [{"kind": "cmd", "prompt": ">>>>>", "text": "x"}]}}, "prompt too wide"),
            ({"code": {"variant": "terminal", "entries": [{"kind": "out", "marker": ">>>", "text": "x"}]}}, "marker too wide"),
            ({"code": {"variant": "terminal", "title": "T" * 110, "status": "EXIT 0", "entries": [{"kind": "cmd", "text": "x"}]}}, "collides with status pill"),
            ({"code": {"variant": "terminal", "entries": [{"kind": "cmd", "text": "x" * 115}]}}, "entries[0].text overflows"),
            ({"code": {"variant": "terminal", "entries": [{"kind": "out", "marker": "警告", "text": "x" * 105}]}}, "entries[0].text overflows"),
            ({"code": {"variant": "diff", "lines": [{"op": "!", "text": "x"}]}}, "valid diff lines"),
            ({"code": {"variant": "diff", "old_start": -1, "lines": ["+x"]}}, "old_start must be an integer >= 1"),
            ({"code": {"variant": "diff", "title": "f" * 110, "hunk": "@@ -1 +1 @@", "lines": ["+x"]}}, "collides with +1/-0"),
            ({"code": {"variant": "diff", "lines": ["+" + "x" * 110]}}, "code.lines[0] overflows"),
            ({"code": {"variant": "split", "left": {"label": "L", "lines": ["x"]}}}, "code.right must be an object"),
            ({"code": {"variant": "split", "left": {"label": "L", "lines": ["x"] * 26}, "right": {"label": "R", "lines": ["y"]}}}, "1 to 25 lines"),
            ({"code": {"variant": "split", "left": {"label": "L", "lines": ["x" * 65]}, "right": {"label": "R", "lines": ["y"]}}}, "overflows left pane"),
            ({"blocks": {"c1": {"type": "code", "lines": []}}}, "blocks.c1.lines"),
        ]
        for idx, (spec, needle) in enumerate(bad_cases):
            errs = "\n".join(render.validate_layout(spec))
            self.assertIn(needle, errs, f"code bad_cases[{idx}] expected {needle!r}, got {errs!r}")
        # M3: exact prefix (never duplicated 'code.code.variant').
        self.assertNotIn("code.code.variant", "\n".join(render.validate_layout({"code": {"variant": "bogus", "lines": ["x"]}})))

        # Non-string alt & newline-containing alt handled cleanly by derive_code_alt.
        self.assertEqual(render.derive_code_alt({"alt": 123, "title": "a.py", "lang": "py"}), "a.py (py)")
        self.assertEqual(render.derive_code_alt({"alt": "Line 1\nLine 2"}), "Line 1 Line 2")

        # Named code blocks: splice, verify, --clean orphan pruning, SVG->native transition, and link checks.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "assets"
            out_dir.mkdir()
            (out_dir / "code-stale.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
            md = root / "README.md"
            md.write_text("# Top\n\n<!-- markframe:block:snippet -->\n", encoding="utf-8")

            svg_spec = {
                "palette": "spectral-navy",
                "light_palette": "warm-paper",
                "blocks": {
                    "snippet": {
                        "type": "code",
                        "variant": "listing",
                        "lang": "python",
                        "url": "#top",
                        "lines": ["x = 1"],
                    }
                },
                "attribution": False,
            }
            render.build_from_spec(svg_spec, out_dir, update_readme_path=md, check=True, clean=True, check_links=True)
            self.assertFalse((out_dir / "code-stale.svg").exists())
            self.assertTrue((out_dir / "code-snippet.svg").is_file())
            self.assertTrue((out_dir / "code-snippet-light.svg").is_file())
            self.assertEqual(render.verify_from_spec(svg_spec, out_dir, update_readme_path=md, check_links=True), [])

            # Flip snippet to native: verify flags orphaned SVGs, --clean prunes them.
            native_spec = json.loads(json.dumps(svg_spec))
            native_spec["blocks"]["snippet"]["variant"] = "native"
            pre = render.verify_from_spec(native_spec, out_dir, update_readme_path=md)
            self.assertTrue(any("orphaned SVG" in d for d in pre))
            render.build_from_spec(native_spec, out_dir, update_readme_path=md, check=True, clean=True, check_links=True)
            self.assertFalse((out_dir / "code-snippet.svg").exists())
            self.assertFalse((out_dir / "code-snippet-light.svg").exists())
            self.assertIn("```python\nx = 1\n```", md.read_text(encoding="utf-8"))

            # Broken links in top-level and block code.url fail validate_links.
            bad_links = {
                "code": {"variant": "native", "url": "./nope.py", "lines": ["x = 1"]},
                "blocks": {"c1": {"type": "code", "variant": "native", "url": "#missing", "lines": ["y = 2"]}},
            }
            lerrs = render.validate_links(bad_links, root, readme_text="# Top\n")
            self.assertEqual(len(lerrs), 2, lerrs)

        # Preview dynamic 4-backtick fence must not close early on inner ``` or 4-space indented ```` lines.
        prev_4tick = render._render_preview_native_md("````markdown\n```python\nx = 1\n```\n    ````\nstill inside\n````")
        self.assertEqual(prev_4tick.count("<pre><code>"), 1)
        self.assertIn("still inside", prev_4tick)

    def test_diagram_variants_auto_router_preferences_and_interactive_drawer(self) -> None:
        base_nodes = [
            {"title": "SPEC", "sub1": "spec.json", "sub2": "schema", "accent": "cyan", "arrow_label": "ROUTE"},
            {"title": "ENGINE", "sub1": "SVG / Mermaid", "sub2": "XML safe", "accent": "blue", "highlight": True, "arrow_label": "SPLICE"},
            {"title": "README", "sub": "dark + light", "accent": "teal"},
        ]
        # 1. Schematic variant (auto-routed from 3 linear nodes) + interactive Mermaid drawer.
        schem_spec = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "diagram": {
                "variant": "auto",
                "title": "markframe · pipeline",
                "caption": "FIG 1 -- TRANSPARENT <SCHEMATIC> & DRAWER",
                "status": "gate: verified",
                "interactive": True,
                "nodes": base_nodes,
            },
            "attribution": False,
        }
        s_svgs, s_md = render.render_bundle(schem_spec, check=True)
        self.assertEqual(set(s_svgs.keys()), {"diagram.svg", "diagram-light.svg"})
        self.assertIn('width="860"', s_svgs["diagram.svg"])
        self.assertIn("&lt;SCHEMATIC&gt; &amp; DRAWER", s_svgs["diagram.svg"])
        self.assertIn('fill="#070d1d"', s_svgs["diagram.svg"])
        self.assertIn('fill="#faf8f5"', s_svgs["diagram-light.svg"])
        self.assertIn("#18181b", s_svgs["diagram-light.svg"])
        self.assertIn("<summary>Interactive diagram (Mermaid)</summary>", s_md)
        self.assertIn("```mermaid\nflowchart LR", s_md)
        self.assertIn("N0 -->|ROUTE| N1", s_md)

        # Custom deep-dive mermaid string overrides auto-compiled drawer while keeping compact SVG.
        deep_spec = {
            "palette": "spectral-navy",
            "diagram": {
                "variant": "schematic",
                "title": "Executive Overview",
                "interactive": True,
                "nodes": base_nodes,
                "mermaid": "sequenceDiagram\n  User->>Engine: render\n  Engine-->>User: ```svg```",
            },
            "attribution": False,
        }
        d_svgs, d_md = render.render_bundle(deep_spec, check=True)
        self.assertEqual(set(d_svgs.keys()), {"diagram.svg"})
        self.assertIn("````mermaid\nsequenceDiagram", d_md)

        # 2. Layers variant (auto-routed from layers) + interactive subgraph Mermaid drawer.
        layers_spec = {
            "palette": "github-slate",
            "light_palette": "warm-paper",
            "diagram": {
                "variant": "auto",
                "title": "markframe · stack",
                "caption": "FIG 2 -- STACKED TIERS",
                "interactive": True,
                "layers": [
                    {"label": "SPEC", "sub": "Authoring", "accent": "cyan", "items": ["spec.json", "theme.json"], "tag": "SCHEMA"},
                    {"label": "RENDER", "sub": "Engine", "accent": "teal", "items": ["table", "code", "diagram"], "tag": "0 DEPS"},
                ],
            },
            "attribution": False,
        }
        l_svgs, l_md = render.render_bundle(layers_spec, check=True)
        self.assertEqual(set(l_svgs.keys()), {"diagram.svg", "diagram-light.svg"})
        self.assertIn('width="860"', l_svgs["diagram.svg"])
        self.assertIn(">SCHEMA<", l_svgs["diagram.svg"])
        self.assertIn("flowchart TB", l_md)
        self.assertIn('subgraph L0["SPEC"]', l_md)
        self.assertIn("L0 --> L1", l_md)

        # 3. Backwards compatibility: omitting variant & diagram_preference keeps 'boxed' (860px).
        legacy_svgs, _ = render.render_bundle({"diagram": {"nodes": base_nodes}, "attribution": False}, check=True)
        self.assertIn('width="860"', legacy_svgs["diagram.svg"])

        # 4. Deterministic auto-router: >5 nodes, >4 layers, branching edges, and typed sequence -> native (0 SVGs).
        auto_native_cases = [
            {"variant": "auto", "nodes": [{"title": f"N{i}"} for i in range(6)]},
            {"variant": "auto", "layers": [{"label": f"L{i}", "items": ["x"]} for i in range(5)]},
            {
                "variant": "auto",
                "nodes": [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}, {"id": "c", "title": "C"}],
                "edges": [{"from": "a", "to": "b", "label": "yes"}, {"from": "a", "to": "c", "label": "no"}],
            },
            {"variant": "auto", "kind": "sequence", "mermaid": "sequenceDiagram\n  A->>B: hi"},
        ]
        for case in auto_native_cases:
            svgs, md = render.render_bundle({"diagram": case, "attribution": False}, check=True)
            self.assertEqual(svgs, {}, f"expected 0 SVGs for auto-native case {case}")
            self.assertIn("```mermaid", md)

        # 5. Repo-wide diagram_preference & explicit variant override hierarchy.
        pref_mmd_svgs, pref_mmd_md = render.render_bundle(
            {"diagram_preference": "mermaid", "diagram": {"nodes": base_nodes}, "attribution": False},
            check=True,
        )
        self.assertEqual(pref_mmd_svgs, {})
        self.assertIn("```mermaid", pref_mmd_md)

        # Explicit variant='schematic' overrides diagram_preference='mermaid'.
        override_svgs, _ = render.render_bundle(
            {
                "diagram_preference": "mermaid",
                "diagram": {"variant": "schematic", "nodes": base_nodes},
                "attribution": False,
            },
            check=True,
        )
        self.assertEqual(set(override_svgs.keys()), {"diagram.svg"})
        self.assertIn('width="860"', override_svgs["diagram.svg"])
        self.assertIn('transform="translate(20, 16)"', override_svgs["diagram.svg"])

        # Explicit variant='auto' also overrides diagram_preference='mermaid', opting back into compact-or-Mermaid routing.
        self.assertEqual(
            render.resolve_diagram_variant({"variant": "auto", "nodes": base_nodes}, preference="mermaid"),
            "schematic",
        )
        self.assertEqual(
            render.resolve_diagram_variant(
                {"variant": "auto", "nodes": [{"title": f"N{i}"} for i in range(6)]},
                preference="mermaid",
            ),
            "native",
        )
        auto_override_svgs, _ = render.render_bundle(
            {
                "diagram_preference": "mermaid",
                "diagram": {"variant": "auto", "nodes": base_nodes},
                "attribution": False,
            },
            check=True,
        )
        self.assertEqual(set(auto_override_svgs.keys()), {"diagram.svg"})
        # 5-8 layers implicitly route to native Mermaid even when variant and diagram_preference are omitted.
        self.assertEqual(
            render.resolve_diagram_variant(
                {"layers": [{"label": f"L{i}", "items": ["x"]} for i in range(5)]}
            ),
            "native",
        )
        with self.assertRaises(ValueError):
            render.resolve_diagram_variant([])  # type: ignore[arg-type]

        # diagram_preference='svg' routes linear nodes to schematic, yet still routes branching edges to native Mermaid.
        pref_svg_svgs, _ = render.render_bundle(
            {"diagram_preference": "svg", "diagram": {"nodes": base_nodes}, "attribution": False},
            check=True,
        )
        self.assertIn('width="860"', pref_svg_svgs["diagram.svg"])
        self.assertIn('transform="translate(20, 16)"', pref_svg_svgs["diagram.svg"])
        pref_svg_branch, _ = render.render_bundle(
            {
                "diagram_preference": "svg",
                "diagram": {
                    "nodes": [{"title": "A"}, {"title": "B"}, {"title": "C"}],
                    "edges": [{"from": 0, "to": 1}, {"from": 0, "to": 2}],
                },
                "attribution": False,
            },
            check=True,
        )
        self.assertEqual(pref_svg_branch, {})

        # Stale sibling key ('layers': []) with explicit variant='schematic' + interactive=True must not crash.
        stale_spec = {
            "diagram": {"variant": "schematic", "interactive": True, "nodes": base_nodes, "layers": []},
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(stale_spec), [])
        st_svgs, st_md = render.render_bundle(stale_spec, check=True)
        self.assertIn("diagram.svg", st_svgs)
        self.assertIn("flowchart LR", st_md)

        # Switching a block from SVG to diagram_preference='mermaid': verify flags orphan, --clean prunes it.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "assets"
            md_path = root / "README.md"
            md_path.write_text("# Doc\n\n<!-- markframe:block:arch -->\n", encoding="utf-8")
            svg_block_spec = {
                "palette": "spectral-navy",
                "light_palette": "warm-paper",
                "diagram_preference": "auto",
                "blocks": {"arch": {"type": "diagram", "nodes": base_nodes}},
                "attribution": False,
            }
            render.build_from_spec(svg_block_spec, out_dir, update_readme_path=md_path, check=True, clean=True)
            self.assertTrue((out_dir / "diagram-arch.svg").is_file())
            self.assertTrue((out_dir / "diagram-arch-light.svg").is_file())

            mmd_block_spec = json.loads(json.dumps(svg_block_spec))
            mmd_block_spec["diagram_preference"] = "mermaid"
            drifts = render.verify_from_spec(mmd_block_spec, out_dir, update_readme_path=md_path)
            self.assertTrue(any("orphaned SVG" in d for d in drifts))
            render.build_from_spec(mmd_block_spec, out_dir, update_readme_path=md_path, check=True, clean=True)
            self.assertFalse((out_dir / "diagram-arch.svg").exists())
            self.assertFalse((out_dir / "diagram-arch-light.svg").exists())
            self.assertIn("```mermaid", md_path.read_text(encoding="utf-8"))

    def test_diagram_layout_validation_and_bounds(self) -> None:
        bad_cases: list[tuple[dict[str, object], str]] = [
            ({"diagram_preference": "bogus"}, "diagram_preference 'bogus' invalid"),
            ({"diagram": {"variant": "bogus", "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.variant 'bogus' invalid"),
            ({"blocks": {"d1": {"type": "diagram", "variant": "bogus", "nodes": [{"title": "A"}, {"title": "B"}]}}}, "blocks.d1.variant 'bogus' invalid"),
            ({"diagram": {"variant": "schematic", "kind": "pie", "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.kind"),
            ({"diagram": {"variant": "schematic", "url": "javascript:alert(1)", "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.url uses disallowed"),
            ({"diagram": {"variant": "schematic", "alt": 42, "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.alt must be a string"),
            ({"diagram": {"variant": "schematic", "interactive": "yes", "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.interactive must be a boolean"),
            ({"diagram": {"variant": "schematic", "accent": " cyan ", "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.accent uses unknown color"),
            ({"diagram": {"variant": "schematic", "title": "bad\x07title", "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.title contains XML-illegal"),
            ({"diagram": {"variant": "schematic", "mermaid": "", "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.mermaid must be a non-empty string"),
            ({"diagram": {"variant": "schematic", "mermaid": "flowchart LR\nA\uffffB", "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.mermaid contains XML-illegal"),
            ({"diagram": {"variant": "schematic", "meta": "M" * 160, "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.meta overflows"),
            ({"diagram": {"variant": "schematic", "caption": "C" * 160, "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.caption overflows"),
            ({"diagram": {"variant": "schematic", "status": "S" * 160, "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.status overflows"),
            ({"diagram": {"variant": "schematic", "nodes": [{"title": "X" * 60}, {"title": "B"}]}}, "diagram.nodes[0].title overflows"),
            ({"diagram": {"variant": "schematic", "nodes": [{"title": "A", "arrow_label": "TOO_WIDE_LABEL"}, {"title": "B"}]}}, "diagram.nodes[0].arrow_label overflows"),
            ({"diagram": {"variant": "layers", "layers": [{"label": "ONLY_ONE", "items": ["x"]}]}}, "2 to 4 valid layer objects"),
            ({"diagram": {"variant": "layers", "layers": [{"label": "L1", "items": []}, {"label": "L2", "items": ["ok"]}]}}, "2 to 4 valid layer objects"),
            ({"diagram": {"variant": "layers", "layers": [{"label": "L1", "items": ["a", "b", "c", "d", "e", "f", "g"]}, {"label": "L2", "items": ["ok"]}]}}, "2 to 4 valid layer objects"),
            ({"diagram": {"variant": "layers", "title": "A" * 100, "meta": "B" * 30, "layers": [{"label": "L1", "items": ["x"]}, {"label": "L2", "items": ["y"]}]}}, "diagram.title collides with meta"),
            ({"diagram": {"variant": "layers", "caption": "C" * 160, "layers": [{"label": "L1", "items": ["x"]}, {"label": "L2", "items": ["y"]}]}}, "diagram.caption overflows"),
            ({"diagram": {"variant": "layers", "layers": [{"label": "L" * 40, "items": ["x"]}, {"label": "L2", "items": ["y"]}]}}, "diagram.layers[0].label overflows"),
            ({"diagram": {"variant": "layers", "layers": [{"label": "L1", "sub": "S" * 50, "items": ["x"]}, {"label": "L2", "items": ["y"]}]}}, "diagram.layers[0].sub overflows"),
            ({"diagram": {"variant": "layers", "layers": [{"label": "ARCHITECTURAL_INGEST_TIER_01", "tag": "PRODUCTION_VERIFIED_GATES_X", "items": ["a", "b", "c", "d", "e", "f"]}, {"label": "L2", "items": ["y"]}]}}, "diagram.layers[0].items too cramped"),
            ({"diagram": {"variant": "layers", "layers": [{"label": "L1", "items": ["X" * 90]}, {"label": "L2", "items": ["ok"]}]}}, "diagram.layers[0].items[0] overflows"),
            ({"diagram": {"variant": "layers", "layers": [{"label": "L1", "tag": "T" * 40, "items": ["x"]}, {"label": "L2", "items": ["y"]}]}}, "diagram.layers[0].tag overflows"),
            ({"diagram": {"layers": [{"label": "L1", "items": ["x"]}, {"label": "L2", "items": ["y"]}], "edges": "garbage"}}, "diagram.edges is not supported on layers diagrams"),
            ({"diagram": {"variant": "native", "layers": [{"label": "L1", "items": ["x"]}, {"label": "L2", "items": ["y"]}], "edges": [{"from": 0, "to": 1}]}}, "diagram.edges is not supported on layers diagrams"),
            ({"diagram": {"variant": "native", "nodes": [{"title": "A"}, {"title": "B"}], "edges": [{"from": 0, "to": 99}]}}, "diagram.edges must be a non-empty list"),
            ({"diagram": {"variant": "native", "nodes": [{"title": "A"}, {"title": "B"}], "edges": [{"from": -1, "to": 1}]}}, "diagram.edges must be a non-empty list"),
            ({"diagram": {"variant": "native", "nodes": [{"title": "A"}, {"title": "B"}], "edges": [{"from": True, "to": 1}]}}, "diagram.edges must be a non-empty list"),
            ({"diagram": {"variant": "native", "nodes": [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}], "edges": [{"from": "a", "to": "missing"}]}}, "diagram.edges must be a non-empty list"),
            ({"diagram": {"variant": "native", "nodes": [{"title": "A"}, {"title": "B"}], "edges": []}}, "diagram.edges must be a non-empty list"),
            ({"diagram": {"variant": "native", "nodes": [{"id": "dup", "title": "A"}, {"id": "dup", "title": "B"}]}}, "diagram.nodes[1].id duplicates 'dup'"),
            ({"diagram": {"variant": "native", "layers": [{"label": "L1", "accent": " bad ", "items": ["x"]}, {"label": "L2", "items": ["y"]}]}}, "diagram.layers[0].accent uses unknown color"),
            ({"diagram": {"variant": "boxed", "nodes": [{"title": "A", "accent": " teal "}, {"title": "B"}]}}, "diagram.nodes[0].accent uses unknown color"),
            ({"diagram": {"variant": "boxed", "title": None, "caption": "C" * 112, "nodes": [{"title": "A"}, {"title": "B"}]}}, "diagram.title collides with caption"),
            ({"diagram": {"variant": "boxed", "nodes": [{"title": None}, {"title": "B"}]}}, "diagram.nodes[0].title is required"),
        ]
        for idx, (spec, needle) in enumerate(bad_cases):
            errs = "\n".join(render.validate_layout(spec))
            self.assertIn(needle, errs, f"diagram bad_cases[{idx}] expected {needle!r}, got {errs!r}")
        self.assertNotIn(
            "diagram.diagram.variant",
            "\n".join(render.validate_layout({"diagram": {"variant": "bogus", "nodes": [{"title": "A"}, {"title": "B"}]}})),
        )
        # layers + bogus edges must stay routed to layers (not silently hijacked to native).
        self.assertEqual(
            render.resolve_diagram_variant(
                {"layers": [{"label": "L1", "items": ["x"]}, {"label": "L2", "items": ["y"]}], "edges": "garbage"}
            ),
            "layers",
        )
        # Boxed null-field parity: caption=None must not cause false collision; null node fields never emit >None<.
        boxed_null_spec = {
            "diagram": {
                "variant": "boxed",
                "interactive": True,
                "title": "A" * 100,
                "caption": None,
                "status": None,
                "nodes": [
                    {"title": "A", "sub": None, "arrow_label": None},
                    {"title": "B", "sub1": None, "sub2": None},
                ],
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(boxed_null_spec), [])
        bn_svgs, bn_md = render.render_bundle(boxed_null_spec, check=True)
        self.assertNotIn(">None<", bn_svgs["diagram.svg"])
        self.assertIn('N0["A"]', bn_md)
        self.assertNotIn("None", bn_md)
        # Falsy 0 label must render identically in SVG (>0<) and Mermaid (N0["0<br/>zero"]).
        zero_spec = {
            "diagram": {
                "variant": "schematic",
                "interactive": True,
                "nodes": [{"title": 0, "sub": "zero"}, {"title": "B"}],
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(zero_spec), [])
        z_svgs, z_md = render.render_bundle(zero_spec, check=True)
        self.assertIn(">0<", z_svgs["diagram.svg"])
        self.assertIn('N0["0<br/>zero"]', z_md)
        # Mermaid labels must escape raw HTML while keeping <br/> line breaks intact.
        mmd_safe = render.render_diagram_native(
            {"nodes": [{"title": "A <script>", "sub": "x & y", "arrow_label": "a>b"}, {"title": "B"}]}
        )
        self.assertIn('N0["A &lt;script&gt;<br/>x &amp; y"]', mmd_safe)
        self.assertIn("N0 -->|a&gt;b| N1", mmd_safe)
        # Direct-call guards on render_diagram_boxed and render_diagram_native.
        with self.assertRaises(ValueError):
            render.render_diagram_boxed({"nodes": [{"title": "A"}, "not-a-dict"]}, render.PALETTES["spectral-navy"])
        with self.assertRaises(ValueError):
            render.render_diagram_boxed({"nodes": [{"title": None}, {"title": "B"}]}, render.PALETTES["spectral-navy"])
        for bad_native in (
            {"nodes": [{"title": "A"}, "not-a-dict"]},
            {"nodes": [{"title": ""}, {"title": "B"}]},
            {"title": "ok\x00bad", "nodes": [{"title": "A"}, {"title": "B"}]},
            {"nodes": [{"title": "A\x07B"}, {"title": "C"}]},
            {"layers": [{"label": f"L{i}", "items": ["x"]} for i in range(9)]},
            {"layers": [{"label": "L1", "items": ["x"]}, {"label": "L2", "items": ["y"]}], "edges": "garbage"},
            {"nodes": [{"title": f"N{i}"} for i in range(21)]},
        ):
            with self.assertRaises(ValueError, msg=f"expected ValueError for {bad_native!r}"):
                render.render_diagram_native(bad_native)
        # Security/breakout round-trip: markers, </details>, and <script> inside mermaid cannot break README or preview.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "assets"
            md_path = root / "README.md"
            spec_path = root / "spec.json"
            md_path.write_text("# Doc\n\n<!-- markframe:block:arch -->\n\nTail prose.\n", encoding="utf-8")
            breakout_spec = {
                "blocks": {
                    "arch": {
                        "type": "diagram",
                        "variant": "schematic",
                        "interactive": True,
                        "nodes": [{"title": "A"}, {"title": "B"}],
                        "mermaid": "flowchart LR\n  %% <!-- markframe:block:arch:end -->\n  %% </details>\n  A[\"<script>alert(1)</script>\"] --> B",
                    }
                },
                "attribution": False,
            }
            spec_path.write_text(json.dumps(breakout_spec), encoding="utf-8")
            render.build_from_spec(breakout_spec, out_dir, update_readme_path=md_path, check=True)
            self.assertEqual(render.verify_from_spec(breakout_spec, out_dir, update_readme_path=md_path), [])
            rendered_md = md_path.read_text(encoding="utf-8")
            self.assertTrue(rendered_md.rstrip().endswith("Tail prose."))
            prev_html, _ = render.build_preview_html(spec_path, standalone=True)
            self.assertNotIn("<script>alert(1)</script>", prev_html)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", prev_html)
        # Diagram links checked via collect_diagram_urls in validate_links.
        with tempfile.TemporaryDirectory() as tmp:
            link_errs = render.validate_links(
                {
                    "diagram": {"variant": "schematic", "url": "./missing-top.md", "nodes": [{"title": "A"}, {"title": "B"}]},
                    "blocks": {"d1": {"type": "diagram", "variant": "schematic", "url": "./missing-blk.md", "nodes": [{"title": "A"}, {"title": "B"}]}},
                },
                Path(tmp),
            )
            joined = "\n".join(link_errs)
            self.assertIn("diagram.url", joined)
            self.assertIn("blocks.d1.url", joined)
        self.assertEqual(render.derive_diagram_alt({"alt": "Line 1\nLine 2"}), "Line 1 Line 2")
        self.assertEqual(render.derive_diagram_alt({"alt": 123, "title": "ARCH", "layers": [{"label": "L1"}, {"label": "L2"}]}), "ARCH -- L1 / L2")

    def test_callout_all_variants_dark_light_validation_and_links(self) -> None:
        # Render all 3 Markdown-outwards variants + boxed across dark and light palettes, verifying default canvas surface and XML safety.
        for variant in ("rule", "monograph", "notice"):
            for kind in ("note", "tip", "important", "warning", "caution"):
                spec = {
                    "palette": "spectral-navy",
                    "light_palette": "warm-paper",
                    "callout": {
                        "variant": variant,
                        "kind": kind,
                        "title": f"{variant} <{kind}> & note",
                        "lines": "Deterministic transparent 820px notice body.",
                        "cta": "READ ↗",
                        "url": "https://example.com/guide",
                    },
                    "attribution": False,
                }
                self.assertEqual(render.validate_layout(spec), [])
                svgs, md = render.render_bundle(spec, check=True)
                self.assertEqual(set(svgs.keys()), {"callout.svg", "callout-light.svg"})
                self.assertIn('width="860"', svgs["callout.svg"])
                self.assertIn(f"&lt;{kind}&gt; &amp; note", svgs["callout.svg"])
                # Default fail-safe canvas surface paints palette bg on dark and light SVGs.
                self.assertIn('fill="#070d1d"', svgs["callout.svg"])
                self.assertIn('fill="#faf8f5"', svgs["callout-light.svg"])
                self.assertIn("callout-light.svg", md)

        # Title-only (0 lines), 3-line list, and falsy 0 title parity across SVG and native.
        zero_spec = {
            "callout": {"variant": "rule", "kind": "tip", "title": 0, "badge": 0},
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(zero_spec), [])
        z_svgs, _ = render.render_bundle(zero_spec, check=True)
        self.assertIn(">0<", z_svgs["callout.svg"])
        self.assertIn("> **0**", render.render_callout_native({"kind": "tip", "title": 0}))

        # 3-line list works on transparent variants; auto_wrap wraps >3 items to <= 3 lines on monograph rail
        # and blocks.<id> with auto_wrap=None inherits top-level auto_wrap=True identically to top-level callout.
        three_line_spec = {
            "auto_wrap": True,
            "callout": {
                "variant": "monograph",
                "kind": "important",
                "badge": "SECURITY NOTE",
                "auto_wrap": None,
                "title": "Monograph rail handles auto-wrapped 4-item list",
                "lines": ["First clause.", "Second clause.", "Third clause.", "Fourth clause."],
            },
            "blocks": {
                "c1": {
                    "type": "callout",
                    "variant": "rule",
                    "auto_wrap": None,
                    "title": "Block inherits top-level auto_wrap",
                    "lines": ["Alpha.", "Beta.", "Gamma.", "Delta."],
                }
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(three_line_spec), [])
        m_svgs, _ = render.render_bundle(three_line_spec, check=True)
        self.assertIn("Fourth clause.", m_svgs["callout.svg"])
        self.assertIn("Delta.", m_svgs["callout-c1.svg"])
        # Non-bool auto_wrap on a block must NOT enable wrapping or suppress line-count errors.
        bad_block_wrap_errs = "\n".join(
            render.validate_layout(
                {
                    "blocks": {
                        "c1": {
                            "type": "callout",
                            "variant": "rule",
                            "auto_wrap": "yes",
                            "title": "Hi",
                            "lines": ["1", "2", "3", "4"],
                        }
                    }
                }
            )
        )
        self.assertIn("blocks.c1.auto_wrap must be a boolean", bad_block_wrap_errs)
        self.assertIn("blocks.c1.lines has 4 lines (max 3)", bad_block_wrap_errs)

        # Boxed null-field parity: null optional fields must never emit literal >None<.
        boxed_null_spec = {
            "callout": {
                "variant": "boxed",
                "kind": None,
                "badge": None,
                "cta": None,
                "lines": None,
                "title": "Safe boxed title",
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(boxed_null_spec), [])
        bn_svgs, _ = render.render_bundle(boxed_null_spec, check=True)
        self.assertNotIn(">None<", bn_svgs["callout.svg"])
        self.assertIn(">NOTE<", bn_svgs["callout.svg"])

        # Negative validation bounds and guard cases.
        bad_cases: list[tuple[dict[str, object], str]] = [
            ({"callout": "not-an-object"}, "callout must be an object"),
            ({"callout": {"variant": "bogus", "title": "Hi"}}, "callout.variant 'bogus' invalid"),
            ({"blocks": {"c1": {"type": "callout", "variant": "bogus", "title": "Hi"}}}, "blocks.c1.variant 'bogus' invalid"),
            ({"callout": {"variant": "rule", "title": "Hi", "url": "javascript:alert(1)"}}, "callout.url uses disallowed"),
            ({"callout": {"variant": "rule", "title": "Hi", "url": 123}}, "callout.url uses disallowed"),
            ({"callout": {"variant": "rule", "title": "Hi", "url": "https://example.com\x0b"}}, "callout.url contains XML-illegal"),
            ({"callout": {"variant": "rule", "title": "Hi", "url": "https://example.com/\x7f"}}, "callout.url uses disallowed"),
            ({"callout": {"variant": "rule", "title": "Hi", "url": "https://example.com/\uffff"}}, "callout.url contains XML-illegal"),
            ({"callout": {"variant": "rule", "title": "Hi", "alt": 99}}, "callout.alt must be a string"),
            ({"callout": {"variant": "rule", "title": "Hi", "auto_wrap": "yes"}}, "callout.auto_wrap must be a boolean"),
            ({"callout": {"variant": "rule", "title": "Hi", "accent": " teal "}}, "callout.accent uses unknown color"),
            ({"callout": {"variant": "rule", "title": "bad\x07title"}}, "callout.title contains XML-illegal"),
            ({"callout": {"variant": "rule", "title": "Hi", "badge": "bad\x07"}}, "callout.badge contains XML-illegal"),
            ({"callout": {"variant": "rule", "title": "Hi", "cta": "bad\x07"}}, "callout.cta contains XML-illegal"),
            ({"callout": {"variant": "rule", "title": "Hi", "lines": ["ok", "bad\uffffline"]}}, "callout.lines[1] contains XML-illegal"),
            ({"callout": {"variant": "rule", "title": "Hi", "lines": ["ok", 123]}}, "callout.lines[1] must be a string"),
            ({"callout": {"variant": "rule", "title": "Hi", "lines": 123}}, "callout.lines must be a string or list of strings"),
            ({"callout": {"variant": "rule", "title": "Hi", "kind": "unknown"}}, "callout.kind 'unknown' invalid"),
            ({"callout": {"variant": "rule", "title": None}}, "callout.title is required"),
            ({"callout": {"variant": "rule", "title": "Hi", "lines": ["1", "2", "3", "4"]}}, "callout.lines has 4 lines (max 3)"),
            ({"callout": {"variant": "rule", "title": "Hi", "lines": ["L" * 150]}}, "callout.lines[0] overflows"),
            ({"callout": {"variant": "rule", "title": "X" * 130}}, "callout.title overflows"),
            ({"callout": {"variant": "rule", "title": "Hi", "badge": "B" * 130}}, "callout.badge overflows"),
            ({"callout": {"variant": "rule", "title": "Hi", "cta": "C" * 130}}, "callout.cta overflows"),
            ({"callout": {"variant": "rule", "title": "Hi", "badge": "B" * 80, "cta": "C" * 30}}, "callout.badge collides with cta"),
            ({"callout": {"variant": "monograph", "title": "Hi", "badge": "B" * 40}}, "callout.badge overflows left rail"),
            ({"callout": {"variant": "monograph", "title": "T" * 120}}, "callout.title overflows"),
            ({"callout": {"variant": "monograph", "title": "Hi", "cta": "C" * 100}}, "callout.cta overflows available title width"),
            ({"callout": {"variant": "monograph", "title": "T" * 90, "cta": "SEE EXAMPLE ↗"}}, "callout.title collides with cta"),
            ({"callout": {"variant": "monograph", "title": "Hi", "lines": ["L" * 130]}}, "callout.lines[0] overflows"),
            ({"callout": {"variant": "notice", "title": "Hi", "badge": "B" * 130}}, "callout.badge overflows"),
            ({"callout": {"variant": "notice", "title": "Hi", "cta": "C" * 50}}, "callout.cta pill overflows 240px"),
            ({"callout": {"variant": "notice", "title": "Hi", "badge": "B" * 100, "cta": "SEE ↗"}}, "callout.badge collides with CTA pill"),
            ({"callout": {"variant": "notice", "title": "X" * 130}}, "callout.title overflows"),
            ({"callout": {"variant": "notice", "title": "Hi", "lines": ["L" * 150]}}, "callout.lines[0] overflows"),
        ]
        for idx, (spec, needle) in enumerate(bad_cases):
            errs = "\n".join(render.validate_layout(spec))
            self.assertIn(needle, errs, f"callout bad_cases[{idx}] expected {needle!r}, got {errs!r}")
        self.assertNotIn(
            "callout.callout.variant",
            "\n".join(render.validate_layout({"callout": {"variant": "bogus", "title": "Hi"}})),
        )

        # Direct-call guards on render_callout_native, render_callout_boxed, and render_callout_svg (rule/monograph/notice).
        for bad_call in (
            {"title": ""},
            {"title": "bad\x00title"},
            {"title": "Hi", "kind": "bogus"},
            {"title": "Hi", "lines": ["ok", 42]},
            {"title": "Hi", "lines": ["bad\x07"]},
        ):
            with self.assertRaises(ValueError):
                render.render_callout_native(bad_call)
            with self.assertRaises(ValueError):
                render.render_callout_boxed(bad_call, render.PALETTES["spectral-navy"])
            for variant in ("rule", "monograph", "notice"):
                with self.assertRaises(ValueError):
                    render.render_callout({**bad_call, "variant": variant}, render.PALETTES["spectral-navy"])
        for bad_url in ("javascript:alert(1)", "https://example.com/\x00", "https://example.com\x0b"):
            with self.assertRaises(ValueError):
                render.render_callout_native({"title": "Hi", "cta": "Go", "url": bad_url})
        with self.assertRaises(ValueError):
            render.render_callout({"variant": "native", "title": "Hi"}, render.PALETTES["spectral-navy"])

        # Backslash-bracket Markdown link breakout in _escape_md_label must escape '\' before '['/']'.
        escaped_cta = render.render_callout_native(
            {"title": "Hi", "cta": "click\\](https://evil.test) [x", "url": "https://good.test"}
        )
        self.assertIn("[click\\\\\\](https://evil.test) \\[x](https://good.test)", escaped_cta)

        # Native callout README marker breakout & HTML injection safety across two idempotent --update-readme passes.
        breakout_callout_spec = {
            "callout": {
                "variant": "native",
                "title": "<!-- markframe:end --> <img src=x onerror=alert(1)>",
                "lines": "Inline <!-- markframe:end --> text.",
            },
            "blocks": {
                "c1": {
                    "type": "callout",
                    "variant": "native",
                    "title": "Block",
                    "lines": "Example: <!-- markframe:block:c1:end -->",
                    "cta": "Go <!-- markframe:block:c1:end -->",
                    "url": "https://example.com",
                }
            },
            "attribution": False,
        }
        _, top_md, blocks_md = render._render_bundle_full(breakout_callout_spec, check=True)
        self.assertNotIn("<!-- markframe:", top_md)
        self.assertNotIn("<img src=x", top_md)
        self.assertNotIn("<!-- markframe:", blocks_md["c1"])
        r1 = render._apply_readme_updates("# Doc\n\n<!-- markframe:block:c1 -->\n", top_md, blocks_md)
        r2 = render._apply_readme_updates(r1, top_md, blocks_md)
        self.assertEqual(r2, r1)

        # Links collected via collect_callout_urls for top-level callout and named blocks.
        with tempfile.TemporaryDirectory() as tmp:
            link_errs = render.validate_links(
                {
                    "callout": {"variant": "rule", "title": "Top", "url": "./missing-top.md"},
                    "blocks": {"c1": {"type": "callout", "variant": "notice", "title": "Blk", "url": "./missing-blk.md"}},
                },
                Path(tmp),
            )
            joined = "\n".join(link_errs)
            self.assertIn("callout.url", joined)
            self.assertIn("blocks.c1.url", joined)
        self.assertEqual(render.derive_callout_alt({"alt": "Line 1\nLine 2"}), "Line 1 Line 2")

    def test_section_all_variants_dark_light_validation_and_links(self) -> None:
        # Render all 3 Markdown-outwards variants across dark and light palettes, verifying default canvas surface and XML safety.
        for variant in ("monograph", "ledger", "strip"):
            spec = {
                "palette": "spectral-navy",
                "light_palette": "warm-paper",
                "sections": [
                    {
                        "variant": variant,
                        "slug": f"sec-{variant}",
                        "index": "01",
                        "eyebrow": "CHAPTER <ONE>",
                        "title": f"Section {variant} & Cadence",
                        "meta": "ZERO DEPS",
                        "accent": "cyan",
                    }
                ],
                "attribution": False,
            }
            self.assertEqual(render.validate_layout(spec), [])
            svgs, md = render.render_bundle(spec, check=True)
            self.assertEqual(set(svgs.keys()), {f"section-sec-{variant}.svg", f"section-sec-{variant}-light.svg"})
            dark_svg = svgs[f"section-sec-{variant}.svg"]
            self.assertIn('width="860"', dark_svg)
            self.assertIn("&amp; Cadence", dark_svg)
            self.assertIn("CHAPTER &lt;ONE&gt;", dark_svg)
            self.assertIn('fill="#070d1d"', dark_svg)
            self.assertIn('fill="#faf8f5"', svgs[f"section-sec-{variant}-light.svg"])
            self.assertIn(f"section-sec-{variant}-light.svg", md)

        # Title-only (no index/eyebrow/meta), falsy 0 title/index parity, boxed null-field parity, and preview with title: 0.
        for variant in ("monograph", "ledger", "strip", "boxed"):
            minimal = {"sections": [{"variant": variant, "title": 0, "index": 0, "eyebrow": None, "meta": None}], "attribution": False}
            self.assertEqual(render.validate_layout(minimal), [])
            m_svgs, _ = render.render_bundle(minimal, check=True)
            svg_val = next(iter(m_svgs.values()))
            self.assertIn(">0<", svg_val)
            self.assertNotIn(">None<", svg_val)
        self.assertEqual(render.render_section_native({"title": 0, "index": 0}), "## 0 · 0")
        with tempfile.TemporaryDirectory() as tmp:
            zero_path = Path(tmp) / "spec.json"
            zero_path.write_text(
                json.dumps({"sections": [{"variant": "monograph", "title": 0, "index": 0}], "attribution": False}),
                encoding="utf-8",
            )
            prev_html, prev_svgs = render.build_preview_html(zero_path, standalone=True)
            self.assertIn("All checks passing", prev_html)
            self.assertNotIn("AttributeError", prev_html)
            self.assertIn("section-0.svg", prev_svgs)

        # Negative validation bounds and guard cases.
        bad_cases: list[tuple[dict[str, object], str]] = [
            ({"sections": ["not-an-object"]}, "sections[0] must be an object"),
            ({"sections": [{"variant": "bogus", "title": "Hi"}]}, "sections[0].variant 'bogus' invalid"),
            ({"blocks": {"s1": {"type": "section", "variant": "bogus", "title": "Hi"}}}, "blocks.s1.variant 'bogus' invalid"),
            ({"sections": [{"variant": "monograph", "title": "Hi", "slug": 123}]}, "sections[0].slug must be a string"),
            ({"sections": [{"variant": "monograph", "title": "Hi", "url": "javascript:alert(1)"}]}, "sections[0].url uses disallowed"),
            ({"sections": [{"variant": "monograph", "title": "Hi", "url": 123}]}, "sections[0].url uses disallowed"),
            ({"sections": [{"variant": "monograph", "title": "Hi", "url": "https://example.com\x0b"}]}, "sections[0].url contains XML-illegal"),
            ({"sections": [{"variant": "monograph", "title": "Hi", "url": "https://example.com/\x7f"}]}, "sections[0].url uses disallowed"),
            ({"sections": [{"variant": "monograph", "title": "Hi", "alt": 42}]}, "sections[0].alt must be a string"),
            ({"sections": [{"variant": "monograph", "title": "Hi", "accent": " cyan "}]}, "sections[0].accent uses unknown color"),
            ({"sections": [{"variant": "monograph", "title": "bad\x07title"}]}, "sections[0].title contains XML-illegal"),
            ({"sections": [{"variant": "monograph", "title": "Hi", "eyebrow": "bad\x07"}]}, "sections[0].eyebrow contains XML-illegal"),
            ({"sections": [{"variant": "monograph", "title": None}]}, "sections[0].title is required"),
            ({"sections": [{"variant": "monograph", "index": "X" * 20, "title": "Hi"}]}, "sections[0].index overflows 80px"),
            ({"sections": [{"variant": "monograph", "eyebrow": "E" * 130, "title": "Hi"}]}, "sections[0].eyebrow overflows 820px"),
            ({"sections": [{"variant": "monograph", "meta": "M" * 130, "title": "Hi"}]}, "sections[0].meta overflows 820px"),
            ({"sections": [{"variant": "monograph", "eyebrow": "E" * 80, "meta": "M" * 40, "title": "Hi"}]}, "sections[0].eyebrow collides with meta"),
            ({"sections": [{"variant": "monograph", "title": "T" * 90}]}, "sections[0].title overflows 820px"),
            ({"sections": [{"variant": "ledger", "eyebrow": "E" * 140, "title": "Hi"}]}, "sections[0].eyebrow overflows 820px"),
            ({"sections": [{"variant": "ledger", "index": "X" * 20, "title": "Hi"}]}, "sections[0].index overflows 80px"),
            ({"sections": [{"variant": "ledger", "title": "T" * 90}]}, "sections[0].title overflows 820px"),
            ({"sections": [{"variant": "ledger", "title": "Hi", "meta": "M" * 60}]}, "sections[0].meta overflows 300px"),
            ({"sections": [{"variant": "ledger", "title": "T" * 70, "meta": "META TAG"}]}, "sections[0].title collides with meta"),
            ({"sections": [{"variant": "strip", "index": "X" * 12, "title": "Hi"}]}, "sections[0].index overflows 44px"),
            ({"sections": [{"variant": "strip", "title": "Hi", "meta": "M" * 60}]}, "sections[0].meta pill overflows 280px"),
            ({"sections": [{"variant": "strip", "title": "Hi", "eyebrow": "E" * 130}]}, "sections[0].eyebrow overflows"),
            ({"sections": [{"variant": "strip", "title": "T" * 80, "meta": "SHORT META"}]}, "sections[0].title overflows"),
        ]
        for idx, (spec, needle) in enumerate(bad_cases):
            errs = "\n".join(render.validate_layout(spec))
            self.assertIn(needle, errs, f"section bad_cases[{idx}] expected {needle!r}, got {errs!r}")
        self.assertNotIn(
            "sections[0].section.variant",
            "\n".join(render.validate_layout({"sections": [{"variant": "bogus", "title": "Hi"}]})),
        )

        # Direct-call guards on render_section_native, render_section_boxed, render_section (monograph/ledger/strip), and non-string slug.
        for bad_sec in ({"title": ""}, {"title": "bad\x00title"}, {"title": "Hi", "meta": "bad\uffff"}):
            with self.assertRaises(ValueError):
                render.render_section_native(bad_sec)
            with self.assertRaises(ValueError):
                render.render_section_boxed(bad_sec, render.PALETTES["spectral-navy"])
            for variant in ("monograph", "ledger", "strip"):
                with self.assertRaises(ValueError):
                    render.render_section({**bad_sec, "variant": variant}, render.PALETTES["spectral-navy"])
        for bad_url in ("javascript:alert(1)", "https://example.com/\x00", "https://example.com\x0b"):
            with self.assertRaises(ValueError):
                render.render_section_native({"title": "Hi", "url": bad_url})
        with self.assertRaises(ValueError):
            render.render_bundle({"sections": [{"variant": "monograph", "slug": 123, "title": "Intro"}]}, check=False)
        with self.assertRaises(ValueError):
            render.render_section({"variant": "native", "title": "Hi"}, render.PALETTES["spectral-navy"])

        # Native section README marker breakout & HTML injection safety across two idempotent --update-readme passes.
        breakout_sec_spec = {
            "sections": [
                {
                    "variant": "native",
                    "index": "01 <!-- markframe:end -->",
                    "title": "<!-- markframe:end --> <script>alert(1)</script>",
                }
            ],
            "blocks": {
                "s1": {
                    "type": "section",
                    "variant": "native",
                    "title": "Heading <!-- markframe:block:s1:end -->",
                }
            },
            "attribution": False,
        }
        _, s_top_md, s_blocks_md = render._render_bundle_full(breakout_sec_spec, check=True)
        self.assertNotIn("<!-- markframe:", s_top_md)
        self.assertNotIn("<script>", s_top_md)
        self.assertNotIn("<!-- markframe:", s_blocks_md["s1"])
        sr1 = render._apply_readme_updates("# Doc\n\n<!-- markframe:block:s1 -->\n", s_top_md, s_blocks_md)
        sr2 = render._apply_readme_updates(sr1, s_top_md, s_blocks_md)
        self.assertEqual(sr2, sr1)

        # Links collected via collect_section_urls for top-level sections and named blocks.
        with tempfile.TemporaryDirectory() as tmp:
            link_errs = render.validate_links(
                {
                    "sections": [{"variant": "monograph", "title": "Top", "url": "./missing-sec.md"}],
                    "blocks": {"s1": {"type": "section", "variant": "ledger", "title": "Blk", "url": "./missing-blk.md"}},
                },
                Path(tmp),
            )
            joined = "\n".join(link_errs)
            self.assertIn("sections[0].url", joined)
            self.assertIn("blocks.s1.url", joined)
        self.assertEqual(render.derive_section_alt({"alt": "Line 1\nLine 2"}), "Line 1 Line 2")

    def test_stats_all_variants_dark_light_validation_and_links(self) -> None:
        base_items = [
            {"label": "Runtime Deps", "value": "0", "delta": "stdlib", "detail": "Python 3.9+", "accent": "cyan"},
            {"label": "SVG <Render>", "value": "14 ms", "delta": "-68%", "detail": "Dark & light", "accent": "teal"},
            {"label": "Coverage", "value": "100%", "delta": "verified", "detail": "XML + bounds", "accent": "blue"},
        ]
        # Render all 3 Markdown-outwards variants across dark and light palettes, verifying rendered fields and default canvas surface.
        for variant in ("monograph", "ticker", "tiles"):
            stats_obj: dict[str, object] = {
                "variant": variant,
                "eyebrow": f"Stats <{variant}>",
                "meta": "VERIFIED",
                "items": base_items,
            }
            if variant != "ticker":
                stats_obj["caption"] = "METRICS -- TRANSPARENT 820PX"
            spec = {
                "palette": "spectral-navy",
                "light_palette": "warm-paper",
                "stats": stats_obj,
                "attribution": False,
            }
            self.assertEqual(render.validate_layout(spec), [])
            svgs, md = render.render_bundle(spec, check=True)
            self.assertEqual(set(svgs.keys()), {"stats.svg", "stats-light.svg"})
            dark_svg = svgs["stats.svg"]
            self.assertIn('width="860"', dark_svg)
            self.assertIn(f"STATS &lt;{variant.upper()}&gt;", dark_svg)
            self.assertIn(">VERIFIED<", dark_svg)
            self.assertIn(">-68%<", dark_svg)
            self.assertIn("SVG &lt;RENDER&gt;", dark_svg)
            self.assertIn("Dark &amp; light", dark_svg)
            if variant != "ticker":
                self.assertIn("METRICS -- TRANSPARENT 820PX", dark_svg)
            self.assertIn('fill="#070d1d"', dark_svg)
            self.assertIn('fill="#faf8f5"', svgs["stats-light.svg"])
            self.assertIn("stats-light.svg", md)

        # Headerless/detail-less minimal specs, falsy 0 parity, and boxed null-field parity.
        for variant in ("monograph", "ticker", "tiles", "boxed"):
            minimal = {
                "stats": {
                    "variant": variant,
                    "eyebrow": None,
                    "meta": None,
                    "caption": None,
                    "items": [
                        {"label": 0, "value": 0, "detail": None, "delta": None},
                        {"label": "OK", "value": "1", "detail": None},
                    ],
                },
                "attribution": False,
            }
            self.assertEqual(render.validate_layout(minimal), [])
            m_svgs, _ = render.render_bundle(minimal, check=True)
            self.assertIn(">0<", m_svgs["stats.svg"])
            self.assertNotIn(">None<", m_svgs["stats.svg"])
        native_zero = render.render_stats_native(
            {"eyebrow": "KPI", "meta": "LIVE", "caption": "Foot", "items": [{"label": 0, "value": 0, "delta": "+0"}, {"label": "B", "value": "1"}]}
        )
        self.assertIn("| 0 | B |", native_zero)
        self.assertIn("**0** · +0", native_zero)
        self.assertIn("<sub>KPI · LIVE</sub>", native_zero)
        self.assertIn("<sub>Foot</sub>", native_zero)

        # Negative validation bounds and guard cases.
        bad_cases: list[tuple[dict[str, object], str]] = [
            ({"stats": "not-an-object"}, "stats must be an object"),
            ({"stats": {"variant": "bogus", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.variant 'bogus' invalid"),
            ({"blocks": {"k1": {"type": "stats", "variant": "bogus", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}}, "blocks.k1.variant 'bogus' invalid"),
            ({"stats": {"variant": "monograph", "url": "javascript:alert(1)", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.url uses disallowed"),
            ({"stats": {"variant": "monograph", "url": "https://example.com\x0b", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.url contains XML-illegal"),
            ({"stats": {"variant": "monograph", "alt": 99, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.alt must be a string"),
            ({"stats": {"variant": "monograph", "accent": " cyan ", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.accent uses unknown color"),
            ({"stats": {"variant": "monograph", "eyebrow": "bad\x07eb", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.eyebrow contains XML-illegal"),
            ({"stats": {"variant": "monograph", "items": [{"label": "A", "value": "1", "accent": " teal "}, {"label": "B", "value": "2"}]}}, "stats.items[0].accent uses unknown color"),
            ({"stats": {"variant": "monograph", "items": [{"label": "A", "value": "1", "delta": "bad\uffff"}, {"label": "B", "value": "2"}]}}, "stats.items[0].delta contains XML-illegal"),
            ({"stats": {"variant": "monograph", "items": [{"label": None, "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.items[0].label is required"),
            ({"stats": {"variant": "monograph", "items": [{"label": "A", "value": None}, {"label": "B", "value": "2"}]}}, "stats.items[0].value is required"),
            ({"stats": {"variant": "monograph", "items": [{"label": "A", "value": "1"}, "not-a-dict"]}}, "stats.items[1] must be an object"),
            ({"stats": {"variant": "monograph", "eyebrow": "E" * 130, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.eyebrow overflows 820px"),
            ({"stats": {"variant": "monograph", "meta": "M" * 130, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.meta overflows 820px"),
            ({"stats": {"variant": "monograph", "eyebrow": "E" * 90, "meta": "M" * 40, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.eyebrow collides with meta"),
            ({"stats": {"variant": "monograph", "caption": "C" * 160, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.caption overflows 820px"),
            ({"stats": {"variant": "monograph", "items": [{"label": "L" * 40, "value": "1"}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].label overflows"),
            ({"stats": {"variant": "monograph", "items": [{"label": "L" * 20, "delta": "D" * 20, "value": "1"}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].label collides with delta"),
            ({"stats": {"variant": "monograph", "items": [{"label": "A", "value": "9" * 20}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].value overflows"),
            ({"stats": {"variant": "monograph", "items": [{"label": "A", "value": "1", "detail": "D" * 50}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].detail overflows"),
            ({"stats": {"variant": "ticker", "eyebrow": "E" * 140, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.eyebrow overflows 820px"),
            ({"stats": {"variant": "ticker", "meta": "M" * 140, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.meta overflows 820px"),
            ({"stats": {"variant": "ticker", "eyebrow": "E" * 90, "meta": "M" * 40, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.eyebrow collides with meta"),
            ({"stats": {"variant": "ticker", "items": [{"label": "L" * 40, "value": "1"}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].label overflows"),
            ({"stats": {"variant": "ticker", "items": [{"label": "L" * 20, "delta": "D" * 20, "value": "1"}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].label collides with delta"),
            ({"stats": {"variant": "ticker", "items": [{"label": "A", "value": "9" * 20}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].value overflows"),
            ({"stats": {"variant": "ticker", "items": [{"label": "A", "value": "1", "detail": "D" * 50}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].detail overflows"),
            ({"stats": {"variant": "tiles", "eyebrow": "E" * 140, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.eyebrow overflows 792px"),
            ({"stats": {"variant": "tiles", "meta": "M" * 140, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.meta overflows 792px"),
            ({"stats": {"variant": "tiles", "eyebrow": "E" * 90, "meta": "M" * 40, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.eyebrow collides with meta"),
            ({"stats": {"variant": "tiles", "items": [{"label": "L" * 40, "value": "1"}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].label overflows"),
            ({"stats": {"variant": "tiles", "items": [{"label": "L" * 20, "delta": "D" * 20, "value": "1"}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].label collides with delta"),
            ({"stats": {"variant": "tiles", "items": [{"label": "A", "value": "9" * 20}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].value overflows"),
            ({"stats": {"variant": "tiles", "items": [{"label": "A", "value": "1", "detail": "D" * 50}, {"label": "B", "value": "2"}, {"label": "C", "value": "3"}, {"label": "D", "value": "4"}]}}, "stats.items[0].detail overflows"),
            ({"stats": {"variant": "tiles", "caption": "C" * 160, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}, "stats.caption overflows 820px"),
        ]
        for idx, (spec, needle) in enumerate(bad_cases):
            errs = "\n".join(render.validate_layout(spec))
            self.assertIn(needle, errs, f"stats bad_cases[{idx}] expected {needle!r}, got {errs!r}")
        self.assertNotIn(
            "stats.stats.variant",
            "\n".join(render.validate_layout({"stats": {"variant": "bogus", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}})),
        )

        # Direct-call guards on render_stats_native, render_stats_boxed, and render_stats (monograph/ticker/tiles).
        for bad_stats in (
            {"items": [{"label": "ONLY_ONE", "value": "1"}]},
            {"items": [{"label": "A", "value": "1"}, "not-a-dict"]},
            {"items": [{"label": "", "value": "1"}, {"label": "B", "value": "2"}]},
            {"eyebrow": "bad\x00eb", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]},
            {"items": [{"label": "A\x07", "value": "1"}, {"label": "B", "value": "2"}]},
        ):
            with self.assertRaises(ValueError):
                render.render_stats_native(bad_stats)
            with self.assertRaises(ValueError):
                render.render_stats_boxed(bad_stats, render.PALETTES["spectral-navy"])
            for variant in ("monograph", "ticker", "tiles"):
                with self.assertRaises(ValueError):
                    render.render_stats({**bad_stats, "variant": variant}, render.PALETTES["spectral-navy"])
        for bad_url in ("javascript:alert(1)", "https://example.com/\x00", "https://example.com\x0b"):
            with self.assertRaises(ValueError):
                render.render_stats_native({"eyebrow": "KPI", "url": bad_url, "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]})
        with self.assertRaises(ValueError):
            render.render_stats({"variant": "native", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}, render.PALETTES["spectral-navy"])

        # Native stats README marker breakout & HTML injection safety across two idempotent --update-readme passes.
        breakout_stats_spec = {
            "stats": {
                "variant": "native",
                "eyebrow": "<!-- markframe:end --> <img src=x>",
                "items": [
                    {"label": "<!-- markframe:end -->", "value": "1", "delta": "<script>1</script>"},
                    {"label": "B", "value": "2", "detail": "<!-- markframe:end -->"},
                ],
            },
            "blocks": {
                "k1": {
                    "type": "stats",
                    "variant": "native",
                    "items": [
                        {"label": "<!-- markframe:block:k1:end -->", "value": "1"},
                        {"label": "B", "value": "2"},
                    ],
                }
            },
            "attribution": False,
        }
        _, st_top_md, st_blocks_md = render._render_bundle_full(breakout_stats_spec, check=True)
        self.assertNotIn("<!-- markframe:", st_top_md)
        self.assertNotIn("<script>", st_top_md)
        self.assertNotIn("<!-- markframe:", st_blocks_md["k1"])
        str1 = render._apply_readme_updates("# Doc\n\n<!-- markframe:block:k1 -->\n", st_top_md, st_blocks_md)
        str2 = render._apply_readme_updates(str1, st_top_md, st_blocks_md)
        self.assertEqual(str2, str1)
        # Native URL linking (header and headerless caption), pipe escaping, and preview HTML safety.
        linked_hdr = render.render_stats_native(
            {
                "eyebrow": "Telemetry",
                "url": "https://example.com/metrics",
                "items": [{"label": "A|B", "value": "1\\|2", "delta": "+1|0", "detail": "x|y <script>1</script>"}, {"label": "C", "value": "3"}],
            }
        )
        self.assertIn("<sub>[Telemetry](https://example.com/metrics)</sub>", linked_hdr)
        self.assertIn("A&#124;B", linked_hdr)
        self.assertIn("1&#92;&#124;2", linked_hdr)
        prev_stats = render._render_preview_native_md(linked_hdr)
        self.assertNotIn("<script>1</script>", prev_stats)
        self.assertIn("&lt;script&gt;1&lt;/script&gt;", prev_stats)
        self.assertIn('<a href="https://example.com/metrics">Telemetry</a>', prev_stats)
        linked_cap = render.render_stats_native(
            {"caption": "Benchmarks", "url": "https://example.com/bench", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}
        )
        self.assertIn("<sub>[Benchmarks](https://example.com/bench)</sub>", linked_cap)

        # Links collected via collect_stats_urls for top-level stats and named blocks.
        with tempfile.TemporaryDirectory() as tmp:
            link_errs = render.validate_links(
                {
                    "stats": {"variant": "monograph", "url": "./missing-stats.md", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]},
                    "blocks": {"k1": {"type": "stats", "variant": "ticker", "url": "./missing-blk.md", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}},
                },
                Path(tmp),
            )
            joined = "\n".join(link_errs)
            self.assertIn("stats.url", joined)
            self.assertIn("blocks.k1.url", joined)
        self.assertEqual(render.derive_stats_alt({"alt": "Line 1\nLine 2"}), "Line 1 Line 2")
        self.assertEqual(render.derive_stats_alt({"eyebrow": "KPI", "items": [{"label": 0, "value": 0}]}), "KPI -- 0: 0")

    def test_preview_renders_body_modules_and_named_blocks(self) -> None:
        full_spec = ROOT / "examples" / "full-page" / "spec.json"
        html_doc, svgs = render.build_preview_html(full_spec, standalone=True)
        self.assertIn("All checks passing", html_doc)
        self.assertIn("Named mid-README blocks", html_doc)
        self.assertIn("&lt;!-- markframe:block:pipeline-flow --&gt;", html_doc)
        self.assertIn("&lt;!-- markframe:block:diagram-schematic --&gt;", html_doc)
        self.assertIn("&lt;!-- markframe:block:diagram-layers --&gt;", html_doc)
        self.assertIn("&lt;!-- markframe:block:table-booktabs --&gt;", html_doc)
        self.assertIn("&lt;!-- markframe:block:code-listing --&gt;", html_doc)
        self.assertIn("<details><summary>Copy as Markdown</summary>", html_doc)
        self.assertIn("<details><summary>Copy code</summary>", html_doc)
        self.assertIn("<details><summary>Copy runnable commands</summary>", html_doc)
        self.assertIn("<details><summary>Interactive diagram (Mermaid)</summary>", html_doc)
        self.assertIn("<table><thead>", html_doc)
        for fname in (
            "stats.svg",
            "stats-light.svg",
            "stats-stats-monograph.svg",
            "stats-stats-monograph-light.svg",
            "stats-stats-ticker.svg",
            "stats-stats-tiles.svg",
            "section-sec-architecture.svg",
            "section-sec-monograph.svg",
            "section-sec-monograph-light.svg",
            "section-sec-ledger.svg",
            "section-sec-strip.svg",
            "diagram-pipeline-flow.svg",
            "diagram-diagram-schematic.svg",
            "diagram-diagram-schematic-light.svg",
            "diagram-diagram-layers.svg",
            "diagram-diagram-layers-light.svg",
            "callout-ci-warning.svg",
            "callout-callout-rule.svg",
            "callout-callout-rule-light.svg",
            "callout-callout-monograph.svg",
            "callout-callout-notice.svg",
            "card-module-cards-architecture-anchor.svg",
            "table-table-booktabs.svg",
            "table-table-booktabs-light.svg",
            "table-table-spec.svg",
            "table-table-matrix.svg",
            "code-code-listing.svg",
            "code-code-listing-light.svg",
            "code-code-terminal.svg",
            "code-code-diff.svg",
            "code-code-split.svg",
        ):
            self.assertIn(fname, svgs)
        # table-native, code-native, and diagram-auto-mermaid emit zero SVGs.
        self.assertNotIn("table-table-native.svg", svgs)
        self.assertNotIn("code-code-native.svg", svgs)
        self.assertNotIn("diagram-diagram-auto-mermaid.svg", svgs)

    def test_json_schema_matches_palettes_and_nested_specs(self) -> None:
        schema = json.loads((ROOT / "spec.schema.json").read_text(encoding="utf-8"))
        defs = schema.get("$defs", {})
        self.assertEqual(
            set(defs["paletteName"]["enum"]),
            set(render.PALETTES.keys()),
        )
        palette_tokens = set(render.PALETTES["spectral-navy"].keys())
        self.assertEqual(
            set(defs["paletteOverrides"]["properties"].keys()),
            palette_tokens,
        )
        self.assertEqual(
            set(defs["calloutKind"]["enum"]),
            set(render.CALLOUT_PRESETS.keys()),
        )
        self.assertEqual(set(defs["heroVariant"]["enum"]), set(render.get_component("hero").variants))
        self.assertEqual(set(defs["navVariant"]["enum"]), set(render.get_component("nav").variants))
        self.assertEqual(set(defs["tableVariant"]["enum"]), set(render.get_component("table").variants))
        self.assertEqual(set(render.TABLE_VARIANTS), set(render.get_component("table").variants))
        self.assertEqual(set(defs["codeVariant"]["enum"]), set(render.get_component("code").variants))
        self.assertEqual(set(render.CODE_VARIANTS), set(render.get_component("code").variants))
        self.assertEqual(set(defs["diagramVariant"]["enum"]), set(render.get_component("diagram").variants))
        self.assertEqual(set(render.DIAGRAM_VARIANTS), set(render.get_component("diagram").variants))
        self.assertEqual(set(defs["calloutVariant"]["enum"]), set(render.get_component("callout").variants))
        self.assertEqual(set(render.CALLOUT_VARIANTS), set(render.get_component("callout").variants))
        self.assertEqual(set(defs["sectionVariant"]["enum"]), set(render.get_component("section").variants))
        self.assertEqual(set(render.SECTION_VARIANTS), set(render.get_component("section").variants))
        self.assertEqual(set(defs["statsVariant"]["enum"]), set(render.get_component("stats").variants))
        self.assertEqual(set(render.STATS_VARIANTS), set(render.get_component("stats").variants))
        self.assertEqual(set(defs["diagramPreference"]["enum"]), set(render.DIAGRAM_PREFERENCES))
        self.assertEqual(set(defs["diagramKind"]["enum"]), set(render.DIAGRAM_KINDS))
        self.assertEqual(set(defs["surfaceMode"]["enum"]), set(render.SURFACES))
        self.assertEqual(defs["surfaceMode"]["default"], render.DEFAULT_SURFACE)
        self.assertIn({"type": "null"}, schema["properties"]["surface"]["oneOf"])
        term_obj = next(v for v in defs["terminalEntry"]["oneOf"] if v.get("type") == "object")
        self.assertEqual(set(term_obj["properties"]["kind"]["enum"]), set(render.TERMINAL_KINDS))
        code_line_obj = next(v for v in defs["codeLine"]["oneOf"] if v.get("type") == "object")
        self.assertEqual(set(code_line_obj["properties"]["op"]["enum"]), set(render.DIFF_OPS))
        for cname in ("feature", "cards"):
            self.assertEqual(set(defs["boxedOrNativeVariant"]["enum"]), set(render.get_component(cname).variants))
        col_obj = next(v for v in defs["tableColumn"]["oneOf"] if v.get("type") == "object")
        self.assertEqual(set(col_obj["properties"]["align"]["enum"]), set(render.TABLE_ALIGNS))
        self.assertEqual(set(col_obj["properties"]["style"]["enum"]), set(render.TABLE_STYLES))
        block_consts = {
            v["properties"]["type"]["const"]
            for v in defs["blockEntry"]["oneOf"]
            if isinstance(v, dict) and "properties" in v
        }
        self.assertEqual(block_consts, set(render.BLOCK_TYPES))

        def resolve_node(node: dict[str, object], value: object = None) -> dict[str, object]:
            cur = node
            while "$ref" in cur:
                ref = str(cur["$ref"])
                self.assertTrue(ref.startswith("#/$defs/"), f"unexpected $ref: {ref}")
                cur = defs[ref[len("#/$defs/") :]]
            if "oneOf" in cur and isinstance(value, dict):
                if "type" in value:
                    for variant in cur["oneOf"]:
                        vnode = resolve_node(variant)
                        vprops = vnode.get("properties", {})
                        if isinstance(vprops, dict) and vprops.get("type", {}).get("const") == value["type"]:
                            return vnode
                    self.fail(f"no oneOf variant matched type={value['type']!r}")
                for variant in cur["oneOf"]:
                    vnode = resolve_node(variant)
                    if vnode.get("type") == "object" and isinstance(vnode.get("properties"), dict):
                        return vnode
            return cur

        def assert_keys_match(obj: dict[str, object], node: dict[str, object], path: str) -> None:
            resolved = resolve_node(node, obj)
            props = resolved.get("properties")
            pat_props = resolved.get("patternProperties")
            if isinstance(props, dict):
                unknown = set(obj.keys()) - set(props.keys())
                self.assertEqual(unknown, set(), f"unknown keys at {path}: {unknown}")
                for key, val in obj.items():
                    sub = props[key]
                    if isinstance(val, dict) and isinstance(sub, dict):
                        assert_keys_match(val, sub, f"{path}.{key}")
                    elif isinstance(val, list) and isinstance(sub, dict):
                        sub_resolved = resolve_node(sub)
                        if isinstance(sub_resolved.get("items"), dict):
                            for idx, item in enumerate(val):
                                if isinstance(item, dict):
                                    assert_keys_match(item, sub_resolved["items"], f"{path}.{key}[{idx}]")
                                elif isinstance(item, list):
                                    row_node = resolve_node(sub_resolved["items"])
                                    if "oneOf" in row_node:
                                        for rvar in row_node["oneOf"]:
                                            if rvar.get("type") == "array" and isinstance(rvar.get("items"), dict):
                                                for cidx, cell in enumerate(item):
                                                    if isinstance(cell, dict):
                                                        assert_keys_match(cell, rvar["items"], f"{path}.{key}[{idx}][{cidx}]")
            elif isinstance(pat_props, dict):
                for key, val in obj.items():
                    matched_sub = None
                    for pattern, sub in pat_props.items():
                        if render.re.search(pattern, key):
                            matched_sub = sub
                            break
                    self.assertIsNotNone(matched_sub, f"key {key!r} at {path} did not match patternProperties")
                    if isinstance(val, dict) and isinstance(matched_sub, dict):
                        assert_keys_match(val, matched_sub, f"{path}.{key}")

        scaffolded = render.scaffold_spec_from_repo(ROOT)
        for label, data in (
            ("spec.json", json.loads((ROOT / "spec.json").read_text(encoding="utf-8"))),
            (
                "examples/security-architect/spec.json",
                json.loads((ROOT / "examples" / "security-architect" / "spec.json").read_text(encoding="utf-8")),
            ),
            (
                "examples/full-page/spec.json",
                json.loads((ROOT / "examples" / "full-page" / "spec.json").read_text(encoding="utf-8")),
            ),
            ("scaffold_spec_from_repo(ROOT)", scaffolded),
        ):
            assert_keys_match(data, schema, label)

        # Verify schema accepts top-level and per-component surface settings across modules and named blocks.
        surface_sample = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "surface": "transparent",
            "stats": {"variant": "monograph", "surface": "canvas", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]},
            "sections": [{"variant": "monograph", "surface": "canvas", "title": "Intro"}],
            "diagram": {"variant": "schematic", "surface": "canvas", "nodes": [{"title": "A"}, {"title": "B"}]},
            "callout": {"variant": "rule", "surface": "canvas", "title": "Note"},
            "table": {"variant": "booktabs", "surface": "canvas", "columns": ["K", "V"], "rows": [["a", "1"]]},
            "code": {"variant": "listing", "surface": "canvas", "lines": ["x = 1"]},
            "blocks": {
                "t1": {"type": "table", "surface": "transparent", "columns": ["K", "V"], "rows": [["a", "1"]]},
                "c1": {"type": "code", "surface": "transparent", "lines": ["x = 1"]},
                "d1": {"type": "diagram", "variant": "schematic", "surface": "transparent", "nodes": [{"title": "A"}, {"title": "B"}]},
                "n1": {"type": "callout", "variant": "rule", "surface": "transparent", "title": "Note"},
                "s1": {"type": "section", "variant": "monograph", "surface": "transparent", "title": "Intro"},
                "k1": {"type": "stats", "variant": "monograph", "surface": "transparent", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]},
            },
        }
        assert_keys_match(surface_sample, schema, "surface_sample")

    def test_picture_dual_source_and_surface_modes(self) -> None:
        # 1. _img_tag emits GitHub-documented dual <source> elements (dark + light) plus fallback <img>.
        dual_tag = render._img_tag("./assets", "table-matrix.svg", "Matrix", width="100%", has_light=True)
        self.assertEqual(
            dual_tag,
            '<picture>'
            '<source media="(prefers-color-scheme: dark)" srcset="./assets/table-matrix.svg"/>'
            '<source media="(prefers-color-scheme: light)" srcset="./assets/table-matrix-light.svg"/>'
            '<img src="./assets/table-matrix.svg" width="100%" alt="Matrix"/>'
            '</picture>',
        )
        single_tag = render._img_tag("./assets", "table-matrix.svg", "Matrix", width="100%", has_light=False)
        self.assertEqual(single_tag, '<img src="./assets/table-matrix.svg" width="100%" alt="Matrix"/>')

        # 2. All six body components honor top-level surface='transparent' and per-component surface='canvas' overrides.
        base_spec = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "surface": "transparent",
            "stats": {"variant": "monograph", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]},
            "sections": [{"variant": "monograph", "slug": "intro", "title": "Intro"}],
            "diagram": {"variant": "schematic", "nodes": [{"title": "A"}, {"title": "B"}]},
            "callout": {"variant": "rule", "title": "Note", "lines": "Body"},
            "table": {"variant": "booktabs", "columns": ["Pack", "Gate"], "rows": [["alpha", "PASS"]]},
            "code": {"variant": "terminal", "entries": [{"kind": "cmd", "text": "make check"}]},
            "blocks": {
                "canvas-override": {
                    "type": "table",
                    "variant": "booktabs",
                    "surface": "canvas",
                    "columns": ["Pack", "Gate"],
                    "rows": [["beta", "PASS"]],
                },
                "layers-trans": {
                    "type": "diagram",
                    "variant": "layers",
                    "layers": [
                        {"label": "TOP", "items": ["a"]},
                        {"label": "BOT", "items": ["b"]},
                    ],
                },
                "code-split": {
                    "type": "code",
                    "variant": "split",
                    "left": {"label": "Before", "lines": ["a = 1"]},
                    "right": {"label": "After", "lines": ["a = 2"]},
                },
                "code-diff": {
                    "type": "code",
                    "variant": "diff",
                    "lines": [{"op": "-", "text": "old"}, {"op": "+", "text": "new"}],
                },
                "code-listing": {
                    "type": "code",
                    "variant": "listing",
                    "lang": "python",
                    "lines": ["def ok(): return True"],
                },
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(base_spec), [])
        svgs, md, block_snips = render._render_bundle_full(base_spec, check=True)
        for fname in (
            "stats.svg",
            "section-intro.svg",
            "diagram.svg",
            "callout.svg",
            "table.svg",
            "code.svg",
            "diagram-layers-trans.svg",
            "code-code-split.svg",
            "code-code-diff.svg",
            "code-code-listing.svg",
        ):
            self.assertIn('width="820"', svgs[fname], f"expected transparent 820px for {fname}")
            self.assertNotIn('fill="#070d1d"', svgs[fname], f"expected no dark bg fill in {fname}")
            light_name = render._light_svg_name(fname)
            self.assertIn('width="820"', svgs[light_name], f"expected transparent 820px for {light_name}")
            self.assertNotIn('fill="#faf8f5"', svgs[light_name], f"expected no light bg fill in {light_name}")

        # Per-block surface='canvas' overrides top-level surface='transparent'.
        self.assertIn('width="860"', svgs["table-canvas-override.svg"])
        self.assertIn('fill="#070d1d"', svgs["table-canvas-override.svg"])
        self.assertIn('fill="#faf8f5"', svgs["table-canvas-override-light.svg"])
        self.assertIn('media="(prefers-color-scheme: dark)"', md)
        self.assertIn('media="(prefers-color-scheme: light)"', md)
        self.assertIn('media="(prefers-color-scheme: dark)"', block_snips["canvas-override"])

        # Reverse override: default/top-level surface='canvas' overridden by per-component/block surface='transparent'.
        rev_spec = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "surface": "canvas",
            "table": {"variant": "booktabs", "surface": "transparent", "columns": ["K", "V"], "rows": [["a", "1"]]},
            "blocks": {
                "t-default": {"type": "table", "columns": ["K", "V"], "rows": [["b", "2"]]},
                "c-trans": {"type": "code", "variant": "listing", "surface": "transparent", "lines": ["x = 1"]},
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(rev_spec), [])
        rev_svgs, _, _ = render._render_bundle_full(rev_spec, check=True)
        self.assertIn('width="820"', rev_svgs["table.svg"])
        self.assertNotIn('fill="#070d1d"', rev_svgs["table.svg"])
        self.assertIn('width="820"', rev_svgs["code-c-trans.svg"])
        self.assertNotIn('fill="#070d1d"', rev_svgs["code-c-trans.svg"])
        self.assertIn('width="860"', rev_svgs["table-t-default.svg"])
        self.assertIn('fill="#070d1d"', rev_svgs["table-t-default.svg"])

        # 3. extends inheritance + surface: null reset reverts inherited 'transparent' back to fail-safe 'canvas'.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "base.json").write_text(
                json.dumps({"palette": "spectral-navy", "light_palette": "warm-paper", "surface": "transparent"}),
                encoding="utf-8",
            )
            child_path = tmp_path / "child.json"
            child_path.write_text(
                json.dumps(
                    {
                        "extends": "base.json",
                        "surface": None,
                        "table": {"columns": ["Pack", "Gate"], "rows": [["gamma", "PASS"]]},
                        "attribution": False,
                    }
                ),
                encoding="utf-8",
            )
            loaded_child = render.load_spec(child_path)
            self.assertEqual(render.validate_layout(loaded_child), [])
            child_svgs, _, _ = render._render_bundle_full(loaded_child, check=True)
            self.assertIn('width="860"', child_svgs["table.svg"])
            self.assertIn('fill="#070d1d"', child_svgs["table.svg"])
            self.assertIn('fill="#faf8f5"', child_svgs["table-light.svg"])

        # 4. Preview HTML emits both data-mf-theme="dark" and "light" sources + toggles both (standalone & live HTTP).
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / "spec.json"
            sp.write_text(json.dumps(base_spec), encoding="utf-8")
            html_doc, _ = render.build_preview_html(sp, standalone=True)
            self.assertIn('data-mf-theme="dark" media="(prefers-color-scheme: dark)"', html_doc)
            self.assertIn('data-mf-theme="light" media="(prefers-color-scheme: light)"', html_doc)
            self.assertIn("if (theme === 'light') src.setAttribute('media', mode === 'light' ? 'all' : 'not all');", html_doc)
            self.assertIn("else if (theme === 'dark') src.setAttribute('media', mode === 'light' ? 'not all' : 'all');", html_doc)

            status, _, live_body = render.handle_preview_request(sp, "/", {}, render.threading.Lock())
            self.assertEqual(status, 200)
            live_html = live_body.decode("utf-8")
            self.assertIn('data-mf-theme="dark" media="(prefers-color-scheme: dark)" srcset="/assets/table.svg?v=', live_html)
            self.assertIn('data-mf-theme="light" media="(prefers-color-scheme: light)" srcset="/assets/table-light.svg?v=', live_html)

        # 5. Invalid surface values fail both validate_layout and render_bundle across top-level, blocks, boxed, and native.
        invalid_specs = [
            {"surface": "glass", "table": {"columns": ["A", "B"], "rows": [["1", "2"]]}},
            {"surface": "   ", "table": {"columns": ["A", "B"], "rows": [["1", "2"]]}},
            {"surface": True, "table": {"columns": ["A", "B"], "rows": [["1", "2"]]}},
            {"table": {"surface": "opaque", "columns": ["A", "B"], "rows": [["1", "2"]]}},
            {"table": {"variant": "native", "surface": "bad", "columns": ["A", "B"], "rows": [["1", "2"]]}},
            {"code": {"surface": 42, "lines": ["x = 1"]}},
            {"code": {"variant": "native", "surface": "bad", "lines": ["x = 1"]}},
            {"callout": {"variant": "boxed", "surface": "bad", "title": "Hi"}},
            {"callout": {"variant": "native", "surface": "bad", "title": "Hi"}},
            {"diagram": {"variant": "boxed", "surface": "bad", "nodes": [{"title": "A"}, {"title": "B"}]}},
            {"diagram": {"variant": "native", "surface": "bad", "nodes": [{"title": "A"}, {"title": "B"}]}},
            {"sections": [{"variant": "boxed", "surface": "bad", "title": "Sec"}]},
            {"sections": [{"variant": "native", "surface": "bad", "title": "Sec"}]},
            {"stats": {"variant": "boxed", "surface": "bad", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}},
            {"stats": {"variant": "native", "surface": "bad", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}},
            {"blocks": {"t": {"type": "table", "surface": "nope", "columns": ["A", "B"], "rows": [["1", "2"]]}}},
            {"blocks": {"c": {"type": "code", "surface": "nope", "lines": ["x = 1"]}}},
            {"blocks": {"d": {"type": "diagram", "variant": "schematic", "surface": "nope", "nodes": [{"title": "A"}, {"title": "B"}]}}},
            {"blocks": {"n": {"type": "callout", "variant": "rule", "surface": "nope", "title": "Hi"}}},
            {"blocks": {"s": {"type": "section", "variant": "monograph", "surface": "nope", "title": "Sec"}}},
            {"blocks": {"k": {"type": "stats", "variant": "monograph", "surface": "nope", "items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}]}}},
        ]
        for bad in invalid_specs:
            errs = render.validate_layout(bad)
            self.assertTrue(any("surface" in e for e in errs), f"expected surface error for {bad}, got {errs}")
            with self.assertRaises(ValueError) as ctx:
                render._render_bundle_full(bad, check=False)
            self.assertIn("surface", str(ctx.exception))

    def test_hero_wordmark_without_mark_and_overflow(self) -> None:
        # Hero with wordmark and eyebrow (no mark) renders a typographic accent-bar lockup at height 238.
        spec = {
            "palette": "spectral-navy",
            "hero": {
                "wordmark": "OpenSSL",
                "eyebrow": "TLS · QUIC · CRYPTO",
                "headline": ["Transport security.", "Provider crypto."],
                "headline_second_accent": "cyan",
                "subtitle": ["Commercial-grade toolkit."],
                "schematic": {"title": "LAYERS"},
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(spec), [])
        svgs, _ = render.render_bundle(spec, check=True)
        svg = svgs["hero.svg"]
        self.assertIn('height="238"', svg)
        self.assertIn('width="3.5" height="38"', svg)
        self.assertIn('font-size="22" font-weight="700" letter-spacing="-0.3">OpenSSL<', svg)
        self.assertIn(">TLS · QUIC · CRYPTO<", svg)

        # Wordmark-only hero (no mark, no eyebrow) renders 24px bold wordmark cleanly.
        wm_only = {
            "palette": "spectral-navy",
            "hero": {"wordmark": "curl", "headline": ["Transfer data anywhere."]},
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(wm_only), [])
        svgs_wm, _ = render.render_bundle(wm_only, check=True)
        self.assertIn('font-size="24" font-weight="700" letter-spacing="-0.3">curl<', svgs_wm["hero.svg"])

        # Hero without mark or wordmark preserves compact 220px layout.
        plain_hero = {
            "palette": "spectral-navy",
            "hero": {
                "eyebrow": "NO WORDMARK",
                "headline": ["Compact hero.", "Still 220px."],
                "subtitle": ["Line one.", "Line two."],
            },
            "attribution": False,
        }
        svgs_plain, _ = render.render_bundle(plain_hero, check=True)
        self.assertIn('height="220"', svgs_plain["hero.svg"])
        self.assertIn('y="148"', svgs_plain["hero.svg"])
        self.assertIn('y="167"', svgs_plain["hero.svg"])

        # Overflowing wordmark without mark fails layout validation (both with and without eyebrow),
        # plus null wordmark/eyebrow must not render literal "None", and control chars must be rejected.
        null_hero = {
            "palette": "spectral-navy",
            "hero": {
                "wordmark": None,
                "eyebrow": None,
                "headline": ["Clean null.", "No literal None."],
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(null_hero), [])
        svgs_null, md_null = render.render_bundle(null_hero, check=True)
        self.assertIn('height="220"', svgs_null["hero.svg"])
        self.assertNotIn(">None<", svgs_null["hero.svg"])
        self.assertNotIn("None --", md_null)

        # XML special chars escape cleanly in wordmark lockup.
        esc_hero = {
            "palette": "spectral-navy",
            "hero": {"wordmark": "A & <B>", "eyebrow": "C & D", "headline": ["Safe."]},
            "attribution": False,
        }
        svgs_esc, _ = render.render_bundle(esc_hero, check=True)
        self.assertIn(">A &amp; &lt;B&gt;<", svgs_esc["hero.svg"])

        for bad_hero, needle in (
            ({"wordmark": "W" * 40, "eyebrow": "SHORT", "headline": ["Fits."], "schematic": {"title": "LAYERS"}}, "hero.wordmark overflows left column"),
            ({"wordmark": "W" * 55, "headline": ["Fits."]}, "hero.wordmark overflows left column"),
            ({"wordmark": "OpenSSL", "eyebrow": "E" * 90, "headline": ["Fits."], "schematic": {"title": "LAYERS"}}, "hero.eyebrow overflows left column"),
            ({"wordmark": "Bad\x00Name", "headline": ["Fits."]}, "hero.wordmark contains XML-illegal"),
            ({"wordmark": "Bad\x7fName", "headline": ["Fits."]}, "hero.wordmark contains XML-illegal"),
            ({"eyebrow": "Bad\x07Eyebrow", "headline": ["Fits."]}, "hero.eyebrow contains XML-illegal"),
            ({"wordmark": 123, "headline": ["Fits."]}, "hero.wordmark must be a string"),
        ):
            errs = "\n".join(render.validate_layout({"palette": "spectral-navy", "hero": bad_hero}))
            self.assertIn(needle, errs, f"bad_hero={bad_hero!r} got {errs!r}")
            if "contains XML-illegal" in needle or "must be a string" in needle:
                with self.assertRaises(ValueError):
                    render.render_hero(bad_hero, render.PALETTES["spectral-navy"])

    def test_section_levels_h1_h2_h3_and_html_anchors(self) -> None:
        # Verify H1/H2/H3 visual hierarchy across all 4 SVG section variants and native Markdown.
        for variant in ("monograph", "ledger", "strip", "boxed"):
            heights: list[int] = []
            for level in (1, 2, 3):
                spec = {
                    "palette": "spectral-navy",
                    "sections": [
                        {
                            "variant": variant,
                            "level": level,
                            "slug": f"{variant}-h{level}",
                            "index": f"0{level}",
                            "eyebrow": "CHAPTER",
                            "title": f"Heading Level {level}",
                            "meta": f"H{level}",
                            "anchor": f"sec-{variant}-h{level}",
                        }
                    ],
                    "attribution": False,
                }
                self.assertEqual(render.validate_layout(spec), [], f"{variant} level {level}")
                svgs, md = render.render_bundle(spec, check=True)
                svg = svgs[f"section-{variant}-h{level}.svg"]
                m = re.search(r'height="(\d+)"', svg)
                self.assertIsNotNone(m)
                heights.append(int(m.group(1)))
                self.assertIn(f'<a id="sec-{variant}-h{level}"></a>', md)
            self.assertGreater(heights[0], heights[1], f"{variant} H1 should be taller than H2: {heights}")
            self.assertGreater(heights[1], heights[2], f"{variant} H2 should be taller than H3: {heights}")

        # Native section honors level 1/2/3 and optional anchor.
        self.assertEqual(render.render_section_native({"title": "Top", "level": 1}), "# Top")
        self.assertEqual(render.render_section_native({"title": "Mid", "level": 2}), "## Mid")
        self.assertEqual(render.render_section_native({"title": "Sub", "level": 3}), "### Sub")
        self.assertEqual(
            render.render_section_native({"title": "Anchored", "level": 3, "anchor": "custom-sub"}),
            '<a id="custom-sub"></a>\n\n### Anchored',
        )

        # Invalid level and anchor values fail validation and direct renderers across all variants.
        for variant in ("monograph", "ledger", "strip", "boxed", "native"):
            for bad_level in (0, 4, "1", True):
                errs = "\n".join(
                    render.validate_layout({"sections": [{"variant": variant, "title": "Bad", "level": bad_level}]})
                )
                self.assertIn("level must be 1, 2, or 3", errs, f"{variant} level={bad_level!r}")
                if variant == "native":
                    with self.assertRaises(ValueError):
                        render.render_section_native({"title": "Bad", "level": bad_level})
                else:
                    with self.assertRaises(ValueError):
                        render.render_section(
                            {"variant": variant, "title": "Bad", "level": bad_level}, render.PALETTES["spectral-navy"]
                        )
        # H1 font scale triggers overflow earlier than H2 on the same long title.
        h1_borderline = "M" * 36
        self.assertEqual(
            render.validate_layout({"sections": [{"variant": "monograph", "level": 2, "title": h1_borderline}]}),
            [],
        )
        self.assertIn(
            "title overflows 820px",
            "\n".join(render.validate_layout({"sections": [{"variant": "monograph", "level": 1, "title": h1_borderline}]})),
        )
        for bad_anchor in ("", "BadUpper", "has space", "../escape", 42):
            errs = "\n".join(
                render.validate_layout({"sections": [{"variant": "monograph", "title": "Bad", "anchor": bad_anchor}]})
            )
            self.assertIn("anchor must match", errs)

        # Anchor extraction ignores fenced code, indented code, inline backticks, HTML comments,
        # and hyphenated data-id/aria-name attributes, while resolving real HTML anchors & headings.
        extracted = render.extract_markdown_anchors(
            '```html\n<a id="inside-fence"></a>\n```\n'
            '    <a id="indented-code"></a>\n'
            'Inline `<a id="in-code"></a>` text.\n'
            '<!-- <a id="in-comment"></a> -->\n'
            '<!--\n<a id="multiline-comment"></a>\n-->\n'
            '<a data-id="not-an-id" aria-name="not-a-name" href="#x">link</a>\n'
            '<a id="real-svg-heading"></a>\n'
            '## Markdown Heading\n'
        )
        self.assertIn("real-svg-heading", extracted)
        self.assertIn("markdown-heading", extracted)
        for false_pos in ("inside-fence", "indented-code", "in-code", "in-comment", "multiline-comment", "not-an-id", "not-a-name"):
            self.assertNotIn(false_pos, extracted)

        # build_preview_html preserves real <a id="..."></a> anchors for both SVG and native sections without escaping them.
        with tempfile.TemporaryDirectory() as prev_tmp:
            prev_spec_path = Path(prev_tmp) / "spec.json"
            prev_spec_path.write_text(
                json.dumps(
                    {
                        "palette": "spectral-navy",
                        "sections": [
                            {"variant": "monograph", "level": 1, "anchor": "svg-top", "title": "SVG Top"},
                            {"variant": "native", "level": 2, "anchor": "native-mid", "title": "Native Mid"},
                        ],
                        "blocks": {
                            "blk-sec": {"type": "section", "variant": "ledger", "level": 3, "anchor": "svg-blk", "title": "SVG Block"}
                        },
                        "attribution": False,
                    }
                ),
                encoding="utf-8",
            )
            prev_html, _ = render.build_preview_html(prev_spec_path, standalone=True)
            self.assertIn('<a id="svg-top"></a>', prev_html)
            self.assertIn('<a id="native-mid"></a>', prev_html)
            self.assertIn('<a id="svg-blk"></a>', prev_html)
            self.assertNotIn("&lt;a id=", prev_html)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            readme = tmp_path / "README.md"
            readme.write_text(
                "<!-- markframe:start -->\n<!-- markframe:end -->\n\n"
                "<!-- markframe:block:arch-heading -->\n\nBody text.\n",
                encoding="utf-8",
            )
            anchor_spec = {
                "palette": "spectral-navy",
                "nav": [{"label": "Architecture", "url": "#architecture"}],
                "blocks": {
                    "arch-heading": {
                        "type": "section",
                        "variant": "monograph",
                        "level": 2,
                        "anchor": "architecture",
                        "title": "Architecture",
                    }
                },
                "attribution": False,
            }
            render.build_from_spec(
                anchor_spec,
                tmp_path / "assets",
                update_readme_path=readme,
                asset_prefix="./assets",
                check=True,
                check_links=True,
                repo_root=tmp_path,
            )
            final_md = readme.read_text(encoding="utf-8")
            self.assertIn('<a id="architecture"></a>', final_md)

    def test_dual_css_extraction_and_init_brand_discovery(self) -> None:
        # 1. Dual dark + light CSS extracts both palette_overrides and light_palette_overrides.
        dual_css = """
        :root {
          --background: #061d2e;
          --surface: #092b42;
          --text-primary: #eef5f8;
          --accent: #6ec1e4;
        }
        [data-theme="light"] {
          --background: #f5f8fa;
          --surface: #ffffff;
          --text-primary: #093754;
          --accent: #093754;
        }
        """
        dual_theme = render.extract_dual_palette_from_css(dual_css, base_palette="github-slate")
        self.assertEqual(dual_theme["palette"], "github-slate")
        self.assertEqual(dual_theme["palette_overrides"]["bg"], "#061d2e")
        self.assertEqual(dual_theme["palette_overrides"]["cyan"], "#6ec1e4")
        self.assertEqual(dual_theme["light_palette"], "warm-paper")
        self.assertEqual(dual_theme["light_palette_overrides"]["bg"], "#f5f8fa")
        self.assertEqual(dual_theme["light_palette_overrides"]["cyan"], "#093754")

        # 2. Light-only stylesheet routes into light_palette_overrides and never leaks white bg into dark mode.
        light_only_css = """
        :root {
          --background: #faf8f7;
          --surface: #ffffff;
          --text-primary: #1f1415;
          --accent: #721412;
        }
        """
        light_theme = render.extract_dual_palette_from_css(light_only_css, base_palette="github-slate")
        self.assertNotIn("palette_overrides", light_theme)
        self.assertEqual(light_theme["light_palette"], "warm-paper")
        self.assertEqual(light_theme["light_palette_overrides"]["bg"], "#faf8f7")
        self.assertEqual(light_theme["light_palette_overrides"]["cyan"], "#721412")

        # 2b. Light-first :root + partial [data-theme="dark"] keeps light tokens AND does not leak light --surface into dark.
        light_first_dual = """
        :root {
          --background: #ffffff;
          --surface: #f6f8fa;
          --text-primary: #1f2328;
          --accent: #093754;
        }
        [data-theme="dark"] {
          --background: #061d2e;
          --text-primary: #eef5f8;
          --accent: #6ec1e4;
        }
        """
        lf_theme = render.extract_dual_palette_from_css(light_first_dual, base_palette="github-slate")
        self.assertEqual(lf_theme["palette_overrides"]["bg"], "#061d2e")
        self.assertNotIn("card", lf_theme["palette_overrides"])
        self.assertEqual(lf_theme["light_palette_overrides"]["bg"], "#ffffff")
        self.assertEqual(lf_theme["light_palette_overrides"]["card"], "#f6f8fa")
        self.assertEqual(lf_theme["light_palette_overrides"]["cyan"], "#093754")

        # 2c. Explicit dual `:root, [data-theme="light"]` + `[data-theme="dark"]` keeps dark and light separate.
        explicit_dual = """
        :root, [data-theme="light"] {
          --background: #f5f8fa;
          --surface: #ffffff;
          --text-primary: #093754;
          --accent: #093754;
        }
        [data-theme="dark"] {
          --background: #061d2e;
          --surface: #092b42;
          --text-primary: #eef5f8;
          --accent: #6ec1e4;
        }
        """
        ex_theme = render.extract_dual_palette_from_css(explicit_dual, base_palette="github-slate")
        self.assertEqual(ex_theme["palette_overrides"]["bg"], "#061d2e")
        self.assertEqual(ex_theme["light_palette_overrides"]["bg"], "#f5f8fa")
        self.assertEqual(ex_theme["light_palette_overrides"]["cyan"], "#093754")

        # 2d. Dark :root + partial [data-theme="light"] never leaks dark --surface into light;
        # non-color [data-theme="light"] emits no light_palette_overrides.
        partial_light = """
        :root { --background: #061d2e; --surface: #092b42; --text-primary: #eef5f8; }
        [data-theme="light"] { --background: #ffffff; --text-primary: #093754; }
        """
        pl_theme = render.extract_dual_palette_from_css(partial_light, base_palette="github-slate")
        self.assertEqual(pl_theme["light_palette_overrides"]["bg"], "#ffffff")
        self.assertNotIn("card", pl_theme["light_palette_overrides"])

        non_color_light = """
        :root { --background: #061d2e; --text-primary: #eef5f8; }
        [data-theme="light"] { --shadow: 0 2px 8px rgba(0, 0, 0, 0.1); }
        """
        nc_theme = render.extract_dual_palette_from_css(non_color_light, base_palette="github-slate")
        self.assertEqual(nc_theme["palette_overrides"]["bg"], "#061d2e")
        self.assertNotIn("light_palette", nc_theme)

        # 2e. Hyphenated `.light-border` is NOT treated as a light theme block; unclosed `{` does not truncate colors.
        hyphen_css = ":root { --background: #061d2e; } .light-border { --border: #2d6d8e; }"
        hy_theme = render.extract_dual_palette_from_css(hyphen_css, base_palette="github-slate")
        self.assertEqual(hy_theme["palette_overrides"]["border"], "#2d6d8e")
        self.assertNotIn("light_palette", hy_theme)

        unclosed_css = ":root { --background: #061d2e"
        uc_theme = render.extract_dual_palette_from_css(unclosed_css, base_palette="github-slate")
        self.assertEqual(uc_theme["palette_overrides"]["bg"], "#061d2e")
        self.assertNotIn("light_palette", uc_theme)

        # 2f. Mismatched dual polarity presets fail cleanly.
        with self.assertRaises(ValueError):
            render.extract_dual_palette_from_css(dual_css, base_palette="warm-paper")
        with self.assertRaises(ValueError):
            render.extract_dual_palette_from_css(dual_css, base_palette="github-slate", light_palette="github-slate")

        # 3. `markframe theme --from-css ... --dual` and `markframe init` auto-discover CSS and brand/theme.json.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo_css = tmp_path / "css-repo"
            (repo_css / "brand").mkdir(parents=True)
            (repo_css / "brand" / "tokens.css").write_text(dual_css, encoding="utf-8")
            (repo_css / "README.md").write_text("# Branded Tool\n\nStays on brand.\n", encoding="utf-8")

            theme_out = tmp_path / "extracted.json"
            res_theme = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "markframe",
                    "theme",
                    "--from-css",
                    str(repo_css / "brand" / "tokens.css"),
                    "--dual",
                    "-o",
                    str(theme_out),
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("4 dark, 4 light token override(s)", res_theme.stdout)
            loaded_theme = json.loads(theme_out.read_text(encoding="utf-8"))
            self.assertEqual(loaded_theme["light_palette_overrides"]["cyan"], "#093754")

            # --light-base without --dual and invalid --light-base fail cleanly.
            bad_lb = subprocess.run(
                [sys.executable, "-m", "markframe", "theme", "--from-css", str(repo_css / "brand" / "tokens.css"), "--light-base", "warm-paper"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad_lb.returncode, 2)
            bad_lb2 = subprocess.run(
                [sys.executable, "-m", "markframe", "theme", "--from-css", str(repo_css / "brand" / "tokens.css"), "--dual", "--light-base", "github-slate"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad_lb2.returncode, 1)

            res_init = subprocess.run(
                [sys.executable, "-m", "markframe", "init", str(repo_css), "--render"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("detected repo brand CSS", res_init.stdout)
            spec_css = json.loads((repo_css / "brand" / "readme" / "spec.json").read_text(encoding="utf-8"))
            self.assertEqual(spec_css["palette_overrides"]["bg"], "#061d2e")
            self.assertEqual(spec_css["light_palette_overrides"]["cyan"], "#093754")
            self.assertTrue((repo_css / "brand" / "readme" / "hero-light.svg").is_file())

            # Explicit --from-css renders cleanly and reports extracted token counts.
            ext_css = tmp_path / "external-brand.css"
            ext_css.write_text(light_first_dual, encoding="utf-8")
            res_from_css = subprocess.run(
                [sys.executable, "-m", "markframe", "init", str(repo_css), "--force", "--from-css", str(ext_css), "--render"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("extracted brand CSS from", res_from_css.stdout)
            spec_fc = json.loads((repo_css / "brand" / "readme" / "spec.json").read_text(encoding="utf-8"))
            self.assertEqual(spec_fc["light_palette_overrides"]["card"], "#f6f8fa")

            # Auto-discover brand/theme.json takes precedence over brand/tokens.css when BOTH are present.
            repo_theme = tmp_path / "theme-repo"
            (repo_theme / "brand").mkdir(parents=True)
            (repo_theme / "brand" / "theme.json").write_text(
                json.dumps({"palette": "obsidian-emerald", "light_palette": "warm-paper"}),
                encoding="utf-8",
            )
            (repo_theme / "brand" / "tokens.css").write_text(dual_css, encoding="utf-8")
            (repo_theme / "README.md").write_text("# Shared Org Repo\n\nUses shared theme.\n", encoding="utf-8")
            res_init_theme = subprocess.run(
                [sys.executable, "-m", "markframe", "init", str(repo_theme), "--render"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("detected shared brand theme: ../theme.json", res_init_theme.stdout)
            spec_t = json.loads((repo_theme / "brand" / "readme" / "spec.json").read_text(encoding="utf-8"))
            self.assertEqual(spec_t["extends"], "../theme.json")

            # spec_out outside repo_dir skips cross-tree auto-extends.
            outside_spec_out = tmp_path / "outside" / "spec.json"
            outside_spec = render.scaffold_spec_from_repo(repo_theme, spec_out=outside_spec_out)
            self.assertNotIn("extends", outside_spec)

            # Non-Markframe brand/theme.json (e.g. Figma colors) and invalid-palette theme.json fall through to CSS.
            for bad_theme_json in ({"colors": {"brand": "#721412"}}, {"palette": "nonexistent-palette"}):
                repo_ft = tmp_path / f"fallthrough-{len(bad_theme_json)}-{next(iter(bad_theme_json))}"
                (repo_ft / "brand").mkdir(parents=True)
                (repo_ft / "brand" / "theme.json").write_text(json.dumps(bad_theme_json), encoding="utf-8")
                (repo_ft / "brand" / "tokens.css").write_text(dual_css, encoding="utf-8")
                (repo_ft / "README.md").write_text("# Fallthrough\n\nUses CSS.\n", encoding="utf-8")
                res_ft = subprocess.run(
                    [sys.executable, "-m", "markframe", "init", str(repo_ft), "--render"],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    check=True,
                )
                self.assertIn("detected repo brand CSS", res_ft.stdout)
                spec_ft = json.loads((repo_ft / "brand" / "readme" / "spec.json").read_text(encoding="utf-8"))
                self.assertNotIn("extends", spec_ft)
                self.assertEqual(spec_ft["palette_overrides"]["bg"], "#061d2e")

            # Symlinks escaping repo_dir are ignored for theme.json, tokens.css, and brand marks.
            outside_dir = tmp_path / "secret-outside"
            outside_dir.mkdir()
            (outside_dir / "theme.json").write_text(json.dumps({"palette": "obsidian-emerald"}), encoding="utf-8")
            (outside_dir / "tokens.css").write_text(dual_css, encoding="utf-8")
            (outside_dir / "mark.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><path d="M 0 0 L 32 32 Z" fill="#fff"/></svg>',
                encoding="utf-8",
            )
            repo_sym = tmp_path / "sym-repo"
            (repo_sym / "brand").mkdir(parents=True)
            (repo_sym / "README.md").write_text("# Symlink Guard\n\nNo escapes.\n", encoding="utf-8")
            (repo_sym / "brand" / "theme.json").symlink_to(outside_dir / "theme.json")
            (repo_sym / "brand" / "tokens.css").symlink_to(outside_dir / "tokens.css")
            (repo_sym / "brand" / "mark.svg").symlink_to(outside_dir / "mark.svg")
            sym_spec = render.scaffold_spec_from_repo(repo_sym, spec_out=repo_sym / "brand" / "readme" / "spec.json")
            self.assertNotIn("extends", sym_spec)
            self.assertNotIn("palette_overrides", sym_spec)
            self.assertNotIn("mark", sym_spec["hero"])

            # Mutually exclusive --extends + --from-css, missing --from-css, and binary --from-css fail cleanly.
            bad_combo = subprocess.run(
                [sys.executable, "-m", "markframe", "init", str(repo_theme), "--force", "--extends", "../theme.json", "--from-css", str(ext_css)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad_combo.returncode, 2)
            self.assertIn("cannot be combined", bad_combo.stderr)

            bad_css = subprocess.run(
                [sys.executable, "-m", "markframe", "init", str(repo_theme), "--force", "--from-css", str(tmp_path / "missing.css")],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad_css.returncode, 2)
            self.assertIn("CSS file not found", bad_css.stderr)

            bin_css = tmp_path / "binary.css"
            bin_css.write_bytes(b"\xff\xfe\x00\x01")
            bad_bin = subprocess.run(
                [sys.executable, "-m", "markframe", "init", str(repo_theme), "--force", "--from-css", str(bin_css)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad_bin.returncode, 1)
            self.assertNotIn("Traceback", bad_bin.stderr)


if __name__ == "__main__":
    unittest.main()
