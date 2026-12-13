"""Tests for light-mode hero.mark lockup overrides (light_svg_file, light_fill, light_tile_*)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402


class TestHeroLightLockup(unittest.TestCase):
    def test_light_svg_file_and_tile_overrides_render_distinct_hero_pair(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assets = root / "assets"
            assets.mkdir()
            dark_mark = assets / "logo-dark.svg"
            light_mark = assets / "logo-light.svg"
            dark_mark.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                '<path d="M4 4h24v24H4z" fill="#f8fafc"/>'
                "</svg>",
                encoding="utf-8",
            )
            light_mark.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                '<circle cx="16" cy="16" r="12" fill="#1e293b"/>'
                "</svg>",
                encoding="utf-8",
            )
            spec_path = root / "spec.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "palette": "github-slate",
                        "light_palette": "warm-paper",
                        "hero": {
                            "wordmark": "LockupDemo",
                            "eyebrow": "DUAL MODE",
                            "headline": ["Crisp Marks Everywhere"],
                            "subtitle": ["Separate dark and light emblem tiles."],
                            "mark": {
                                "svg_file": "./assets/logo-dark.svg",
                                "light_svg_file": "./assets/logo-light.svg",
                                "preserve_colors": True,
                                "tile_from": "#1e293b",
                                "tile_to": "#0f172a",
                                "tile_border": "#334155",
                                "light_tile_from": "#ffffff",
                                "light_tile_to": "#f1f5f9",
                                "light_tile_border": "#cbd5e1",
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            loaded = render.load_spec(spec_path)
            render.build_from_spec(loaded, assets, check=True, clean=True, base_dir=root)

            dark_svg = (assets / "hero.svg").read_text(encoding="utf-8")
            light_svg = (assets / "hero-light.svg").read_text(encoding="utf-8")

            self.assertIn("#f8fafc", dark_svg)
            self.assertIn("#1e293b", dark_svg)
            self.assertNotIn('r="12"', dark_svg)

            self.assertIn('r="12"', light_svg)
            self.assertIn("#ffffff", light_svg)
            self.assertIn("#f1f5f9", light_svg)
            self.assertIn("#cbd5e1", light_svg)

            # Both source marks stay protected from --clean and --verify orphan detection.
            self.assertTrue(dark_mark.is_file())
            self.assertTrue(light_mark.is_file())
            self.assertEqual(render.verify_from_spec(loaded, assets, check=True, base_dir=root), [])

            # Preview watch list tracks both svg_file and light_svg_file.
            watched = render._spec_watch_paths(spec_path)
            self.assertIn(dark_mark.resolve(), watched)
            self.assertIn(light_mark.resolve(), watched)

    def test_light_fill_override_and_unsafe_light_svg_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec_monochrome = {
                "palette": "github-slate",
                "light_palette": "warm-paper",
                "hero": {
                    "wordmark": "Mono",
                    "eyebrow": "TEST",
                    "headline": ["Light Fill Override"],
                    "mark": {
                        "view_box": "0 0 24 24",
                        "path": "M4 4h16v16H4z",
                        "fill": "#ffffff",
                        "light_fill": "#0f172a",
                    },
                },
            }
            svgs, _ = render.render_bundle(spec_monochrome, check=True, base_dir=root)
            self.assertIn('fill="#ffffff"', svgs["hero.svg"])
            self.assertIn('fill="#0f172a"', svgs["hero-light.svg"])

            bad_light = root / "evil.svg"
            bad_light.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><script>alert(1)</script></svg>',
                encoding="utf-8",
            )
            bad_spec = {
                "palette": "github-slate",
                "light_palette": "warm-paper",
                "hero": {
                    "headline": ["Unsafe Light SVG"],
                    "mark": {
                        "view_box": "0 0 16 16",
                        "path": "M2 2h12v12H2z",
                        "light_svg_file": str(bad_light),
                    },
                },
            }
            with self.assertRaises(ValueError):
                render.render_bundle(bad_spec, check=True, base_dir=root)

    def test_extends_clears_stale_light_svg_file_and_whitespace_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "parent-dark.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M1 1h14v14H1z"/></svg>',
                encoding="utf-8",
            )
            (root / "parent-light.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M2 2h12v12H2z"/></svg>',
                encoding="utf-8",
            )
            parent = root / "theme.json"
            parent.write_text(
                json.dumps(
                    {
                        "palette": "github-slate",
                        "light_palette": "warm-paper",
                        "hero": {
                            "mark": {
                                "svg_file": "./parent-dark.svg",
                                "light_svg_file": "./parent-light.svg",
                                "preserve_colors": True,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            # Child switches to inline path -> inherited light_svg_file must be cleared.
            child_inline = root / "child-inline.json"
            child_inline.write_text(
                json.dumps(
                    {
                        "extends": "./theme.json",
                        "hero": {
                            "headline": ["Inline Child"],
                            "mark": {"view_box": "0 0 16 16", "path": "M3 3h10v10H3z"},
                        },
                    }
                ),
                encoding="utf-8",
            )
            merged_inline = render.load_spec(child_inline)
            self.assertNotIn("light_svg_file", merged_inline["hero"]["mark"])
            self.assertNotIn("svg_file", merged_inline["hero"]["mark"])

            # Whitespace-only light_svg_file must NOT be turned into a directory path by load_spec.
            ws_spec = root / "ws.json"
            ws_spec.write_text(
                json.dumps(
                    {
                        "palette": "github-slate",
                        "hero": {
                            "headline": ["Whitespace"],
                            "mark": {
                                "view_box": "0 0 16 16",
                                "path": "M1 1h14v14H1z",
                                "light_svg_file": "   ",
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            loaded_ws = render.load_spec(ws_spec)
            errs = render.validate_layout(loaded_ws)
            self.assertTrue(any("light_svg_file" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
