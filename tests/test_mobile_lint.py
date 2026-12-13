"""Tests for mobile readability lint warnings (`warn_mobile_readability` / `--warn-mobile`)."""

from __future__ import annotations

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


class TestMobileReadabilityLint(unittest.TestCase):
    def test_warns_on_dense_mobile_modules_and_stays_silent_on_compact_specs(self) -> None:
        dense_spec = {
            "palette": "github-slate",
            "hero": {"eyebrow": "TEST", "headline": ["Dense Demo"]},
            "diagram": {
                "variant": "schematic",
                "nodes": [{"title": f"N{i}"} for i in range(5)],
            },
            "stats": {
                "items": [{"label": f"M{i}", "value": f"{i}x"} for i in range(5)],
            },
            "blocks": {
                "wide-table": {
                    "type": "table",
                    "variant": "booktabs",
                    "columns": [{"label": c} for c in ("A", "B", "C", "D")],
                    "rows": [["1", "2", "3", "4"]],
                },
                "split-code": {
                    "type": "code",
                    "variant": "split",
                    "left": {"label": "Before", "lines": ["a = 1"]},
                    "right": {"label": "After", "lines": ["a = 2"]},
                },
            },
        }
        warnings = render.warn_mobile_readability(dense_spec)
        self.assertTrue(any("diagram:" in w and "5-node" in w for w in warnings))
        self.assertTrue(any("stats:" in w and "5-item" in w for w in warnings))
        self.assertTrue(any("blocks.wide-table:" in w and "copy_fallback" in w for w in warnings))
        self.assertTrue(any("blocks.split-code:" in w and "copy_fallback" in w for w in warnings))

        compact_spec = {
            "palette": "github-slate",
            "hero": {"eyebrow": "TEST", "headline": ["Compact Demo"]},
            "diagram": {
                "variant": "schematic",
                "nodes": [{"title": "In"}, {"title": "Core"}, {"title": "Out"}],
            },
            "blocks": {
                "ok-table": {
                    "type": "table",
                    "variant": "booktabs",
                    "copy_fallback": True,
                    "columns": [{"label": c} for c in ("A", "B", "C", "D")],
                    "rows": [["1", "2", "3", "4"]],
                }
            },
        }
        self.assertEqual(render.warn_mobile_readability(compact_spec), [])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sp = root / "spec.json"
            sp.write_text(json.dumps(dense_spec), encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                rc = render.main([str(sp), "-o", str(root / "assets"), "--check", "--warn-mobile"])
            self.assertEqual(rc, 0)
            self.assertIn("warning: diagram:", err.getvalue())
            self.assertIn("warning: blocks.wide-table:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
