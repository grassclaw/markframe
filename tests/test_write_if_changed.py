"""Tests for write-if-changed optimization avoiding unnecessary mtime churn."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402


class TestWriteIfChanged(unittest.TestCase):
    def test_second_identical_render_preserves_file_mtimes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "assets"
            readme = root / "README.md"
            readme.write_text("# Demo\n\nBody.\n", encoding="utf-8")
            spec = {
                "palette": "github-slate",
                "light_palette": "warm-paper",
                "hero": {
                    "eyebrow": "PERF",
                    "headline": ["Idempotent Writes"],
                    "subtitle": ["Skips disk writes when bytes match."],
                },
            }
            written1 = render.build_from_spec(
                spec, out_dir, update_readme_path=readme, asset_prefix="./assets", check=True, base_dir=root
            )
            self.assertEqual(len(written1), 2)

            hero_svg = out_dir / "hero.svg"
            sentinel_ns = 1_700_000_000_000_000_000
            os.utime(hero_svg, ns=(sentinel_ns, sentinel_ns))
            os.utime(readme, ns=(sentinel_ns, sentinel_ns))

            # Identical second render skips writing and leaves mtimes untouched.
            written2 = render.build_from_spec(
                spec, out_dir, update_readme_path=readme, asset_prefix="./assets", check=True, base_dir=root
            )
            self.assertEqual(len(written2), 2)
            self.assertEqual(hero_svg.stat().st_mtime_ns, sentinel_ns)
            self.assertEqual(readme.stat().st_mtime_ns, sentinel_ns)

            # Changing content updates the file and advances mtime.
            spec_changed = {
                **spec,
                "hero": {**spec["hero"], "headline": ["Updated Title"]},
            }
            render.build_from_spec(
                spec_changed, out_dir, update_readme_path=readme, asset_prefix="./assets", check=True, base_dir=root
            )
            self.assertNotEqual(hero_svg.stat().st_mtime_ns, sentinel_ns)
            self.assertIn("Updated Title", hero_svg.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
