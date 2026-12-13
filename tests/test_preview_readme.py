"""Tests for full-README live preview weaving (`markframe preview --readme`)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402


class TestPreviewReadme(unittest.TestCase):
    def test_preview_readme_weaves_prose_blocks_footer_and_escapes_xss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec_path = root / "spec.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "palette": "github-slate",
                        "light_palette": "warm-paper",
                        "hero": {
                            "eyebrow": "PREVIEW",
                            "headline": ["Full README Preview"],
                            "subtitle": ["Weaves real Markdown prose around SVGs."],
                        },
                        "blocks": {
                            "sec-usage": {
                                "type": "section",
                                "variant": "monograph",
                                "level": 2,
                                "index": "01",
                                "title": "Usage",
                                "anchor": "usage",
                                "accent": "cyan",
                            }
                        },
                        "attribution": "footer",
                    }
                ),
                encoding="utf-8",
            )
            readme_path = root / "README.md"
            readme_path.write_text(
                "<!-- markframe:start -->\nold top\n<!-- markframe:end -->\n\n"
                "Intro paragraph with **bold** and `code` and **bold `variant`** and [bad](javascript:alert(1)).\n\n"
                "<script>alert('xss')</script>\n\n"
                "<!-- markframe:block:sec-usage -->\n\n"
                "1. First step\n"
                "2. Second step\n\n"
                "```md\n"
                "<!-- markframe:block:sec-usage -->\n"
                "```\n\n"
                "### Deep Section\n\n"
                "Tail prose.\n\n"
                "<!-- markframe:footer:start -->\nold footer\n<!-- markframe:footer:end -->\n",
                encoding="utf-8",
            )

            html_doc, svgs = render.build_preview_html(spec_path, standalone=True, readme_path=readme_path)
            self.assertIn("hero.svg", svgs)
            self.assertIn("section-sec-usage.svg", svgs)
            self.assertIn("spec.json + README.md", html_doc)
            self.assertIn("Intro paragraph with <strong>bold</strong> and <code>code</code> and <strong>bold <code>variant</code></strong>", html_doc)
            self.assertIn('<a id="usage"></a>', html_doc)
            self.assertIn("<ol><li>First step</li><li>Second step</li></ol>", html_doc)
            self.assertIn('<h3 id="deep-section">Deep Section</h3>', html_doc)
            self.assertIn("Built with", html_doc)
            # Old placeholder text inside marker slots was replaced, while fenced marker literal stayed intact.
            self.assertNotIn("old top", html_doc)
            self.assertNotIn("old footer", html_doc)
            self.assertIn("&lt;!-- markframe:block:sec-usage --&gt;", html_doc)
            # Raw script tags and javascript: links in README prose must be neutralized.
            self.assertNotIn("<script>alert('xss')</script>", html_doc)
            self.assertIn("&lt;script&gt;alert('xss')&lt;/script&gt;", html_doc)
            self.assertNotIn("javascript:alert(1)", html_doc)

            # Live HTTP handler watches readme_path and reflects edits.
            watched = render._spec_watch_paths(spec_path, readme_path=readme_path)
            self.assertIn(readme_path.resolve(), watched)
            cache: dict[str, object] = {"version": None, "html": "", "svgs": {}}
            lock = threading.Lock()
            status, _, body = render.handle_preview_request(spec_path, "/", cache, lock, readme_path=readme_path)
            self.assertEqual(status, 200)
            self.assertIn(b"Tail prose.", body)

            # CLI --readme --export-html succeeds cleanly.
            out_html = root / "out.html"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = render.main(["preview", str(spec_path), "--readme", str(readme_path), "--export-html", str(out_html)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_html.is_file())
            self.assertIn("Tail prose.", out_html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
