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


if __name__ == "__main__":
    unittest.main()
