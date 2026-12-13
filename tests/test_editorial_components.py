"""Tests for section inline/split/kicker/lead upgrades, prose (marginalia/editorial), and list (grid/ruled)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402


class TestEditorialComponents(unittest.TestCase):
    def test_section_inline_split_kicker_and_monograph_lead(self) -> None:
        spec = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "nav": [
                {"label": "Inline", "url": "#inline-heading", "accent": "cyan"},
                {"label": "Split", "url": "#split-chapter", "accent": "teal"},
                {"label": "Kicker", "url": "#kicker-chapter", "accent": "violet"},
            ],
            "blocks": {
                "sec-inline": {
                    "type": "section",
                    "variant": "inline",
                    "level": 2,
                    "index": "01",
                    "eyebrow": "Real Markdown",
                    "meta": "TOC Native",
                    "title": "Inline Heading",
                    "lead": "Real selectable Markdown heading prefixed with a tiny dark/light SVG pill.",
                    "accent": "cyan",
                },
                "sec-inline-bar": {
                    "type": "section",
                    "variant": "inline",
                    "level": 3,
                    "title": "Bar Accent Only",
                    "accent": "teal",
                },
                "sec-split": {
                    "type": "section",
                    "variant": "split",
                    "level": 2,
                    "index": "02",
                    "eyebrow": "Registry",
                    "title": "Split Chapter",
                    "anchor": "split-chapter",
                    "lead": "Two-column editorial opener with title left and summary copy right.",
                    "accent": "teal",
                },
                "sec-kicker": {
                    "type": "section",
                    "variant": "kicker",
                    "level": 2,
                    "index": "03",
                    "eyebrow": "Agent Skill",
                    "title": "Kicker Header",
                    "meta": "SKILL.md ↗",
                    "anchor": "kicker-chapter",
                    "lead": "Pill kicker above a Georgia serif heading with a right action badge.",
                    "accent": "violet",
                },
                "sec-mono-lead": {
                    "type": "section",
                    "variant": "monograph",
                    "level": 2,
                    "index": "04",
                    "eyebrow": "Editorial",
                    "title": "Monograph With Deck",
                    "lead": "Unified chapter deck directly below the serif heading.",
                    "accent": "blue",
                },
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(spec), [])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            readme = root / "README.md"
            readme.write_text(
                "<!-- markframe:block:sec-inline -->\n\n"
                "<!-- markframe:block:sec-inline-bar -->\n\n"
                "<!-- markframe:block:sec-split -->\n\n"
                "<!-- markframe:block:sec-kicker -->\n\n"
                "<!-- markframe:block:sec-mono-lead -->\n",
                encoding="utf-8",
            )
            out_dir = root / "assets"
            render.build_from_spec(
                spec,
                out_dir,
                update_readme_path=readme,
                asset_prefix="./assets",
                check=True,
                check_links=True,
                base_dir=root,
                repo_root=root,
            )
            md = readme.read_text(encoding="utf-8")
            # Inline variant emits real selectable Markdown heading + tiny dark/light badge.
            self.assertIn("## <picture>", md)
            self.assertIn("Inline Heading", md)
            self.assertIn("<sub><strong>REAL MARKDOWN</strong> &nbsp;·&nbsp; TOC Native</sub>", md)
            self.assertIn("### <picture>", md)
            # Tiny badge dimensions (<= 64px wide, 20px tall), NOT 860px wide banner.
            inline_svg = (out_dir / "section-sec-inline.svg").read_text(encoding="utf-8")
            self.assertIn('height="20"', inline_svg)
            self.assertIn(">01<", inline_svg)
            bar_svg = (out_dir / "section-sec-inline-bar.svg").read_text(encoding="utf-8")
            self.assertIn('width="10"', bar_svg)

            # Split, kicker, monograph+lead SVGs contain deck copy and pass verify.
            self.assertIn("Two-column editorial opener", (out_dir / "section-sec-split.svg").read_text(encoding="utf-8"))
            self.assertIn("SKILL.md ↗", (out_dir / "section-sec-kicker.svg").read_text(encoding="utf-8"))
            self.assertIn("Unified chapter deck", (out_dir / "section-sec-mono-lead.svg").read_text(encoding="utf-8"))
            self.assertEqual(
                render.verify_from_spec(
                    spec, out_dir, update_readme_path=readme, asset_prefix="./assets", check=True, check_links=True, base_dir=root, repo_root=root
                ),
                [],
            )

            # Preview renders inline heading + split + kicker cleanly.
            spec_path = root / "spec.json"
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            html_doc, _ = render.build_preview_html(spec_path, standalone=True, readme_path=readme)
            self.assertIn('class="mf-inline-hdr"', html_doc)
            self.assertIn("Inline Heading", html_doc)

    def test_prose_marginalia_editorial_native_and_validation(self) -> None:
        spec = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "blocks": {
                "skill-spread": {
                    "type": "prose",
                    "variant": "marginalia",
                    "anchor": "agent-skill",
                    "index": "§ 01",
                    "eyebrow": "Agent Skill",
                    "title": "Agent Skill",
                    "note": "Standard SKILL.md for Claude Code, Cursor, Codex, and Antigravity.",
                    "badge": {
                        "label": "Enforced by CLI",
                        "value": "--check · --verify",
                        "detail": "zero external deps",
                        "accent": "teal",
                    },
                    "lead": "Encode restraint, pixel bounds, and safe SVG rules once.",
                    "body": "Clone this repository into your agent skills folder and ask it to frame any README.",
                    "points": [
                        {"label": "Layout restraint", "text": "Solid headlines, thin hairlines, zero badge soup.", "accent": "cyan"},
                        {"label": "Pixel bounds", "text": "Deterministic glyph checks across macOS, Linux, Windows.", "accent": "teal"},
                    ],
                    "caption": "Self-hosted dark and light SVGs",
                    "copy_fallback": True,
                },
                "intro-editorial": {
                    "type": "prose",
                    "variant": "editorial",
                    "index": "02",
                    "eyebrow": "Philosophy",
                    "title": "Zero External Servers",
                    "lead": "Every visual ships inside your repository with zero runtime flakiness.",
                    "body": "No badge server rate limits, no broken third-party embeds, no external CSS.",
                },
                "plain-native": {
                    "type": "prose",
                    "variant": "native",
                    "title": "Native Fallback",
                    "lead": "Pure Markdown.",
                    "points": [{"label": "Clean", "text": "Zero SVGs emitted."}],
                },
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(spec), [])
        svgs, _ = render.render_bundle(spec, check=True)
        self.assertIn("prose-skill-spread.svg", svgs)
        self.assertIn("prose-skill-spread-light.svg", svgs)
        self.assertIn("prose-intro-editorial.svg", svgs)
        self.assertNotIn("prose-plain-native.svg", svgs)
        self.assertIn("--check · --verify", svgs["prose-skill-spread.svg"])
        self.assertIn("Layout restraint", svgs["prose-skill-spread.svg"])

        snippets = render.render_block_snippets(spec)
        self.assertIn('<a id="agent-skill"></a>', snippets["skill-spread"])
        self.assertIn("<summary>Copy text</summary>", snippets["skill-spread"])
        self.assertIn("### Native Fallback", snippets["plain-native"])

        # Validation rejects empty prose and unsafe URLs.
        errs_empty = render.validate_layout({"prose": {"variant": "marginalia"}})
        self.assertTrue(any("requires at least one" in e for e in errs_empty))
        errs_url = render.validate_layout({"prose": {"title": "Hi", "url": "javascript:alert(1)"}})
        self.assertTrue(any("disallowed" in e for e in errs_url))

    def test_list_grid_ruled_native_and_validation(self) -> None:
        items = [
            {"title": "Layout Restraint", "text": "Solid headlines and crisp structural hairlines.", "tag": "STYLE", "accent": "cyan"},
            {"title": "Pixel Bounds", "text": "Cross-platform glyph metrics enforced in --check.", "tag": "--check", "accent": "teal"},
            {"title": "Bento Pairing", "text": "width=48.8% + &nbsp; prevents awkward desktop wrap.", "tag": "GRID", "accent": "blue"},
            {"title": "XML Safety Gate", "text": "Blocks scripts, foreignObject, and inline handlers.", "tag": "SAFE", "accent": "violet"},
        ]
        spec = {
            "palette": "spectral-navy",
            "light_palette": "warm-paper",
            "blocks": {
                "grid-rules": {
                    "type": "list",
                    "variant": "grid",
                    "eyebrow": "Guarantees",
                    "meta": "4 RULES",
                    "items": items,
                    "copy_fallback": True,
                },
                "ruled-rules": {
                    "type": "list",
                    "variant": "ruled",
                    "items": items,
                },
                "native-rules": {
                    "type": "list",
                    "variant": "native",
                    "title": "Core Rules",
                    "items": items[:2],
                },
            },
            "attribution": False,
        }
        self.assertEqual(render.validate_layout(spec), [])
        svgs, _ = render.render_bundle(spec, check=True)
        self.assertIn("list-grid-rules.svg", svgs)
        self.assertIn("list-grid-rules-light.svg", svgs)
        self.assertIn("list-ruled-rules.svg", svgs)
        self.assertNotIn("list-native-rules.svg", svgs)
        self.assertIn("Layout Restraint", svgs["list-grid-rules.svg"])
        self.assertIn("--check", svgs["list-ruled-rules.svg"])

        snippets = render.render_block_snippets(spec)
        self.assertIn("<summary>Copy list</summary>", snippets["grid-rules"])
        self.assertIn("- **Layout Restraint**", snippets["native-rules"])

        # Validation enforces item count bounds and schema parity.
        errs_too_few = render.validate_layout({"list": {"variant": "grid", "items": [{"title": "Only one"}]}})
        self.assertTrue(any("2 to 6" in e for e in errs_too_few))

        schema = json.loads((ROOT / "spec.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(set(schema["$defs"]["proseVariant"]["enum"]), set(render.PROSE_VARIANTS))
        self.assertEqual(set(schema["$defs"]["listVariant"]["enum"]), set(render.LIST_VARIANTS))


if __name__ == "__main__":
    unittest.main()
