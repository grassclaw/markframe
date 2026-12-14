"""Tests for Python packaging, module CLI entrypoint, GitHub Action, and showcase gallery."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestPackagingActionShowcase(unittest.TestCase):
    def test_module_cli_version_and_commands(self) -> None:
        p_ver = subprocess.run(
            [sys.executable, "-m", "markframe", "--version"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_ver.returncode, 0, p_ver.stderr)
        self.assertIn("markframe ", p_ver.stdout)

        p_comp = subprocess.run(
            [sys.executable, "-m", "markframe", "--list-components"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_comp.returncode, 0, p_comp.stderr)
        self.assertIn("table (default: booktabs)", p_comp.stdout)
        self.assertIn("diagram (default: boxed)", p_comp.stdout)

    def test_pyproject_metadata_and_zero_deps(self) -> None:
        from markframe import __version__

        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('name = "markframe"', pyproject)
        self.assertIn(f'version = "{__version__}"', pyproject)
        self.assertIn('markframe = "markframe.cli:main"', pyproject)
        self.assertIn("dependencies = []", pyproject)

    def test_composite_action_verify_and_invalid_mode(self) -> None:
        action_text = (ROOT / "action.yml").read_text(encoding="utf-8")
        self.assertIn('using: "composite"', action_text)
        # Ensure inputs are passed via env vars rather than interpolated directly into bash run:.
        run_block = action_text.split("run: |\n", 1)[1]
        self.assertNotIn("${{ inputs.", run_block)

        script = "\n".join(line[8:] if line.startswith("        ") else line for line in run_block.splitlines())
        env = dict(
            os.environ,
            GITHUB_ACTION_PATH=str(ROOT),
            MF_SPEC="spec.json",
            MF_OUT="./assets",
            MF_README="README.md",
            MF_ASSET_PREFIX="./assets",
            MF_MODE="verify",
            MF_CHECK_LINKS="true",
            MF_CLEAN="true",
            MF_REPO_ROOT="",
        )
        ok = subprocess.run(["bash", "-c", script], cwd=str(ROOT), env=env, capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("verified assets matches spec.json", ok.stdout)

        # Invalid mode, invalid booleans, empty spec, and flag/subcommand injection must all fail closed.
        for overrides, expected_code, expected_err in (
            ({"MF_MODE": "invalid-mode"}, 2, "unsupported markframe action mode"),
            ({"MF_CHECK_LINKS": "TRUE"}, 2, "unsupported markframe check-links"),
            ({"MF_CHECK_LINKS": "bogus"}, 2, "unsupported markframe check-links"),
            ({"MF_CLEAN": "yes"}, 2, "unsupported markframe clean"),
            ({"MF_SPEC": ""}, 2, "must not be empty"),
            ({"MF_SPEC": "--list-palettes"}, 2, "spec file not found"),
            ({"MF_SPEC": "--version"}, 2, "spec file not found"),
            ({"MF_SPEC": "init"}, 2, "spec file not found"),
        ):
            bad = subprocess.run(
                ["bash", "-c", script],
                cwd=str(ROOT),
                env=dict(env, **overrides),
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad.returncode, expected_code, f"{overrides}: stdout={bad.stdout!r} stderr={bad.stderr!r}")
            self.assertIn(expected_err, bad.stderr, f"{overrides}: {bad.stderr!r}")

        # Verify mode must exit 1 on actual SVG drift.
        with tempfile.TemporaryDirectory() as tmp:
            drifted_out = Path(tmp) / "assets"
            drifted_out.mkdir()
            (drifted_out / "hero.svg").write_text("<svg/>", encoding="utf-8")
            drift = subprocess.run(
                ["bash", "-c", script],
                cwd=str(ROOT),
                env=dict(env, MF_OUT=str(drifted_out), MF_README=""),
                capture_output=True,
                text=True,
            )
            self.assertEqual(drift.returncode, 1, drift.stderr)
            self.assertIn("drift:", drift.stderr)

    def test_composite_action_render_mode_roundtrip(self) -> None:
        action_text = (ROOT / "action.yml").read_text(encoding="utf-8")
        run_block = action_text.split("run: |\n", 1)[1]
        script = "\n".join(line[8:] if line.startswith("        ") else line for line in run_block.splitlines())

        with tempfile.TemporaryDirectory() as tmp:
            readme = Path(tmp) / "README.md"
            readme.write_text("<!-- markframe:start -->\n<!-- markframe:end -->\n\n# Demo\n", encoding="utf-8")
            env = dict(
                os.environ,
                GITHUB_ACTION_PATH=str(ROOT),
                MF_SPEC=str(ROOT / "examples" / "security-architect" / "spec.json"),
                MF_OUT=str(Path(tmp) / "assets"),
                MF_README=str(readme),
                MF_ASSET_PREFIX="./assets",
                MF_MODE="render",
                MF_CHECK_LINKS="false",
                MF_CLEAN="true",
                MF_REPO_ROOT="",
            )
            res = subprocess.run(["bash", "-c", script], cwd=tmp, env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue((Path(tmp) / "assets" / "hero.svg").is_file())

    def test_showcase_docs_match_specs(self) -> None:
        p = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_showcase.py"), "--verify"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("verified docs/ showcase", p.stdout)
        index_html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for slug in ("curl", "jq", "ripgrep", "openssl"):
            self.assertIn(f'data-panel="{slug}"', index_html)
            self.assertIn(f"./showcase/{slug}/hero.svg", index_html)
            self.assertIn(f"./showcase/{slug}/hero-light.svg", index_html)
        self.assertTrue((ROOT / "docs" / ".nojekyll").is_file())

        # Raw HTML in before_md must be escaped, never passed through verbatim.
        sys.path.insert(0, str(ROOT / "scripts"))
        import build_showcase  # noqa: E402

        escaped_before = build_showcase._markdown_to_html(
            '<a id="x" onclick="alert(1)"></a>\n<details open ontoggle="alert(1)"><summary>Hi</summary></details>',
            allow_markframe_html=False,
        )
        self.assertNotIn("onclick=\"alert(1)\"", escaped_before)
        self.assertNotIn("ontoggle=\"alert(1)\"", escaped_before)
        self.assertIn("&lt;a id=&quot;x&quot;", escaped_before)

        # Repo ships agent-readable brand-fidelity guidance and showcases stay on official project brands.
        agents_md = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("Brand Fidelity First", agents_md)
        skill_md = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("never rebrand it", skill_md)
        openssl_spec = (ROOT / "showcase" / "openssl" / "spec.json").read_text(encoding="utf-8")
        self.assertIn("#721412", openssl_spec)
        curl_spec = (ROOT / "showcase" / "curl" / "spec.json").read_text(encoding="utf-8")
        self.assertIn("#093754", curl_spec)
        self.assertIn("#0f564d", curl_spec)

        # Every showcase dark and light palette must clear WCAG AA (>= 4.5:1) across bg, card, and subcard.
        import json
        from markframe.cli import _hex_luminance, resolve_palette

        for slug in ("curl", "jq", "ripgrep", "openssl"):
            spec_obj = json.loads((ROOT / "showcase" / slug / "spec.json").read_text(encoding="utf-8"))
            for mode, p_key, ov_key in (
                ("dark", "palette", "palette_overrides"),
                ("light", "light_palette", "light_palette_overrides"),
            ):
                pal = resolve_palette(spec_obj, palette_key=p_key, overrides_key=ov_key)
                for fg_tok in ("fg", "muted", "dim", "cyan", "blue", "violet", "teal", "amber", "coral"):
                    for bg_tok in ("bg", "card", "subcard"):
                        la, lb = sorted([_hex_luminance(pal[fg_tok]), _hex_luminance(pal[bg_tok])], reverse=True)
                        ratio = (la + 0.05) / (lb + 0.05)
                        self.assertGreaterEqual(
                            ratio,
                            4.5,
                            f"showcase/{slug} {mode} {fg_tok} on {bg_tok} contrast {ratio:.2f} < 4.5",
                        )

    def test_cursor_plugin_manifest_components_and_pypi_workflow(self) -> None:
        import json
        import re
        from markframe import __version__
        from markframe.metrics import is_managed_svg_name
        from markframe.validate import validate_svg

        manifest_path = ROOT / ".cursor-plugin" / "plugin.json"
        self.assertTrue(manifest_path.is_file())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        # Validate required Cursor Marketplace manifest fields & exact version parity.
        self.assertRegex(manifest["name"], r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")
        self.assertEqual(manifest["name"], "markframe")
        self.assertEqual(manifest["version"], __version__)
        self.assertEqual(manifest["license"], "MIT")
        self.assertEqual(manifest["author"]["name"], "grassclaw")
        self.assertEqual(manifest["repository"], "https://github.com/grassclaw/markframe")
        self.assertTrue(manifest["homepage"].startswith("https://"))
        self.assertIsInstance(manifest["keywords"], list)
        self.assertGreaterEqual(len(manifest["keywords"]), 3)

        # Logo SVG exists, passes GitHub SVG safety checks, and is NOT pruned by --clean.
        logo_rel = manifest["logo"]
        logo_path = ROOT / logo_rel
        self.assertTrue(logo_path.is_file(), f"missing plugin logo: {logo_path}")
        self.assertFalse(
            is_managed_svg_name(logo_path.name),
            f"plugin logo {logo_path.name!r} must not match MANAGED_SVG_RE so --clean preserves it",
        )
        validate_svg(logo_path.read_text(encoding="utf-8"), logo_path.name)

        # Plugin skill mirror is a regular file matching root SKILL.md byte-for-byte with YAML frontmatter.
        root_skill = ROOT / "SKILL.md"
        plugin_skill = ROOT / "skills" / "markframe" / "SKILL.md"
        self.assertTrue(plugin_skill.is_file())
        self.assertFalse(plugin_skill.is_symlink(), "skills/markframe/SKILL.md should be a portable regular file")
        skill_text = plugin_skill.read_text(encoding="utf-8")
        self.assertEqual(skill_text, root_skill.read_text(encoding="utf-8"))
        self.assertTrue(skill_text.startswith("---\nname: markframe\ndescription:"))

        # Path-scoped Cursor rule and /markframe command exist with frontmatter.
        rule_path = ROOT / "rules" / "markframe.mdc"
        cmd_path = ROOT / "commands" / "markframe.md"
        self.assertTrue(rule_path.is_file())
        self.assertTrue(cmd_path.is_file())
        rule_text = rule_path.read_text(encoding="utf-8")
        self.assertIn("alwaysApply: false", rule_text)
        self.assertIn("Brand fidelity first", rule_text)
        cmd_text = cmd_path.read_text(encoding="utf-8")
        self.assertTrue(cmd_text.startswith("---\nname: markframe\n"))

        # PyPI Trusted Publishing workflow uses OIDC, least privilege, and no direct ${{ ... }} shell interpolation.
        pub_path = ROOT / ".github" / "workflows" / "publish.yml"
        self.assertTrue(pub_path.is_file())
        pub_text = pub_path.read_text(encoding="utf-8")
        self.assertIn("id-token: write", pub_text)
        self.assertIn("pypa/gh-action-pypi-publish@release/v1", pub_text)
        self.assertIn("make check", pub_text)
        # Ensure no ${{ github.* }} expression appears inside any `run:` block.
        for m in re.finditer(r"(?m)^(\s+)run:\s*\|?\s*\n((?:\1[ \t]+.*\n|\s*\n)*)", pub_text):
            self.assertNotIn("${{", m.group(2), f"unsafe expression interpolation inside run block:\n{m.group(2)}")


if __name__ == "__main__":
    unittest.main()
