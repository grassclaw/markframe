"""Tests for --json: one JSON object reporting what a run wrote, its errors, and its warnings."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402
from markframe import __version__  # noqa: E402

EXAMPLE_SPEC = ROOT / "examples" / "security-architect" / "spec.json"


def _run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = render.main(argv)
    return code, out.getvalue(), err.getvalue()


FIELDS = ["tool", "version", "command", "ok", "outputs", "errors", "warnings"]


def _report(argv: list[str]) -> tuple[int, dict]:
    """Run with --json and require exactly one JSON object on stdout and nothing on stderr."""
    code, out, err = _run(argv)
    assert err == "", err
    report = json.loads(out)
    assert list(report) == FIELDS, list(report)
    assert report["tool"] == "markframe" and report["version"] == __version__
    assert report["ok"] is (code == 0)
    return code, report


class TestJsonReport(unittest.TestCase):
    def test_json_reports_outputs_and_keeps_text_output_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp).resolve() / "assets"
            readme = Path(tmp).resolve() / "README.md"
            argv = [str(EXAMPLE_SPEC), "-o", str(out_dir), "--readme", str(readme), "--check"]
            code, human, human_err = _run(argv)
            self.assertEqual(code, 0, human_err)
            self.assertEqual(human, f"rendered 8 SVG module(s) into {out_dir}\nwrote {readme}\n")

            code, report = _report([*argv, "--json"])
            self.assertEqual((code, report["command"], report["ok"]), (0, "render", True))
            self.assertEqual(report["errors"], [])
            self.assertEqual(report["warnings"], [])
            self.assertEqual(len(report["outputs"]), 9)
            self.assertIn(str(readme), report["outputs"])
            for path in report["outputs"]:
                self.assertTrue(Path(path).is_absolute() and Path(path).is_file(), path)

            # The output list starts empty on every run, with or without --json.
            code, report = _report([*argv, "--verify", "--json"])
            self.assertEqual((code, report["outputs"]), (0, []))
            self.assertEqual(_run(argv)[0], 0)
            code, report = _report(["--json", str(Path(tmp).resolve() / "missing.json")])
            self.assertEqual(report["outputs"], [])

    def test_json_reports_errors_without_prefixes_or_usage_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            code, report = _report(["--json", str(root / "missing.json")])
            self.assertEqual(code, 2)
            self.assertEqual(report["errors"], [f"spec file not found: {root / 'missing.json'}"])

            # Built-in presets keep a quiet 'dim' token, so the contrast gate reports itemized errors.
            (root / "spec.json").write_text(json.dumps({"hero": {"headline": ["Hello."]}}), encoding="utf-8")
            dim = render.validate_spec_contrast({})
            self.assertTrue(dim and all(e.startswith("palette.dim ") for e in dim), dim)
            code, report = _report(["theme", "--json", "--check", str(root / "spec.json")])
            self.assertEqual((code, report["command"]), (1, "theme"))
            self.assertEqual(report["errors"], ["contrast check failed:", *dim])
            code, report = _report(["theme", "--json", "--check", str(root / "spec.json"), "--min-contrast", "3"])
            self.assertEqual((code, report["command"], report["errors"]), (0, "theme", []))
            code, report = _report([str(root / "spec.json"), "-o", str(root / "out"), "--check-contrast", "--json"])
            self.assertEqual((code, report["errors"]), (1, ["contrast check failed:", *dim]))

            # Drift lines lose their prefix the same way error lines do.
            _run([str(root / "spec.json"), "-o", str(root / "out")])
            (root / "out" / "hero.svg").write_text("<svg/>", encoding="utf-8")
            code, report = _report([str(root / "spec.json"), "-o", str(root / "out"), "--verify", "--json"])
            self.assertEqual(code, 1)
            self.assertEqual(len(report["errors"]), 1)
            self.assertIn("hero.svg", report["errors"][0])
            self.assertFalse(report["errors"][0].startswith("drift:"))

            # Argument errors: the message alone, no program prefix and no usage lines.
            code, report = _report(["render", "--json", "--no-such-flag"])
            self.assertEqual((code, report["errors"]), (2, ["unrecognized arguments: --no-such-flag"]))
            code, report = _report(["compile", "--json"])
            self.assertEqual((code, report["command"]), (2, "compile"))
            self.assertEqual(report["errors"], ["the following arguments are required: source"])

    def test_json_prints_one_object_when_the_command_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp).resolve() / "file"
            blocker.write_text("x", encoding="utf-8")
            argv = [str(EXAMPLE_SPEC), "-o", str(blocker / "assets")]
            code, report = _report([*argv, "--json"])
            self.assertEqual((code, report["outputs"], len(report["errors"])), (1, [], 1))
            self.assertRegex(report["errors"][0], r"^(NotADirectoryError|FileExistsError): ")

            # Without --json the same failure is one error line and exit 1, not a traceback.
            code, out, err = _run(argv)
            self.assertEqual((code, out), (1, ""))
            self.assertTrue(err.startswith("error: ") and len(err.strip().splitlines()) == 1, err)

            calls = []

            def boom(argv: list[str], json_mode: bool = False) -> int:
                calls.append(argv)
                raise RuntimeError("unexpected")

            original = render._cli.cmd_render
            render._cli.cmd_render = boom
            try:
                code, report = _report([str(EXAMPLE_SPEC), "--json"])
            finally:
                render._cli.cmd_render = original
            self.assertEqual((code, report["errors"], len(calls)), (1, ["RuntimeError: unexpected"], 1))

    def test_json_refuses_flags_that_only_print_text(self) -> None:
        # Decided by what argparse parsed, so abbreviations and combined short flags are refused too.
        for flags in (["--help"], ["-h"], ["--hel"], ["--version"], ["-V"], ["--vers"], ["-hV"], ["x.json", "-Vh"]):
            code, report = _report([*flags, "--json"])
            self.assertEqual((code, report["command"]), (2, "render"), flags)
            self.assertEqual(report["errors"], ["--help and --version print text and take no --json"], flags)
        for flags, name in (
            (["--list-palettes"], "--list-palettes"),
            (["--list-pal"], "--list-palettes"),
            (["--list-components"], "--list-components"),
            (["render", "--list-c"], "--list-components"),
        ):
            code, report = _report([*flags, "--json"])
            self.assertEqual((code, report["command"]), (2, "render"), flags)
            self.assertEqual(report["errors"], [f"{name} prints text and takes no --json"], flags)
        for sub in ("compile", "init", "theme", "preview"):
            code, report = _report([sub, "--json", "--hel"])
            self.assertEqual((code, report["command"]), (2, sub))
            self.assertEqual(report["errors"], ["--help and --version print text and take no --json"])
        # Without --json these still print their text and exit 0.
        code, out, _ = _run(["--list-palettes"])
        self.assertEqual((code, "spectral-navy" in out), (0, True))

    def test_json_outputs_are_absolute_for_a_relative_out_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            here = os.getcwd()
            os.chdir(root)
            try:
                code, report = _report([str(EXAMPLE_SPEC), "-o", "assets", "--readme", "README.md", "--json"])
            finally:
                os.chdir(here)
            self.assertEqual(code, 0)
            self.assertIn(str(root / "README.md"), report["outputs"])
            self.assertIn(str(root / "assets" / "hero.svg"), report["outputs"])
            self.assertTrue(all(Path(p).is_absolute() for p in report["outputs"]))

    def test_json_covers_preview_compile_and_init(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            code, report = _report(["preview", str(EXAMPLE_SPEC), "--json"])
            self.assertEqual((code, report["command"]), (2, "preview"))
            self.assertEqual(
                report["errors"], ["preview --json requires --export-html (a live server never finishes)"]
            )
            for form in (["--export-html", str(root / "a.html")], [f"--export-html={root / 'b.html'}"]):
                code, report = _report(["preview", str(EXAMPLE_SPEC), *form, "--json"])
                self.assertEqual((code, report["command"], report["errors"]), (0, "preview", []))
                self.assertEqual(len(report["outputs"]), 1)
                self.assertTrue(Path(report["outputs"][0]).is_file())

            (root / "README.src.md").write_text("# Sample\n\n## Usage\n\nPlain prose.\n", encoding="utf-8")
            code, report = _report(
                [
                    "compile",
                    str(root / "README.src.md"),
                    "-o",
                    str(root / "assets"),
                    "--readme",
                    str(root / "README.md"),
                    "--check",
                    "--json",
                ]
            )
            self.assertEqual((code, report["command"], report["errors"]), (0, "compile", []))
            self.assertEqual(
                sorted(report["outputs"]),
                sorted([str(root / "README.md"), *(str(p) for p in (root / "assets").glob("*.svg"))]),
            )

            repo = root / "repo"
            repo.mkdir()
            (repo / "README.md").write_text("# Sample\n\nA small sample project.\n", encoding="utf-8")
            code, report = _report(["init", str(repo), "--json"])
            self.assertEqual((code, report["command"], report["errors"]), (0, "init", []))
            self.assertEqual(report["outputs"], [str(repo / "brand" / "readme" / "spec.json")])
            code, report = _report(["init", str(repo), "--json"])
            self.assertEqual(code, 1)
            self.assertEqual(len(report["errors"]), 1)
            self.assertIn("already exists", report["errors"][0])


if __name__ == "__main__":
    unittest.main()
