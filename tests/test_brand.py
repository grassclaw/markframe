"""Tests for the shared brand file: validation, derived dark/light palettes, and precedence."""

from __future__ import annotations

import contextlib
import io
import copy
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402
from markframe import brand as mf_brand  # noqa: E402

EXAMPLE = ROOT / "examples" / "branded"
MARK_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M2 2h20v20H2z"/></svg>\n'


def _brand() -> dict:
    return json.loads((EXAMPLE / "brand.json").read_text(encoding="utf-8"))


JSON_TYPES = {"object": dict, "array": list, "string": str, "number": (int, float)}
# Every keyword _schema_faults() reads, plus the ones that only describe.
SCHEMA_KEYWORDS = {
    "$schema", "$id", "$defs", "$ref", "title", "description", "default", "type", "enum", "pattern",
    "minimum", "maximum", "minItems", "maxItems", "items", "properties", "required", "additionalProperties",
}


def _schema_faults(value: object, rule: dict, root: dict, where: str = "brand") -> list[str]:
    """List the ways value breaks rule, for the JSON Schema keywords brand.schema.json uses."""
    if "$ref" in rule:
        return _schema_faults(value, root["$defs"][rule["$ref"].rsplit("/", 1)[1]], root, where)
    out: list[str] = []
    kind = rule.get("type")
    if kind and (isinstance(value, bool) or not isinstance(value, JSON_TYPES[kind])):
        return [f"{where}: not a {kind}"]
    if "enum" in rule and value not in rule["enum"]:
        out.append(f"{where}: {value!r} is not one of {rule['enum']}")
    if isinstance(value, str) and "pattern" in rule and not re.search(rule["pattern"], value):
        out.append(f"{where}: {value!r} does not match {rule['pattern']}")
    if isinstance(value, (int, float)) and not (rule.get("minimum", value) <= value <= rule.get("maximum", value)):
        out.append(f"{where}: {value!r} is out of range")
    if isinstance(value, list):
        if not rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", len(value)):
            out.append(f"{where}: {len(value)} items")
        for i, item in enumerate(value):
            out += _schema_faults(item, rule.get("items", {}), root, f"{where}[{i}]")
    if isinstance(value, dict):
        known = rule.get("properties", {})
        extra = rule.get("additionalProperties", True)
        for key in rule.get("required", []):
            if key not in value:
                out.append(f"{where}: {key} is missing")
        for key, item in value.items():
            if key in known:
                out += _schema_faults(item, known[key], root, f"{where}.{key}")
            elif extra is False:
                out.append(f"{where}: unknown key {key}")
            elif isinstance(extra, dict):
                out += _schema_faults(item, extra, root, f"{where}.{key}")
    return out


def _schema_keywords(rule: object) -> set[str]:
    found: set[str] = set()
    if isinstance(rule, dict):
        for key, val in rule.items():
            found.add(key)
            if key in ("properties", "$defs"):
                for sub in val.values():
                    found |= _schema_keywords(sub)
            else:
                found |= _schema_keywords(val)
    return found


def _set(path: str, value: object):
    """Return a mutator that sets a dotted path (list indexes allowed) inside a brand document."""

    def mutate(doc: dict) -> None:
        node = doc
        *parents, last = path.split(".")
        for part in parents:
            node = node[int(part)] if isinstance(node, list) else node.setdefault(part, {})
        if isinstance(node, list):
            node[int(last)] = value
        else:
            node[last] = value

    return mutate


TRIANGLE = [[0, 0], [100, 0], [50, 100]]

# Brand files that brand.schema.json and validate_brand must both refuse.
REFUSED = {
    "version 2": _set("brand", 2),
    "version true": _set("brand", True),
    "version as text": _set("brand", "1"),
    "blank name": _set("name", "  "),
    "name not text": _set("name", 7),
    "$schema not text": _set("$schema", 1),
    "unknown top key": _set("tagline", "x"),
    "colors a list": _set("colors", []),
    "short color": _set("colors.primary", "#fff"),
    "color not text": _set("colors.paper", 16777215),
    "unknown color": _set("colors.accent", "#ffffff"),
    "mark null": _set("mark", None),
    "mark a list": _set("mark", []),
    "mark a string": _set("mark", "mark.svg"),
    "unknown mark key": _set("mark.png", "mark.png"),
    "blank mark.svg": _set("mark.svg", " "),
    "mark.svg not text": _set("mark.svg", 3),
    "blank mark.svg_light": _set("mark.svg_light", ""),
    "shapes empty": _set("mark.shapes", []),
    "shapes a preset name": _set("mark.shapes", "cube"),
    "shape not an object": _set("mark.shapes", [TRIANGLE]),
    "shape without points": _set("mark.shapes", [{"fill": "accent"}]),
    "shape with two points": _set("mark.shapes", [{"points": TRIANGLE[:2]}]),
    "point with three numbers": _set("mark.shapes", [{"points": [[0, 0, 0], [1, 1], [2, 2]]}]),
    "point with a boolean": _set("mark.shapes", [{"points": [[True, 0], [1, 1], [2, 2]]}]),
    "point with text": _set("mark.shapes", [{"points": [["0", 0], [1, 1], [2, 2]]}]),
    "unknown shape key": _set("mark.shapes", [{"points": TRIANGLE, "stroke": "dark"}]),
    "shape fill unknown word": _set("mark.shapes", [{"points": TRIANGLE, "fill": "primary"}]),
    "shape fill short color": _set("mark.shapes", [{"points": TRIANGLE, "fill": "#fff"}]),
    "shape alpha above 1": _set("mark.shapes", [{"points": TRIANGLE, "alpha": 1.5}]),
    "shape alpha boolean": _set("mark.shapes", [{"points": TRIANGLE, "alpha": True}]),
    "shape alpha text": _set("mark.shapes", [{"points": TRIANGLE, "alpha": "0.5"}]),
    "fonts null": _set("fonts", None),
    "fonts a list": _set("fonts", ["Inter"]),
    "unknown font role": _set("fonts.heading", {"family": "Inter"}),
    "font a string": _set("fonts.body", "Inter"),
    "unknown font key": _set("fonts.body.weight", "700"),
    "font family not text": _set("fonts.body.family", 4),
    "font file not text": _set("fonts.mono.file", ["a.ttf"]),
    "voice null": _set("voice", None),
    "voice a string": _set("voice", "plain"),
    "voice value not text": _set("voice.mail", ["short"]),
}

# Brand files that both must accept.
ACCEPTED = {
    "as shipped": lambda doc: None,
    "version as a float": _set("brand", 1.0),
    "no optional parts": lambda doc: [doc.pop(k) for k in ("$schema", "mark", "voice")],
    "empty parts": lambda doc: doc.update(mark={}, fonts={}, voice={}),
    "svg mark": _set("mark", {"svg": "mark.svg", "svg_light": "mark-light.svg"}),
    "fonts": _set("fonts", {"display": {"family": "Inter", "file": "fonts/inter.ttf"}, "body": {}, "mono": {"family": "Mono"}}),
    "voice in any setting": _set("voice.release_notes", "Lead with what changed."),
    "shape with fill and alpha": _set("mark.shapes", [{"points": TRIANGLE, "fill": "#2F8F96", "alpha": 0}]),
    "uppercase colors": _set("colors.primary", "#F2B632"),
}


def _run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = render.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestBrandFile(unittest.TestCase):
    def test_validate_brand_names_the_fault(self) -> None:
        render.validate_brand(_brand())
        cases = [
            (lambda d: d.update(brand=2), "brand must be 1"),
            (lambda d: d.pop("name"), "brand name is missing"),
            (lambda d: d.pop("colors"), "brand colors is missing"),
            (lambda d: d["colors"].pop("ink"), "brand colors.ink is missing"),
            (lambda d: d["colors"].update(primary="#fff"), "brand colors.primary must be a color like #1a2b3c"),
            (lambda d: d["colors"].update(accent="#ffffff"), "unknown brand colors: accent"),
            (lambda d: d.update(tagline="x"), "unknown brand keys: tagline"),
            (lambda d: d.update(mark={"png": "mark.png"}), "unknown brand mark keys: png"),
            (lambda d: d.update(fonts={"body": {"weight": "700"}}), "unknown brand fonts.body keys: weight"),
            (lambda d: d.update(fonts=None), "brand fonts must be an object"),
            (lambda d: d.update(voice={"mail": 3}), "brand voice.mail must be a string"),
        ]
        for mutate, message in cases:
            doc = _brand()
            mutate(doc)
            with self.assertRaises(ValueError) as ctx:
                render.validate_brand(doc)
            self.assertIn(message, str(ctx.exception))
        with self.assertRaises(ValueError):
            render.validate_brand(["not", "an", "object"])

    def test_ink_must_have_lower_wcag_luminance_than_paper(self) -> None:
        # The one rule the schema cannot state: the schema accepts these, the reader refuses them.
        schema = json.loads((ROOT / "brand.schema.json").read_text(encoding="utf-8"))
        for ink, paper in (("#f5f3ee", "#14212b"), ("#808080", "#808080")):
            doc = _brand()
            doc["colors"].update(ink=ink, paper=paper)
            self.assertEqual(_schema_faults(doc, schema, schema), [])
            with self.assertRaises(ValueError) as ctx:
                render.validate_brand(doc)
            self.assertIn("ink must be darker than colors.paper", str(ctx.exception))

    def test_schema_and_reader_refuse_and_accept_the_same_brand_files(self) -> None:
        schema = json.loads((ROOT / "brand.schema.json").read_text(encoding="utf-8"))
        # A keyword the checker does not read would be skipped silently.
        self.assertEqual(_schema_keywords(schema) - SCHEMA_KEYWORDS, set())
        for label, mutate in REFUSED.items():
            doc = copy.deepcopy(_brand())
            mutate(doc)
            self.assertNotEqual(_schema_faults(doc, schema, schema), [], f"schema accepted: {label}")
            with self.assertRaises(ValueError, msg=f"reader accepted: {label}"):
                render.validate_brand(doc)
        for key in ("brand", "name", "colors"):
            doc = _brand()
            doc.pop(key)
            self.assertNotEqual(_schema_faults(doc, schema, schema), [], key)
            with self.assertRaises(ValueError):
                render.validate_brand(doc)
        for label, mutate in ACCEPTED.items():
            doc = copy.deepcopy(_brand())
            mutate(doc)
            self.assertEqual(_schema_faults(doc, schema, schema), [], label)
            render.validate_brand(doc)

    def test_brand_schema_names_the_keys_the_reader_knows(self) -> None:
        schema = json.loads((ROOT / "brand.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$id"], "https://raw.githubusercontent.com/grassclaw/markframe/main/brand.schema.json")
        self.assertEqual(set(schema["properties"]), set(mf_brand.BRAND_KEYS))
        self.assertEqual(set(schema["properties"]["colors"]["properties"]), set(mf_brand.BRAND_COLORS))
        self.assertEqual(set(schema["properties"]["colors"]["required"]), set(mf_brand.BRAND_REQUIRED_COLORS))
        self.assertEqual(set(schema["properties"]["mark"]["properties"]), set(mf_brand.BRAND_MARK_KEYS))
        self.assertEqual(set(schema["properties"]["fonts"]["properties"]), set(mf_brand.BRAND_FONT_ROLES))
        self.assertEqual(set(schema["$defs"]["font"]["properties"]), set(mf_brand.BRAND_FONT_KEYS))
        self.assertEqual(set(schema["$defs"]["shape"]["properties"]), set(mf_brand.BRAND_SHAPE_KEYS))
        self.assertEqual(json.loads((EXAMPLE / "brand.json").read_text(encoding="utf-8"))["$schema"], schema["$id"])
        spec_schema = json.loads((ROOT / "spec.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(spec_schema["properties"]["brand"]["type"], "string")

    def test_brand_theme_maps_four_colors_and_clears_contrast(self) -> None:
        theme = render.brand_theme(_brand())
        dark, light = theme["palette_overrides"], theme["light_palette_overrides"]
        self.assertEqual(dark["bg"], "#14212b")
        self.assertEqual(dark["fg"], "#f5f3ee")
        self.assertEqual(light["bg"], "#f5f3ee")
        self.assertEqual(light["fg"], "#14212b")
        # Primary already clears AA on the ink ground, so it is used unchanged.
        self.assertEqual(dark["cyan"], "#f2b632")
        # Secondary feeds blue: lifted inside its hue on dark, unchanged once it already clears AA.
        self.assertEqual(dark["blue"], "#3ab1b9")
        lifted = _brand()
        lifted["colors"]["secondary"] = "#3ab1b9"
        self.assertEqual(render.brand_theme(lifted)["palette_overrides"]["blue"], "#3ab1b9")
        solo = _brand()
        del solo["colors"]["secondary"]
        solo_theme = render.brand_theme(solo)
        self.assertEqual(solo_theme["palette_overrides"]["blue"], solo_theme["palette_overrides"]["cyan"])
        self.assertEqual(solo_theme["light_palette_overrides"]["blue"], solo_theme["light_palette_overrides"]["cyan"])
        self.assertEqual(set(dark), set(render.PALETTES["spectral-navy"]))
        self.assertEqual(set(light), set(render.PALETTES["warm-paper"]))
        self.assertEqual(render.validate_spec_contrast(theme), [])

        # Accents that fail on a ground are moved inside their hue until they clear it.
        for colors in (
            {"primary": "#ffffff", "secondary": "#000000", "ink": "#000000", "paper": "#ffffff"},
            {"primary": "#721412", "secondary": "#093754", "ink": "#101010", "paper": "#fdfdfd"},
        ):
            doc = {"brand": 1, "name": "Sample", "colors": colors}
            self.assertEqual(render.validate_spec_contrast(render.brand_theme(doc)), [], colors)

        # A mid-tone ink or paper is read as a brand, and the contrast gate still fails the result.
        for ink, paper, label in (("#707070", "#ffffff", "palette."), ("#000000", "#7a7a7a", "light_palette.")):
            doc = {"brand": 1, "name": "Sample", "colors": {"primary": "#888888", "ink": ink, "paper": paper}}
            render.validate_brand(doc)
            errors = render.validate_spec_contrast(render.brand_theme(doc))
            self.assertTrue(errors and all(e.startswith(label) for e in errors), errors)

    def test_spec_values_win_over_brand(self) -> None:
        spec = {
            "brand": "brand.json",
            "palette_overrides": {"cyan": "#ffffff"},
            "light_palette_overrides": {"fg": "#000000"},
            "hero": {"wordmark": "Sample", "mark": {"path": "M0 0h24v24H0z"}},
        }
        doc = _brand()
        doc["mark"]["svg"] = "mark.svg"
        out = render.apply_brand(spec, doc, Path("."))
        self.assertNotIn("brand", out)
        self.assertEqual(out["palette_overrides"]["cyan"], "#ffffff")
        self.assertEqual(out["palette_overrides"]["bg"], "#14212b")
        self.assertEqual(out["light_palette_overrides"]["fg"], "#000000")
        self.assertEqual(out["hero"]["mark"], {"path": "M0 0h24v24H0z"})
        # The caller's spec is never mutated.
        self.assertEqual(spec["palette_overrides"], {"cyan": "#ffffff"})

        # A named palette supplies only the four accent hues the brand does not set.
        named = render.apply_brand({"palette": "obsidian-emerald", "light_palette": "warm-paper"}, _brand())
        plain = render.apply_brand({}, _brand())
        surfaces = [named["palette_overrides"][s] for s in render.CONTRAST_SURFACE_TOKENS]
        for tok in ("violet", "teal", "amber", "coral"):
            expected = render.adjust_color_for_contrast(
                render.PALETTES["obsidian-emerald"][tok], surfaces, min_ratio=4.5, prefer_lighter=True
            )
            self.assertEqual(named["palette_overrides"][tok], expected)
        self.assertNotEqual(named["palette_overrides"]["violet"], plain["palette_overrides"]["violet"])
        for tok in set(plain["palette_overrides"]) - {"violet", "teal", "amber", "coral"}:
            self.assertEqual(named["palette_overrides"][tok], plain["palette_overrides"][tok], tok)
        self.assertEqual(named["light_palette_overrides"], plain["light_palette_overrides"])

        # Overrides that are not objects are a plain error about the spec, not about the brand file.
        for key in ("palette_overrides", "light_palette_overrides"):
            with self.assertRaises(ValueError) as ctx:
                render.apply_brand({key: ["#ffffff"]}, _brand())
            self.assertIn(f"{key} must be an object", str(ctx.exception))

        # A spec that disables light mode stays dark-only.
        dark_only = render.apply_brand({"light_palette": None}, _brand())
        self.assertNotIn("light_palette_overrides", dark_only)
        self.assertFalse(render.has_light_mode(dark_only))

    def test_brand_mark_svg_fills_hero_mark_from_brand_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "brand").mkdir()
            (root / "brand" / "mark.svg").write_text(MARK_SVG, encoding="utf-8")
            (root / "brand" / "mark-light.svg").write_text(MARK_SVG, encoding="utf-8")
            doc = _brand()
            doc["mark"] = {"svg": "mark.svg", "svg_light": "mark-light.svg"}
            (root / "brand" / "brand.json").write_text(json.dumps(doc), encoding="utf-8")
            (root / "theme.json").write_text(json.dumps({"brand": "brand/brand.json"}), encoding="utf-8")
            (root / "readme").mkdir()
            spec_path = root / "readme" / "spec.json"
            spec_path.write_text(
                json.dumps({"extends": "../theme.json", "hero": {"wordmark": "Sample", "headline": ["Hello."]}}),
                encoding="utf-8",
            )

            # "brand" is resolved from the file that declares it, even through 'extends'.
            spec, deps = render.load_spec_with_deps(spec_path)
            self.assertIn(root / "brand" / "brand.json", deps)
            self.assertEqual(spec["hero"]["mark"]["svg_file"], str(root / "brand" / "mark.svg"))
            self.assertEqual(spec["hero"]["mark"]["light_svg_file"], str(root / "brand" / "mark-light.svg"))

            code, out, err = _run([str(spec_path), "-o", str(root / "out"), "--check", "--check-contrast"])
            self.assertEqual(code, 0, err)
            self.assertIn("M2 2h20v20H2z", (root / "out" / "hero.svg").read_text(encoding="utf-8"))

    def test_cli_brand_flag_wins_and_errors_are_one_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            other = _brand()
            other["colors"]["ink"] = "#101010"
            (root / "other.json").write_text(json.dumps(other), encoding="utf-8")
            code, _, err = _run(
                [str(EXAMPLE / "spec.json"), "-o", str(root / "out"), "--brand", str(root / "other.json"), "--check"]
            )
            self.assertEqual(code, 0, err)
            self.assertIn("#101010", (root / "out" / "hero.svg").read_text(encoding="utf-8"))
            self.assertNotIn("#14212b", (root / "out" / "hero.svg").read_text(encoding="utf-8"))

            other["brand"] = 3
            (root / "bad.json").write_text(json.dumps(other), encoding="utf-8")
            code, out, err = _run([str(EXAMPLE / "spec.json"), "-o", str(root / "bad"), "--brand", str(root / "bad.json")])
            self.assertEqual(code, 1)
            self.assertEqual(out, "")
            self.assertEqual(len(err.strip().splitlines()), 1)
            self.assertTrue(err.startswith("error: brand file "))
            self.assertIn("brand must be 1", err)
            self.assertFalse((root / "bad").exists())

            (root / "broken.json").write_text("{not json", encoding="utf-8")
            code, _, err = _run([str(EXAMPLE / "spec.json"), "-o", str(root / "bad"), "--brand", str(root / "broken.json")])
            self.assertEqual(code, 1)
            self.assertIn("is not JSON", err)

            code, _, err = _run([str(EXAMPLE / "spec.json"), "-o", str(root / "bad"), "--brand", str(root / "nope.json")])
            self.assertEqual(code, 1)
            self.assertEqual(err, f"error: brand file {root / 'nope.json'} is not a file\n")

            # A file that is not UTF-8 and a directory both give one plain line naming the brand file.
            (root / "latin.json").write_bytes(b'{"name": "Caf\xe9"}')
            code, _, err = _run([str(EXAMPLE / "spec.json"), "-o", str(root / "bad"), "--brand", str(root / "latin.json")])
            self.assertEqual(code, 1)
            self.assertEqual(err, f"error: brand file {root / 'latin.json'} is not UTF-8 text\n")

            # Only a regular file of at most 1 MB is read: no directory, no device.
            (root / "folder").mkdir()
            for other in (root / "folder", Path(os.devnull)):
                code, _, err = _run([str(EXAMPLE / "spec.json"), "-o", str(root / "bad"), "--brand", str(other)])
                self.assertEqual(code, 1)
                self.assertEqual(err, f"error: brand file {other.resolve()} is not a file\n")
            big = json.dumps(dict(_brand(), voice={"default": "x" * (1024 * 1024)}))
            (root / "big.json").write_text(big, encoding="utf-8")
            code, _, err = _run([str(EXAMPLE / "spec.json"), "-o", str(root / "bad"), "--brand", str(root / "big.json")])
            self.assertEqual(code, 1)
            self.assertEqual(err, f"error: brand file {root / 'big.json'} is larger than 1 MB\n")
            self.assertFalse((root / "bad").exists())

            # A UTF-8 byte order mark is accepted.
            (root / "bom.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(_brand()).encode("utf-8"))
            code, _, err = _run(
                [str(EXAMPLE / "spec.json"), "-o", str(root / "bom"), "--brand", str(root / "bom.json"), "--check"]
            )
            self.assertEqual(code, 0, err)

    def test_blank_brand_flag_is_refused_for_render_and_compile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "README.src.md").write_text("# Sample\n", encoding="utf-8")
            for blank in ("", "  "):
                for argv in (
                    [str(EXAMPLE / "spec.json"), "-o", str(root / "out")],
                    [str(ROOT / "examples" / "security-architect" / "spec.json"), "-o", str(root / "out")],
                    ["compile", str(root / "README.src.md"), "-o", str(root / "out"), "--readme", str(root / "R.md")],
                    ["compile", str(root / "README.src.md"), "--spec", str(EXAMPLE / "spec.json"), "-o", str(root / "out")],
                ):
                    code, out, err = _run([*argv, "--brand", blank])
                    self.assertEqual((code, out), (1, ""), argv)
                    self.assertEqual(err, f"error: brand file {blank!r} is not a file\n")
            self.assertFalse((root / "out").exists())

    def test_symlink_loops_and_unreadable_json_give_one_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            os.symlink(root / "b.json", root / "a.json")
            os.symlink(root / "a.json", root / "b.json")
            code, _, err = _run([str(EXAMPLE / "spec.json"), "-o", str(root / "out"), "--brand", str(root / "a.json")])
            self.assertEqual(code, 1)
            self.assertEqual(len(err.strip().splitlines()), 1)
            self.assertRegex(err, r"^error: brand file .*a\.json is not a file\n$")
            (root / "spec.json").write_text(json.dumps({"brand": "a.json"}), encoding="utf-8")
            code, _, err = _run([str(root / "spec.json"), "-o", str(root / "out")])
            self.assertEqual(code, 1)
            self.assertRegex(err, r"^error: brand file .*a\.json is not a file\n$")

            deep = root / "deep.json"
            deep.write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
            long_int = root / "long.json"
            long_int.write_text('{"brand": ' + "9" * 5000 + "}", encoding="utf-8")
            for path in (deep, long_int):
                code, _, err = _run([str(EXAMPLE / "spec.json"), "-o", str(root / "out"), "--brand", str(path)])
                self.assertEqual(code, 1)
                self.assertEqual(len(err.strip().splitlines()), 1)
                self.assertTrue(err.startswith(f"error: brand file {path} is not JSON: "), err[:200])
            self.assertFalse((root / "out").exists())

    def test_fix_contrast_keeps_a_branded_spec_following_its_brand(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            brand_path = root / "brand.json"
            brand_path.write_text(json.dumps(_brand()), encoding="utf-8")
            spec_path = root / "spec.json"
            raw = {"brand": "brand.json", "hero": {"wordmark": "Sample", "headline": ["Hello."]}}
            spec_path.write_text(json.dumps(raw), encoding="utf-8")

            # A branded spec that already passes is written back with no overrides at all.
            code, _, err = _run(["theme", "--check", str(spec_path), "--fix-contrast", "-o", str(spec_path)])
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(spec_path.read_text(encoding="utf-8")), raw)

            # Only what the spec set itself, or the fix changed, is written back.
            raw["palette_overrides"] = {"cyan": "#222222", "fg": "#f5f3ee"}
            spec_path.write_text(json.dumps(raw), encoding="utf-8")
            code, _, err = _run(["theme", "--check", str(spec_path), "--fix-contrast", "-o", str(spec_path)])
            self.assertEqual(code, 0, err)
            fixed = json.loads(spec_path.read_text(encoding="utf-8"))
            self.assertEqual(set(fixed["palette_overrides"]), {"cyan", "fg"})
            self.assertNotEqual(fixed["palette_overrides"]["cyan"], "#222222")
            self.assertEqual(fixed["palette_overrides"]["fg"], "#f5f3ee")
            self.assertNotIn("light_palette_overrides", fixed)
            self.assertEqual(fixed["brand"], "brand.json")
            code, _, err = _run(["theme", "--check", str(spec_path)])
            self.assertEqual(code, 0, err)

            # The spec still follows its brand: a new ink shows up in the next render.
            doc = _brand()
            doc["colors"]["ink"] = "#101820"
            brand_path.write_text(json.dumps(doc), encoding="utf-8")
            code, _, err = _run([str(spec_path), "-o", str(root / "out"), "--check", "--check-contrast"])
            self.assertEqual(code, 0, err)
            hero = (root / "out" / "hero.svg").read_text(encoding="utf-8")
            self.assertIn("#101820", hero)
            self.assertNotIn("#14212b", hero)

    def test_spec_brand_is_a_non_blank_relative_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "shared").mkdir()
            (root / "shared" / "brand.json").write_text(json.dumps(_brand()), encoding="utf-8")
            (root / "project").mkdir()
            spec_path = root / "project" / "spec.json"

            # ".." is allowed on purpose: one brand file serves several projects.
            spec_path.write_text(json.dumps({"brand": "../shared/brand.json"}), encoding="utf-8")
            self.assertEqual(render.load_spec(spec_path)["palette_overrides"]["bg"], "#14212b")

            # Refused even when --brand is given: not text, blank, or absolute.
            for bad, message in (
                (7, "brand must be a path to a brand file"),
                (None, "brand must be a path to a brand file"),
                ("", "brand must be a path to a brand file"),
                ("  ", "brand must be a path to a brand file"),
                (["brand.json"], "brand must be a path to a brand file"),
                (False, "brand must be a path to a brand file"),
                (str(root / "shared" / "brand.json"), "not an absolute one"),
            ):
                spec_path.write_text(json.dumps({"brand": bad}), encoding="utf-8")
                for extra in ([], ["--brand", str(EXAMPLE / "brand.json")]):
                    code, _, err = _run([str(spec_path), "-o", str(root / "bad"), *extra])
                    self.assertEqual(code, 1, (bad, extra))
                    self.assertIn(message, err)
                    self.assertEqual(len(err.strip().splitlines()), 1)
            self.assertFalse((root / "bad").exists())

    def test_branded_example_passes_contrast_with_brand_colors_only(self) -> None:
        raw = json.loads((EXAMPLE / "spec.json").read_text(encoding="utf-8"))
        for key in ("palette", "palette_overrides", "light_palette", "light_palette_overrides"):
            self.assertNotIn(key, raw)
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "assets"
            readme = Path(tmp) / "README.md"
            argv = [str(EXAMPLE / "spec.json"), "-o", str(out_dir), "--readme", str(readme)]
            code, out, err = _run([*argv, "--check", "--check-links", "--check-contrast"])
            self.assertEqual(code, 0, err)
            self.assertIn("rendered 12 SVG module(s)", out)
            self.assertIn("#f2b632", (out_dir / "hero.svg").read_text(encoding="utf-8"))
            self.assertIn("#f5f3ee", (out_dir / "hero-light.svg").read_text(encoding="utf-8"))
            code, _, err = _run([*argv, "--verify", "--check-contrast"])
            self.assertEqual(code, 0, err)

    def test_compile_accepts_brand_without_spec(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "README.src.md").write_text("# Sample\n\n## Usage\n\nPlain prose.\n", encoding="utf-8")
            code, _, err = _run(
                [
                    "compile",
                    str(root / "README.src.md"),
                    "--brand",
                    str(EXAMPLE / "brand.json"),
                    "-o",
                    str(root / "assets"),
                    "--readme",
                    str(root / "README.md"),
                    "--check",
                    "--check-contrast",
                ]
            )
            self.assertEqual(code, 0, err)
            svgs = sorted((root / "assets").glob("*.svg"))
            self.assertTrue(svgs)
            self.assertTrue(any("#f2b632" in p.read_text(encoding="utf-8") for p in svgs))


if __name__ == "__main__":
    unittest.main()
