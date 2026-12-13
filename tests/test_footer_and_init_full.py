"""Tests for managed footer attribution, case-preserving README detection, and `init --full`."""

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


class TestFooterAndInitFull(unittest.TestCase):
    def test_managed_footer_attribution_lifecycle_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            readme = root / "README.md"
            readme.write_text(
                "# Demo\n\nBody paragraph.\n\n```md\n<!-- markframe:footer:start -->\n```\n",
                encoding="utf-8",
            )
            spec = {
                "palette": "github-slate",
                "light_palette": "warm-paper",
                "hero": {
                    "eyebrow": "TOOLING",
                    "headline": ["Demo Project"],
                    "subtitle": ["Managed footer attribution test."],
                },
                "attribution": "footer",
                "divider": True,
            }
            out_dir = root / "assets"
            render.build_from_spec(
                spec,
                out_dir,
                update_readme_path=readme,
                asset_prefix="./assets",
                check=True,
                base_dir=root,
            )
            first = readme.read_text(encoding="utf-8")
            self.assertIn(render.README_START_MARKER, first)
            self.assertIn(render.README_FOOTER_START_MARKER, first)
            self.assertIn(render.README_FOOTER_END_MARKER, first)
            # Top block must NOT contain the attribution line; bottom footer block MUST contain it.
            top_end = first.index(render.README_END_MARKER)
            footer_start = first.rindex(render.README_FOOTER_START_MARKER)
            self.assertNotIn("Built with [markframe]", first[:top_end])
            self.assertIn("Built with [markframe]", first[footer_start:])
            # Code-fenced marker literal must stay untouched.
            self.assertIn("```md\n<!-- markframe:footer:start -->\n```", first)

            # Second update is byte-for-byte idempotent.
            render.build_from_spec(
                spec,
                out_dir,
                update_readme_path=readme,
                asset_prefix="./assets",
                check=True,
                base_dir=root,
            )
            self.assertEqual(readme.read_text(encoding="utf-8"), first)

            # Verify passes with zero drift, then catches footer tampering.
            drifts = render.verify_from_spec(
                spec,
                out_dir,
                update_readme_path=readme,
                asset_prefix="./assets",
                check=True,
                base_dir=root,
            )
            self.assertEqual(drifts, [])

            readme.write_text(first.replace("Built with [markframe]", "Tampered"), encoding="utf-8")
            drifts_tampered = render.verify_from_spec(
                spec,
                out_dir,
                update_readme_path=readme,
                asset_prefix="./assets",
                check=True,
                base_dir=root,
            )
            self.assertTrue(any("drifted README block" in d for d in drifts_tampered))

            # Turning attribution off cleanly removes the managed footer markers.
            spec_off = dict(spec, attribution=False)
            render.build_from_spec(
                spec_off,
                out_dir,
                update_readme_path=readme,
                asset_prefix="./assets",
                check=True,
                base_dir=root,
            )
            cleaned = readme.read_text(encoding="utf-8")
            self.assertNotIn(render.README_FOOTER_END_MARKER, cleaned)
            self.assertIn("```md\n<!-- markframe:footer:start -->\n```", cleaned)

    def test_attribution_validation_and_unbalanced_footer_markers(self) -> None:
        self.assertEqual(render.resolve_attribution_mode({"attribution": True}), "top")
        self.assertEqual(render.resolve_attribution_mode({"attribution": "top"}), "top")
        self.assertEqual(render.resolve_attribution_mode({"attribution": "footer"}), "footer")
        self.assertEqual(render.resolve_attribution_mode({"attribution": False}), "none")

        errs = render.validate_layout({"hero": {"headline": ["Hi"]}, "attribution": "bottom"})
        self.assertTrue(any("attribution must be" in e for e in errs))
        errs_int = render.validate_layout({"hero": {"headline": ["Hi"]}, "attribution": 1})
        self.assertTrue(any("attribution must be" in e for e in errs_int))

        with self.assertRaises(ValueError):
            render.splice_footer_markers("Hello\n<!-- markframe:footer:start -->\n", "---\n")

    def test_case_preserving_readme_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "lowercase-repo"
            repo.mkdir()
            (repo / "readme.md").write_text("# LowercaseApp\n\nPreserves exact casing.\n", encoding="utf-8")
            found = render.find_readme_file(repo)
            self.assertIsNotNone(found)
            assert found is not None
            self.assertEqual(found.name, "readme.md")
            spec = render.scaffold_spec_from_repo(repo)
            self.assertEqual(spec["hero"]["headline"], ["LowercaseApp"])

    def test_init_full_promotes_h2_sections_tables_and_verifies_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "full-demo"
            (repo / "src").mkdir(parents=True)
            (repo / "src" / "main.py").write_text("print('ok')\n", encoding="utf-8")
            readme = repo / "README.md"
            readme.write_text(
                "# FullDemo\n\n"
                "Deterministic CLI tooling for vector Markdown layouts.\n\n"
                "## Quick Start\n\n"
                "Run `make check` locally.\n\n"
                "```markdown\n"
                "## Ignored Fenced Heading\n"
                "| Ignored | Table |\n"
                "| --- | --- |\n"
                "| a | b |\n"
                "```\n\n"
                "## Command Flags\n\n"
                "| Flag | Default | Purpose |\n"
                "| --- | :---: | --- |\n"
                "| `--check` | `false` | Validate layout and SVG |\n"
                "| `--verify` | `false` | Fail on any drift |\n\n"
                "## External Links\n\n"
                "| Doc | Link |\n"
                "| --- | --- |\n"
                "| Guide | [Docs](https://example.com) |\n",
                encoding="utf-8",
            )

            spec_path = repo / "brand" / "readme" / "spec.json"
            out_buf = io.StringIO()
            with contextlib.redirect_stdout(out_buf):
                rc = render.main(
                    [
                        "init",
                        str(repo),
                        "--full",
                        "--render",
                        "--update-readme",
                        str(readme),
                    ]
                )
            self.assertEqual(rc, 0)
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            self.assertEqual(spec["attribution"], "footer")
            blocks = spec["blocks"]
            self.assertIn("sec-quick-start", blocks)
            self.assertIn("sec-command-flags", blocks)
            self.assertIn("sec-external-links", blocks)
            self.assertEqual(blocks["sec-quick-start"]["variant"], "monograph")
            self.assertEqual(blocks["sec-quick-start"]["anchor"], "quick-start")
            # Compact plain table promoted; link-bearing table and fenced table skipped.
            table_ids = [k for k, v in blocks.items() if v.get("type") == "table"]
            self.assertEqual(len(table_ids), 1)
            self.assertEqual(blocks[table_ids[0]]["variant"], "booktabs")
            self.assertTrue(blocks[table_ids[0]]["copy_fallback"])

            updated_md = readme.read_text(encoding="utf-8")
            self.assertIn('<a id="quick-start"></a>', updated_md)
            self.assertIn("<!-- markframe:block:sec-quick-start:start -->", updated_md)
            self.assertIn(f"<!-- markframe:block:{table_ids[0]}:start -->", updated_md)
            self.assertIn("## Ignored Fenced Heading", updated_md)
            self.assertIn("[Docs](https://example.com)", updated_md)
            self.assertIn(render.README_FOOTER_START_MARKER, updated_md)

            # Idempotent marker insertion does not duplicate anything.
            self.assertEqual(render.insert_full_init_markers(updated_md, spec), updated_md)

            # Immediate --verify --check-links succeeds with zero drift!
            with contextlib.redirect_stdout(io.StringIO()):
                rc_verify = render.main(
                    [
                        str(spec_path),
                        "-o",
                        str(spec_path.parent),
                        "--asset-prefix",
                        "./brand/readme",
                        "--update-readme",
                        str(readme),
                        "--verify",
                        "--check-links",
                        "--repo-root",
                        str(repo),
                    ]
                )
            self.assertEqual(rc_verify, 0)

    def test_init_full_schema_fidelity_preserves_code_escapes_fences_and_symlinks(self) -> None:
        schema = json.loads((ROOT / "spec.schema.json").read_text(encoding="utf-8"))
        table_allowed = set()
        for entry in schema["$defs"]["blockEntry"]["oneOf"]:
            props = entry.get("properties", {})
            if props.get("type", {}).get("const") == "table":
                table_allowed = set(props.keys())
                break
        self.assertTrue(table_allowed)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            secret = base / "secret.txt"
            secret.write_text("# TOP SECRET\n\nPrivate token payload.\n", encoding="utf-8")

            # Blocker 7: symlink escaping repo_dir must be ignored by find_readme_file.
            sym_repo = base / "sym-repo"
            sym_repo.mkdir()
            (sym_repo / "README.md").symlink_to(secret)
            self.assertIsNone(render.find_readme_file(sym_repo))
            sym_spec = render.scaffold_spec_from_repo(sym_repo)
            self.assertNotIn("TOP SECRET", json.dumps(sym_spec))

            # Blockers 1, 2, 5: schema-valid table keys, snake_case/code preservation,
            # fenced marker resilience, indented code table skip, and prefix-safe block IDs.
            repo = base / "edge-repo"
            repo.mkdir()
            readme = repo / "README.md"
            readme.write_text(
                "# EdgeRepo\n\n"
                "Checks **bold** and `copy_fallback` with snake_case.\n\n"
                "```markdown\n"
                "<!-- markframe:start -->\n"
                "```\n\n"
                "## API\n\n"
                "<!-- markframe:block:sec-api-v2 -->\n\n"
                "## Options_Table\n\n"
                "| Option | Default |\n"
                "| --- | --- |\n"
                "| `copy_fallback` | `~/cache` |\n"
                "| `light_palette` | `warm-paper` |\n\n"
                "Indented code example:\n\n"
                "    | Indented | Table |\n"
                "    | --- | --- |\n"
                "    | keep | raw |\n",
                encoding="utf-8",
            )
            spec = render.scaffold_spec_from_repo(repo, full=True)
            blocks = spec["blocks"]
            table_blocks = [b for b in blocks.values() if b.get("type") == "table"]
            self.assertEqual(len(table_blocks), 1)
            # Blocker 1: every emitted table key must satisfy spec.schema.json.
            self.assertTrue(set(table_blocks[0].keys()).issubset(table_allowed))
            self.assertNotIn("title", table_blocks[0])
            # Blocker 2: underscores & tildes inside code spans and headings survive intact.
            self.assertEqual(
                table_blocks[0]["rows"],
                [["copy_fallback", "~/cache"], ["light_palette", "warm-paper"]],
            )
            self.assertEqual(blocks["sec-options-table"]["title"], "Options_Table")
            self.assertEqual(blocks["sec-options-table"]["anchor"], "options_table")

            # Blocker 5: fenced marker did not blind scanner, sec-api-v2 did not block sec-api,
            # and indented code-block table stayed raw.
            marked = render.insert_full_init_markers(readme.read_text(encoding="utf-8"), spec)
            self.assertIn("<!-- markframe:block:sec-api -->", marked)
            self.assertIn("<!-- markframe:block:sec-options-table -->", marked)
            self.assertIn("    | Indented | Table |", marked)


if __name__ == "__main__":
    unittest.main()
