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
