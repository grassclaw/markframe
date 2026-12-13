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
            # Inline eyebrow escapes ampersand in lowercase after uppercasing.
            md_amp = render.render_section_inline_md(
                {"variant": "inline", "title": "Showcase", "eyebrow": "Before & After", "meta": "A & B"},
                "<img/>",
            )
            self.assertIn("<sub><strong>BEFORE &amp; AFTER</strong> &nbsp;·&nbsp; A &amp; B</sub>", md_amp)
            self.assertNotIn("&AMP;", md_amp)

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
        self.assertEqual(set(schema["$defs"]["sectionVariant"]["enum"]), set(render.SECTION_VARIANTS))
        self.assertEqual(set(schema["$defs"]["proseVariant"]["enum"]), set(render.PROSE_VARIANTS))
        self.assertEqual(set(schema["$defs"]["listVariant"]["enum"]), set(render.LIST_VARIANTS))

    def test_section_split_empty_lead_and_meta_font_bounds(self) -> None:
        # Blocker 1: empty lead must still validate meta fallback, and measure at rendered 13px font size.
        for empty_lead in ("", "   ", []):
            errs = render.validate_layout(
                {
                    "sections": [
                        {
                            "variant": "split",
                            "level": 2,
                            "title": "Split Title",
                            "lead": empty_lead,
                            "meta": "W" * 100,
                        }
                    ]
                }
            )
            self.assertTrue(any("meta overflows split right column" in e for e in errs), f"failed for lead={empty_lead!r}: {errs}")

        # Construct a meta string that would fit at 12.5px (<= 516px) yet overflows at 13.0px (> 516px).
        n = 1
        while render.measure_text_px("a" * n, 13.0, family="sans") <= 516:
            n += 1
        borderline = "a" * n
        self.assertLessEqual(render.measure_text_px(borderline, 12.5, family="sans"), 516)
        self.assertGreater(render.measure_text_px(borderline, 13.0, family="sans"), 516)
        errs_13 = render.validate_layout(
            {"sections": [{"variant": "split", "level": 2, "title": "Split Title", "meta": borderline}]}
        )
        self.assertTrue(any("meta overflows split right column" in e for e in errs_13), errs_13)

    def test_list_solo_eyebrow_and_meta_overflow_rejected(self) -> None:
        # Blocker 2: solo eyebrow and solo meta must be validated against LIST_WIDTH (820px).
        items = [{"title": "One"}, {"title": "Two"}]
        errs_eb = render.validate_layout({"list": {"variant": "grid", "eyebrow": "E" * 140, "items": items}})
        self.assertTrue(any("eyebrow overflows 820px" in e for e in errs_eb), errs_eb)
        errs_meta = render.validate_layout({"list": {"variant": "grid", "meta": "M" * 140, "items": items}})
        self.assertTrue(any("meta overflows 820px" in e for e in errs_meta), errs_meta)

    def test_list_grid_index_does_not_collide_with_title(self) -> None:
        # Blocker 3: grid index must stay <= 24px so it never overlaps title at x = cx + 28.
        errs_wide = render.validate_layout(
            {
                "list": {
                    "variant": "grid",
                    "items": [{"index": "§ 01", "title": "Alpha"}, {"index": "02", "title": "Beta"}],
                }
            }
        )
        self.assertTrue(any("index overflows 24px" in e for e in errs_wide), errs_wide)
        errs_ok = render.validate_layout(
            {
                "list": {
                    "variant": "grid",
                    "items": [{"index": "01", "title": "Alpha"}, {"index": "02", "title": "Beta"}],
                }
            }
        )
        self.assertEqual(errs_ok, [])

    def test_prose_and_list_copy_fallback_omits_duplicate_anchor(self) -> None:
        # Blocker 4: copy_fallback must not duplicate <a id="..."></a> in README or preview HTML.
        spec = {
            "palette": "spectral-navy",
            "blocks": {
                "p": {
                    "type": "prose",
                    "variant": "marginalia",
                    "anchor": "prose-anchor",
                    "eyebrow": "Agent Skill",
                    "title": "Overview",
                    "lead": "Concise summary.",
                    "copy_fallback": True,
                },
                "l": {
                    "type": "list",
                    "variant": "grid",
                    "anchor": "list-anchor",
                    "title": "Rules",
                    "items": [{"title": "First"}, {"title": "Second"}],
                    "copy_fallback": True,
                },
            },
            "attribution": False,
        }
        snippets = render.render_block_snippets(spec)
        self.assertEqual(snippets["p"].count('id="prose-anchor"'), 1)
        self.assertEqual(snippets["l"].count('id="list-anchor"'), 1)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec_path = root / "spec.json"
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            readme = root / "README.md"
            readme.write_text("<!-- markframe:block:p -->\n\n<!-- markframe:block:l -->\n", encoding="utf-8")
            render.build_from_spec(
                spec, root / "assets", update_readme_path=readme, asset_prefix="./assets", check=True, base_dir=root, repo_root=root
            )
            md = readme.read_text(encoding="utf-8")
            self.assertEqual(md.count('id="prose-anchor"'), 1)
            self.assertEqual(md.count('id="list-anchor"'), 1)
            html_doc, _ = render.build_preview_html(spec_path, standalone=True, readme_path=readme)
            self.assertEqual(html_doc.count('id="prose-anchor"'), 1)
            self.assertEqual(html_doc.count('id="list-anchor"'), 1)

    def test_preview_prose_native_and_fallback_renders_bold_eyebrow(self) -> None:
        # Blocker 5: prose native eyebrow must use Markdown bold inside <sub> so preview does not escape <strong>.
        md_native = render.render_prose_native({"eyebrow": "Agent Skill", "title": "Skill", "lead": "Short."})
        self.assertIn("<sub>**AGENT SKILL**</sub>", md_native)
        self.assertNotIn("<strong>", md_native)

        spec = {
            "palette": "spectral-navy",
            "blocks": {
                "p-svg": {
                    "type": "prose",
                    "variant": "marginalia",
                    "eyebrow": "Agent Skill",
                    "title": "Skill",
                    "lead": "Short.",
                    "copy_fallback": True,
                },
                "p-nat": {
                    "type": "prose",
                    "variant": "native",
                    "eyebrow": "Native Notes",
                    "title": "Notes",
                    "lead": "Plain.",
                },
            },
            "attribution": False,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec_path = root / "spec.json"
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            readme = root / "README.md"
            readme.write_text("<!-- markframe:block:p-svg -->\n\n<!-- markframe:block:p-nat -->\n", encoding="utf-8")
            render.build_from_spec(
                spec, root / "assets", update_readme_path=readme, asset_prefix="./assets", check=True, base_dir=root, repo_root=root
            )
            html_doc, _ = render.build_preview_html(spec_path, standalone=True, readme_path=readme)
            self.assertNotIn("&lt;strong&gt;", html_doc)
            self.assertIn("<strong>AGENT SKILL</strong>", html_doc)
            self.assertIn("<strong>NATIVE NOTES</strong>", html_doc)

    def test_list_native_tag_escapes_backticks_and_angle_brackets(self) -> None:
        # Blocker 6: item.tag must use _md_code_span so backticks cannot break out and >= stays literal.
        payload = "x` **injected** [link](https://evil.test) `y"
        md_out = render.render_list_native(
            {
                "items": [
                    {"title": "Breakout", "text": "Safe.", "tag": payload},
                    {"title": "Contrast", "text": "AA threshold.", "tag": "a >= 4.5"},
                ]
            }
        )
        self.assertIn(f"(``{payload}``)", md_out)
        self.assertIn("(`a >= 4.5`)", md_out)
        self.assertNotIn("&gt;", md_out)
        preview_html = render._render_preview_native_md(md_out)
        self.assertNotIn('href="https://evil.test"', preview_html)
        self.assertIn("<code>a &gt;= 4.5</code>", preview_html)
        self.assertNotIn("&amp;gt;", preview_html)

    def test_direct_render_rejects_nested_control_chars_and_derive_prose_alt_non_str(self) -> None:
        # Blocker 7: derive_prose_alt tolerates non-string lead items; direct renderers reject nested XML control chars.
        self.assertEqual(render.derive_prose_alt({"lead": [123, "ok"]}), "123 ok")
        palette = render.PALETTES["spectral-navy"]
        with self.assertRaises(ValueError):
            render.render_section_svg(
                {"variant": "inline", "title": "T", "index": "01\x00"},
                palette,
                sans=render.SANS,
                serif=render.SERIF,
                mono=render.MONO,
                measure_fn=render.measure_text_px,
                color_fn=render.color_of,
                esc_fn=render.esc,
            )
        with self.assertRaises(ValueError):
            render.render_section_svg(
                {"variant": "monograph", "title": "T", "lead": "bad\x00lead"},
                palette,
                sans=render.SANS,
                serif=render.SERIF,
                mono=render.MONO,
                measure_fn=render.measure_text_px,
                color_fn=render.color_of,
                esc_fn=render.esc,
            )
        with self.assertRaises(ValueError):
            render.render_section_native({"title": "T", "lead": ["ok", "bad\x07"]})
        with self.assertRaises(ValueError):
            render.render_section_inline_md({"title": "T", "lead": "bad\x00"}, "<img/>")
        for bad_prose in (
            {"title": "T", "note": "bad\x00"},
            {"title": "T", "body": ["bad\x0b"]},
            {"title": "T", "badge": {"value": "bad\x00"}},
            {"title": "T", "points": [{"label": "ok", "text": "bad\x00"}]},
        ):
            with self.assertRaises(ValueError):
                render.render_prose_native(bad_prose)
            with self.assertRaises(ValueError):
                render.render_prose_svg(
                    bad_prose,
                    palette,
                    sans=render.SANS,
                    serif=render.SERIF,
                    mono=render.MONO,
                    measure_fn=render.measure_text_px,
                    color_fn=render.color_of,
                    esc_fn=render.esc,
                )
        for bad_list in (
            {"items": [{"title": "bad\x00"}, {"title": "ok"}]},
            {"items": [{"title": "ok", "text": "bad\x00"}, {"title": "ok"}]},
            {"items": [{"title": "ok", "lines": ["bad\x08"]}, {"title": "ok"}]},
        ):
            with self.assertRaises(ValueError):
                render.render_list_native(bad_list)
            with self.assertRaises(ValueError):
                render.render_list_svg(
                    bad_list,
                    palette,
                    sans=render.SANS,
                    serif=render.SERIF,
                    mono=render.MONO,
                    measure_fn=render.measure_text_px,
                    color_fn=render.color_of,
                    esc_fn=render.esc,
                )

    def test_editorial_layout_bound_overflows_and_malformed_lines(self) -> None:
        # Section overflows: inline badge > 50px, split left overflow, kicker pill/meta overflow, monograph lead > 2 lines.
        self.assertTrue(
            any("overflows inline badge" in e for e in render.validate_layout({"sections": [{"variant": "inline", "title": "T", "index": "LONG-BADGE"}]}))
        )
        self.assertTrue(
            any("overflows split left column" in e for e in render.validate_layout({"sections": [{"variant": "split", "title": "W" * 40}]}))
        )
        self.assertTrue(
            any("kicker pill overflows" in e for e in render.validate_layout({"sections": [{"variant": "kicker", "title": "T", "eyebrow": "E" * 80}]}))
        )
        self.assertTrue(
            any("meta pill overflows" in e for e in render.validate_layout({"sections": [{"variant": "kicker", "title": "T", "meta": "M" * 60}]}))
        )
        self.assertTrue(
            any("wraps to" in e for e in render.validate_layout({"sections": [{"variant": "monograph", "title": "T", "lead": "word " * 60}]}))
        )

        # Prose overflows: > 6 points, badge value overflow.
        self.assertTrue(
            any("max 6" in e for e in render.validate_layout({"prose": {"title": "T", "points": [f"p{i}" for i in range(7)]}}))
        )
        self.assertTrue(
            any("badge.value overflows" in e for e in render.validate_layout({"prose": {"title": "T", "badge": {"value": "W" * 40}}}))
        )

        # List overflows: grid > 6 items, ruled > 8 items, malformed lines alongside text.
        self.assertTrue(
            any("2 to 6" in e for e in render.validate_layout({"list": {"variant": "grid", "items": [{"title": f"I{i}"} for i in range(7)]}}))
        )
        self.assertTrue(
            any("2 to 8" in e for e in render.validate_layout({"list": {"variant": "ruled", "items": [{"title": f"I{i}"} for i in range(9)]}}))
        )
        self.assertTrue(
            any("items[0].lines must be" in e for e in render.validate_layout({"list": {"variant": "grid", "items": [{"title": "A", "text": "ok", "lines": 123}, {"title": "B"}]}}))
        )

    def test_clean_validate_links_and_warn_mobile_for_prose_and_list(self) -> None:
        spec = {
            "palette": "spectral-navy",
            "blocks": {
                "p": {
                    "type": "prose",
                    "variant": "marginalia",
                    "title": "Overview",
                    "url": "./missing-doc.md",
                },
                "l": {
                    "type": "list",
                    "variant": "grid",
                    "items": [{"title": "One"}, {"title": "Two"}],
                    "url": "#missing-anchor",
                },
            },
            "attribution": False,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            link_errs = render.validate_links(spec, root, readme_text="# Title\n")
            self.assertTrue(any("blocks.p.url" in e for e in link_errs), link_errs)
            self.assertTrue(any("blocks.l.url" in e for e in link_errs), link_errs)

            # warn_mobile_readability flags marginalia prose and grid list missing copy_fallback.
            mobile_warns = render.warn_mobile_readability(spec)
            self.assertTrue(any("blocks.p" in w and "marginalia" in w for w in mobile_warns), mobile_warns)
            self.assertTrue(any("blocks.l" in w and "grid" in w for w in mobile_warns), mobile_warns)

            # --clean prunes orphaned prose-*.svg and list-*.svg files.
            out_dir = root / "assets"
            out_dir.mkdir()
            orphan_prose = out_dir / "prose-stale.svg"
            orphan_list = out_dir / "list-stale.svg"
            orphan_prose.write_text("<svg/>", encoding="utf-8")
            orphan_list.write_text("<svg/>", encoding="utf-8")
            clean_spec = {"palette": "spectral-navy", "attribution": False}
            render.build_from_spec(clean_spec, out_dir, clean=True, base_dir=root, repo_root=root)
            self.assertFalse(orphan_prose.exists())
            self.assertFalse(orphan_list.exists())


    def test_section_inline_md_escapes_amp_and_angle_brackets_without_double_escaping(self) -> None:
        md = render.render_section_inline_md(
            {"variant": "inline", "title": "Check", "eyebrow": "a < b & c", "meta": "Python >= 3.9 & < 4"},
            '<img src="b.svg" alt=""/>',
        )
        self.assertIn("<sub><strong>A &lt; B &amp; C</strong> &nbsp;·&nbsp; Python &gt;= 3.9 &amp; &lt; 4</sub>", md)
        self.assertNotIn("&amp;gt;", md)
        self.assertNotIn("&amp;lt;", md)
        self.assertNotIn("&amp;LT;", md)

        # Prose native eyebrow uppercases before entity escaping too.
        prose_md = render.render_prose_native({"eyebrow": "a < b", "title": "T"})
        self.assertIn("<sub>**A &lt; B**</sub>", prose_md)
        self.assertNotIn("&LT;", prose_md)


if __name__ == "__main__":
    unittest.main()
