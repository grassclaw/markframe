"""Tests for WCAG AA contrast gating, hue-preserving auto-fix, and SVG palette extraction."""

from __future__ import annotations

import colorsys
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402


def _hex_hue(hex_color: str) -> float:
    r = int(hex_color[1:3], 16) / 255.0
    g = int(hex_color[3:5], 16) / 255.0
    b = int(hex_color[5:7], 16) / 255.0
    h, _, _ = colorsys.rgb_to_hls(r, g, b)
    return h


def _hue_delta(h1: float, h2: float) -> float:
    diff = abs(h1 - h2)
    return min(diff, 1.0 - diff)


class TestContrastAndSvgTheme(unittest.TestCase):
    def test_contrast_ratio_and_hue_preserving_adjust(self) -> None:
        self.assertAlmostEqual(render.contrast_ratio("#000000", "#ffffff"), 21.0, places=2)
        self.assertAlmostEqual(render.contrast_ratio("#ffffff", "#000000"), 21.0, places=2)
        self.assertAlmostEqual(render.contrast_ratio("#123456", "#123456"), 1.0, places=4)

        # Dark crimson (#721412) on dark surfaces fails AA and must lift inside the red hue family.
        dark_surfaces = ("#0d1117", "#161b22", "#1c222b", "#212834")
        self.assertLess(render.contrast_ratio("#721412", "#212834"), 4.5)
        lifted = render.adjust_color_for_contrast("#721412", dark_surfaces, min_ratio=4.5, prefer_lighter=True)
        for surf in dark_surfaces:
            self.assertGreaterEqual(render.contrast_ratio(lifted, surf), 4.5)
        self.assertLess(_hue_delta(_hex_hue("#721412"), _hex_hue(lifted)), 0.03)

        # Bright cyan (#67e8f9) on light paper fails AA and must darken inside the cyan hue family.
        light_surfaces = ("#f6f8fa", "#ffffff", "#eef2f6", "#e6ecf2")
        self.assertLess(render.contrast_ratio("#67e8f9", "#ffffff"), 4.5)
        darkened = render.adjust_color_for_contrast("#67e8f9", light_surfaces, min_ratio=4.5, prefer_lighter=False)
        for surf in light_surfaces:
            self.assertGreaterEqual(render.contrast_ratio(darkened, surf), 4.5)
        self.assertLess(_hue_delta(_hex_hue("#67e8f9"), _hex_hue(darkened)), 0.03)

    def test_validate_and_fix_theme_contrast_dual_mode(self) -> None:
        bad_theme = {
            "palette": "github-slate",
            "palette_overrides": {"cyan": "#223344", "dim": "#333b48"},
            "light_palette": "warm-paper",
            "light_palette_overrides": {"cyan": "#a5f3fc", "dim": "#cbd5e1"},
        }
        errors = render.validate_spec_contrast(bad_theme, min_ratio=4.5)
        self.assertTrue(any("palette.cyan" in e for e in errors))
        self.assertTrue(any("light_palette.cyan" in e for e in errors))

        fixed = render.fix_theme_contrast(bad_theme, min_ratio=4.5)
        self.assertEqual(render.validate_spec_contrast(fixed, min_ratio=4.5), [])

    def test_extract_dual_palette_from_svg_and_reject_unsafe(self) -> None:
        brand_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
            "<defs><linearGradient id=\"g1\">"
            '<stop offset="0%" stop-color="#8b1e24"/>'
            '<stop offset="100%" stop-color="#1d6fa5"/>'
            "</linearGradient></defs>"
            '<rect width="64" height="64" fill="#ffffff"/>'
            '<path d="M4 4h56v56H4z" fill="#8b1e24"/>'
            '<circle cx="32" cy="32" r="14" style="stroke:#2e8b57;fill:none"/>'
            "</svg>"
        )
        dual = render.extract_dual_palette_from_svg(brand_svg, base_palette="github-slate", light_palette="warm-paper")
        self.assertEqual(dual["palette"], "github-slate")
        self.assertEqual(dual["light_palette"], "warm-paper")
        self.assertIn("cyan", dual["palette_overrides"])
        self.assertIn("cyan", dual["light_palette_overrides"])
        self.assertEqual(render.validate_spec_contrast(dual, min_ratio=4.5), [])
        # Primary extracted hue (crimson #8b1e24) stays crimson-hued on both dark and light modes.
        self.assertLess(_hue_delta(_hex_hue("#8b1e24"), _hex_hue(dual["palette_overrides"]["cyan"])), 0.05)
        self.assertLess(_hue_delta(_hex_hue("#8b1e24"), _hex_hue(dual["light_palette_overrides"]["cyan"])), 0.05)

        single = render.extract_palette_from_svg(brand_svg, base_palette="spectral-navy")
        self.assertEqual(render.validate_spec_contrast(single, min_ratio=4.5), [])

        unsafe_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            "<script>alert(1)</script><rect width='32' height='32' fill='#cc0000'/></svg>"
        )
        with self.assertRaises(ValueError):
            render.extract_dual_palette_from_svg(unsafe_svg)

    def test_cli_theme_from_svg_check_fix_and_render_contrast_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            svg_path = root / "logo.svg"
            svg_path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
                '<path d="M8 8h48v48H8z" fill="#721412"/>'
                '<circle cx="32" cy="32" r="10" fill="#1e6f5c"/>'
                "</svg>",
                encoding="utf-8",
            )
            theme_out = root / "brand" / "theme.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = render.main(
                    [
                        "theme",
                        "--from-svg",
                        str(svg_path),
                        "--dual",
                        "--base",
                        "github-slate",
                        "--check-contrast",
                        "-o",
                        str(theme_out),
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertTrue(theme_out.is_file())

            # Check passes on the generated AA theme.
            with contextlib.redirect_stdout(io.StringIO()):
                rc_ok = render.main(["theme", "--check", str(theme_out)])
            self.assertEqual(rc_ok, 0)

            # Create a spec extending a failing theme with a relative svg_file and verify
            # --check fails, then --fix-contrast preserves extends + relative svg_file!
            bad_theme = root / "brand" / "bad.json"
            bad_theme.write_text(
                json.dumps(
                    {
                        "palette": "github-slate",
                        "palette_overrides": {"cyan": "#20242c"},
                        "light_palette": "warm-paper",
                    }
                ),
                encoding="utf-8",
            )
            spec_path = root / "spec.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "extends": "./brand/bad.json",
                        "hero": {
                            "eyebrow": "TEST",
                            "headline": ["ContrastDemo"],
                            "subtitle": ["Checks AA tokens"],
                            "mark": {"svg_file": "./logo.svg"},
                        },
                    }
                ),
                encoding="utf-8",
            )

            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_fail = render.main(["theme", "--check", str(spec_path)])
            self.assertEqual(rc_fail, 1)
            self.assertIn("contrast check failed", err_buf.getvalue())

            # Render with --check-contrast rejects the bad spec.
            err_buf2 = io.StringIO()
            with contextlib.redirect_stderr(err_buf2):
                rc_render_fail = render.main(
                    [str(spec_path), "-o", str(root / "assets"), "--check", "--check-contrast"]
                )
            self.assertEqual(rc_render_fail, 1)
            self.assertIn("contrast check failed", err_buf2.getvalue())

            # Fix contrast preserves extends and relative svg_file path.
            fixed_spec = root / "spec.fixed.json"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_fix = render.main(
                    ["theme", "--check", str(spec_path), "--fix-contrast", "-o", str(fixed_spec)]
                )
            self.assertEqual(rc_fix, 0)
            fixed_raw = json.loads(fixed_spec.read_text(encoding="utf-8"))
            self.assertEqual(fixed_raw["extends"], "./brand/bad.json")
            self.assertEqual(fixed_raw["hero"]["mark"]["svg_file"], "./logo.svg")

            with contextlib.redirect_stdout(io.StringIO()):
                rc_render_ok = render.main(
                    [str(fixed_spec), "-o", str(root / "assets"), "--check", "--check-contrast"]
                )
            self.assertEqual(rc_render_ok, 0)
            with contextlib.redirect_stdout(io.StringIO()):
                rc_verify_ok = render.main(
                    [str(fixed_spec), "-o", str(root / "assets"), "--verify", "--check-contrast"]
                )
            self.assertEqual(rc_verify_ok, 0)

    def test_init_auto_extracts_chromatic_svg_palette(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "crimson-kit"
            (repo / "assets").mkdir(parents=True)
            (repo / "README.md").write_text(
                "# CrimsonKit\n\nFast vector tooling for markdown repositories.\n\n## Install\n\nRun it.\n",
                encoding="utf-8",
            )
            (repo / "assets" / "logo.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
                '<path d="M6 6h52v52H6z" fill="#9b1c1c"/>'
                "</svg>",
                encoding="utf-8",
            )
            spec = render.scaffold_spec_from_repo(repo)
            self.assertIn("palette_overrides", spec)
            self.assertIn("light_palette_overrides", spec)
            self.assertEqual(render.validate_spec_contrast(spec, min_ratio=4.5), [])
            self.assertLess(_hue_delta(_hex_hue("#9b1c1c"), _hex_hue(spec["palette_overrides"]["cyan"])), 0.05)

    def test_contrast_guard_edge_cases_light_overrides_extends_and_unfixable(self) -> None:
        # Blocker 3: light_palette_overrides without light_palette must still be checked and fixed.
        light_only_ov = {
            "palette": "github-slate",
            "light_palette_overrides": {"cyan": "#fefefe", "fg": "#faf8f5"},
        }
        errs = render.validate_spec_contrast(light_only_ov, min_ratio=4.5)
        self.assertTrue(any("light_palette.fg" in e for e in errs))
        fixed_lo = render.fix_theme_contrast(light_only_ov, min_ratio=4.5)
        self.assertEqual(render.validate_spec_contrast(fixed_lo, min_ratio=4.5), [])

        # Blocker 4a: unknown palette raises ValueError (never uncaught KeyError).
        with self.assertRaises(ValueError):
            render.fix_theme_contrast({"palette": "bogus"})

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Blocker 4b: child extending a parent with failing fg must keep its preset-equal fg override.
            parent = root / "parent.json"
            parent.write_text(
                json.dumps(
                    {
                        "palette": "github-slate",
                        "palette_overrides": {"fg": "#161b22", "cyan": "#20242c"},
                    }
                ),
                encoding="utf-8",
            )
            child = root / "child.json"
            child.write_text(
                json.dumps(
                    {
                        "extends": "./parent.json",
                        "palette_overrides": {"fg": "#f0f6fc"},
                    }
                ),
                encoding="utf-8",
            )
            fixed_child = root / "child.fixed.json"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_fix = render.main(["theme", "--check", str(child), "--fix-contrast", "-o", str(fixed_child)])
            self.assertEqual(rc_fix, 0)
            with contextlib.redirect_stdout(io.StringIO()):
                rc_recheck = render.main(["theme", "--check", str(fixed_child)])
            self.assertEqual(rc_recheck, 0)

            # Blocker 4c: mathematically unfixable mid-gray surface fails closed (exit 1).
            unfixable = root / "midgray.json"
            unfixable.write_text(
                json.dumps({"palette": "github-slate", "palette_overrides": {"chip": "#777777"}}),
                encoding="utf-8",
            )
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_unfix = render.main(["theme", "--check", str(unfixable), "--fix-contrast"])
            self.assertEqual(rc_unfix, 1)
            self.assertIn("still fails after --fix-contrast", err_buf.getvalue())

            # Nit: SVG <style> rules and !important named colors extract cleanly.
            styled_svg = (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                "<style>.a { fill: crimson !important; }</style>"
                '<rect class="a" width="32" height="32"/>'
                "</svg>"
            )
            dual = render.extract_dual_palette_from_svg(styled_svg, base_palette="github-slate")
            self.assertEqual(render.validate_spec_contrast(dual, min_ratio=4.5), [])
            self.assertLess(_hue_delta(_hex_hue("#dc143c"), _hex_hue(dual["palette_overrides"]["cyan"])), 0.05)


if __name__ == "__main__":
    unittest.main()
