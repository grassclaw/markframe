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
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('name = "markframe"', pyproject)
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

        bad = subprocess.run(
            ["bash", "-c", script],
            cwd=str(ROOT),
            env=dict(env, MF_MODE="invalid-mode"),
            capture_output=True,
            text=True,
        )
        self.assertEqual(bad.returncode, 2)
        self.assertIn("unsupported markframe action mode", bad.stderr)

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


if __name__ == "__main__":
    unittest.main()
