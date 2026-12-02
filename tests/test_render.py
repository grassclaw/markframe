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


if __name__ == "__main__":
    unittest.main()
