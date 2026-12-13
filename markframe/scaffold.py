"""Deterministic repository inspection and spec scaffolding (`markframe init`)."""

from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from markframe.metrics import (
    README_END_MARKER,
    README_START_MARKER,
    _strip_inline_code_spans,
    chip_width,
    github_heading_slug,
    is_managed_svg_name,
    measure_text_px,
    nav_pill_width,
    slugify,
    wrap_text_lines,
)
from markframe.palettes import PALETTES, _is_light_preset, load_spec, resolve_palette
from markframe.theme import (
    _extract_svg_brand_colors,
    extract_dual_palette_from_css,
    extract_dual_palette_from_svg,
    extract_palette_from_css,
    extract_palette_from_svg,
)
from markframe.validate import (
    SAFE_VIEWBOX_RE,
    _local_tag,
    load_mark_artwork,
    load_mark_geometry,
    validate_layout,
    validate_svg,
)

def _strip_markdown_inline(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[*_~]+", "", text)
    return " ".join(text.split()).strip()


def _fit_single_line(
    text: str,
    max_px: float,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
    letter_spacing: float = 0.0,
) -> str:
    clean = " ".join(text.split()).strip()
    if not clean:
        return ""
    if measure_text_px(clean, font_size, family=family, bold=bold, letter_spacing=letter_spacing) <= max_px:
        return clean
    words = clean.split()
    kept: list[str] = []
    for word in words:
        cand = " ".join([*kept, word])
        if measure_text_px(cand, font_size, family=family, bold=bold, letter_spacing=letter_spacing) <= max_px:
            kept.append(word)
        else:
            break
    if kept:
        return " ".join(kept)
    out = clean
    while len(out) > 1 and measure_text_px(out, font_size, family=family, bold=bold, letter_spacing=letter_spacing) > max_px:
        out = out[:-1]
    return out.strip()


def _fit_wrapped_lines(
    text: str,
    max_px: float,
    max_lines: int,
    font_size: float,
    family: str = "sans",
    bold: bool = False,
) -> list[str]:
    clean = " ".join(text.split()).strip()
    if not clean or max_lines <= 0:
        return []
    # Clamp any single unbreakable token (e.g. long URL or package name) before wrapping.
    safe_words = [
        _fit_single_line(word, max_px, font_size, family=family, bold=bold)
        if measure_text_px(word, font_size, family=family, bold=bold) > max_px
        else word
        for word in clean.split()
    ]
    lines = wrap_text_lines(" ".join(safe_words), max_px, max_lines, font_size, family=family, bold=bold)
    clamped: list[str] = []
    for idx, line in enumerate(lines):
        if measure_text_px(line, font_size, family=family, bold=bold) > max_px:
            fitted = _fit_single_line(line, max_px - 12, font_size, family=family, bold=bold)
            if idx == len(lines) - 1 and fitted and not fitted.endswith((".", "!", "?", "...")):
                candidate = fitted.rstrip(",;:- ") + "..."
                if measure_text_px(candidate, font_size, family=family, bold=bold) <= max_px:
                    fitted = candidate
            line = fitted
        if line:
            clamped.append(line)
    return clamped


def _parse_readme_summary(readme_path: Path) -> tuple[str, str, list[tuple[str, str]]]:
    """Extract (h1_title, first_paragraph, [(h2_title, slug), ...]) from README.md."""
    if not readme_path.is_file():
        return "", "", []
    text = readme_path.read_text(encoding="utf-8", errors="ignore")
    start_idx = text.find(README_START_MARKER)
    end_idx = text.find(README_END_MARKER)
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        text = text[:start_idx] + text[end_idx + len(README_END_MARKER) :]

    h1 = ""
    h2s: list[tuple[str, str]] = []
    heading_counts: dict[str, int] = {}
    para_lines: list[str] = []
    fence_char = ""
    fence_len = 0
    found_para = False

    for raw_line in text.splitlines():
        m_fence = re.match(r"^ {0,3}(`{3,}|~{3,})", raw_line)
        if m_fence:
            marker = m_fence.group(1)
            if not fence_char:
                fence_char, fence_len = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and raw_line[m_fence.end() :].strip() == "":
                fence_char, fence_len = "", 0
            if para_lines:
                found_para = True
            continue
        if fence_char:
            continue
        m_any_h = re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", raw_line)
        if m_any_h:
            hashes, raw_heading = m_any_h.group(1), m_any_h.group(2)
            base_slug = github_heading_slug(raw_heading)
            unique_slug = ""
            if base_slug:
                seen = heading_counts.get(base_slug, 0)
                heading_counts[base_slug] = seen + 1
                unique_slug = base_slug if seen == 0 else f"{base_slug}-{seen}"
            if len(hashes) == 1 and not h1:
                h1 = _strip_markdown_inline(raw_heading)
                continue
            if len(hashes) == 2:
                if para_lines:
                    found_para = True
                heading = _strip_markdown_inline(raw_heading)
                if heading and unique_slug:
                    h2s.append((heading, unique_slug))
                continue
        stripped = raw_line.strip()
        if not found_para:
            if not stripped:
                if para_lines:
                    found_para = True
                continue
            if stripped.startswith(("#", "<", "![", "[![", "---", "***", "|", ">", "- ", "* ")):
                continue
            cleaned = _strip_markdown_inline(stripped)
            if cleaned:
                para_lines.append(cleaned)

    return h1, " ".join(para_lines).strip(), h2s


def _detect_repo_metadata(repo_dir: Path) -> dict[str, Any]:
    """Deterministically inspect repo manifests, docs, gate, and brand marks."""
    stacks: list[str] = []
    pkg_name = ""
    pkg_desc = ""

    cargo = repo_dir / "Cargo.toml"
    if cargo.is_file():
        stacks.append("Rust")
        txt = cargo.read_text(encoding="utf-8", errors="ignore")
        m_n = re.search(r'(?m)^name\s*=\s*"([^"]+)"', txt)
        m_d = re.search(r'(?m)^description\s*=\s*"([^"]+)"', txt)
        if m_n and not pkg_name:
            pkg_name = m_n.group(1).strip()
        if m_d and not pkg_desc:
            pkg_desc = m_d.group(1).strip()

    gomod = repo_dir / "go.mod"
    if gomod.is_file():
        stacks.append("Go")
        txt = gomod.read_text(encoding="utf-8", errors="ignore")
        m_mod = re.search(r"(?m)^module\s+(\S+)", txt)
        if m_mod and not pkg_name:
            pkg_name = m_mod.group(1).rstrip("/").rsplit("/", 1)[-1]

    if (repo_dir / "Package.swift").is_file() or (repo_dir / "app" / "Package.swift").is_file():
        stacks.append("Swift")

    pyproj = repo_dir / "pyproject.toml"
    if pyproj.is_file():
        stacks.append("Python")
        txt = pyproj.read_text(encoding="utf-8", errors="ignore")
        m_n = re.search(r'(?m)^name\s*=\s*"([^"]+)"', txt)
        m_d = re.search(r'(?m)^description\s*=\s*"([^"]+)"', txt)
        if m_n and not pkg_name:
            pkg_name = m_n.group(1).strip()
        if m_d and not pkg_desc:
            pkg_desc = m_d.group(1).strip()

    pkgjson = repo_dir / "package.json"
    if pkgjson.is_file():
        try:
            pj = json.loads(pkgjson.read_text(encoding="utf-8", errors="ignore"))
        except json.JSONDecodeError:
            pj = {}
        if isinstance(pj, dict):
            has_ts = (repo_dir / "tsconfig.json").is_file() or "typescript" in str(pj.get("devDependencies", {}))
            stacks.append("TypeScript" if has_ts else "Node.js")
            if pj.get("name") and not pkg_name:
                pkg_name = str(pj["name"]).rsplit("/", 1)[-1]
            if pj.get("description") and not pkg_desc:
                pkg_desc = str(pj["description"]).strip()

    if not stacks and any(repo_dir.glob("scripts/*.py")):
        stacks.append("Python 3")

    gate_cmd = ""
    if (repo_dir / "hack" / "ci.sh").is_file():
        gate_cmd = "sh hack/ci.sh"
    elif (repo_dir / "Makefile").is_file():
        mk = (repo_dir / "Makefile").read_text(encoding="utf-8", errors="ignore")
        if re.search(r"(?m)^check\s*:", mk):
            gate_cmd = "make check"
        elif re.search(r"(?m)^test\s*:", mk):
            gate_cmd = "make test"

    license_name = ""
    lic_file = repo_dir / "LICENSE"
    if lic_file.is_file():
        lic_txt = lic_file.read_text(encoding="utf-8", errors="ignore")[:400]
        if "Apache License" in lic_txt:
            license_name = "Apache-2.0"
        elif "MIT License" in lic_txt:
            license_name = "MIT"

    return {
        "stacks": stacks,
        "pkg_name": pkg_name,
        "pkg_desc": pkg_desc,
        "gate_cmd": gate_cmd,
        "license": license_name,
    }


def _is_within_dir(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root.resolve())
    except OSError:
        return False


def _discover_brand_mark(repo_dir: Path) -> tuple[Path, bool] | None:
    """Find a valid non-generated brand mark SVG in brand/ or assets/ within repo_dir."""
    resolved_repo = repo_dir.resolve()
    candidates: list[Path] = []
    for folder in (resolved_repo / "brand", resolved_repo / "assets"):
        if folder.is_dir() and _is_within_dir(folder, resolved_repo):
            for svg in sorted(folder.glob("*.svg")):
                if not is_managed_svg_name(svg.name) and _is_within_dir(svg, resolved_repo):
                    candidates.append(svg)
    for svg in candidates:
        try:
            raw = svg.read_text(encoding="utf-8")
            validate_svg(raw, str(svg))
            root = ET.fromstring(raw)
            if not SAFE_VIEWBOX_RE.fullmatch(str(root.attrib.get("viewBox", ""))):
                continue
            fills = {
                (el.attrib.get("fill") or "").strip().lower()
                for el in root.iter()
                if el.attrib.get("fill") and el.attrib.get("fill").strip().lower() not in ("none", "currentcolor")
            }
            has_grad = any(_local_tag(el.tag) in ("linearGradient", "radialGradient") for el in root.iter())
            preserve = has_grad or len(fills) > 1
            if preserve:
                load_mark_artwork({"svg_file": str(svg), "preserve_colors": True})
            else:
                load_mark_geometry({"svg_file": str(svg)})
            return svg, preserve
        except (ValueError, ET.ParseError, OSError):
            continue
    return None


_BRAND_CSS_CANDIDATES: tuple[str, ...] = (
    "brand/tokens.css",
    "brand/theme.css",
    "brand/brand.css",
    "tokens.css",
    "theme.css",
    "brand.css",
    "globals.css",
    "styles/tokens.css",
    "styles/theme.css",
    "styles/globals.css",
    "app/globals.css",
    "src/styles/tokens.css",
    "src/styles/theme.css",
    "src/styles/globals.css",
    "src/index.css",
    "src/app/globals.css",
    "assets/tokens.css",
    "assets/theme.css",
    "docs/tokens.css",
    "docs/theme.css",
)

_MARKFRAME_THEME_REQUIRED_ANY = frozenset(
    {"palette", "palette_overrides", "light_palette", "light_palette_overrides", "extends"}
)
_MARKFRAME_THEME_ALLOWED_KEYS = frozenset(
    {
        "$schema",
        "extends",
        "palette",
        "palette_overrides",
        "light_palette",
        "light_palette_overrides",
        "surface",
        "diagram_preference",
        "auto_wrap",
        "hero",
    }
)


def _extract_css_for_palette(css_text: str, base_palette: str) -> dict[str, Any]:
    if _is_light_preset(base_palette):
        return extract_palette_from_css(css_text, base_palette=base_palette)
    return extract_dual_palette_from_css(css_text, base_palette=base_palette)


def _discover_brand_css(repo_dir: Path, base_palette: str = "spectral-navy") -> tuple[Path, dict[str, Any]] | None:
    """Find the first canonical CSS token stylesheet inside repo_dir yielding Markframe palette overrides."""
    resolved_repo = repo_dir.resolve()
    for rel in _BRAND_CSS_CANDIDATES:
        candidate = resolved_repo / rel
        if not candidate.is_file() or not _is_within_dir(candidate, resolved_repo):
            continue
        try:
            if candidate.stat().st_size > 262_144:
                continue
            css_text = candidate.read_text(encoding="utf-8", errors="ignore")
            extracted = _extract_css_for_palette(css_text, base_palette=base_palette)
        except (OSError, ValueError):
            continue
        if extracted.get("palette_overrides") or extracted.get("light_palette_overrides"):
            return candidate, extracted
    return None


def _discover_brand_theme(repo_dir: Path, spec_out: Path | None) -> str | None:
    """Find a valid Markframe brand/theme.json inside repo_dir and return its relative path from spec_out."""
    resolved_repo = repo_dir.resolve()
    candidate = resolved_repo / "brand" / "theme.json"
    if not candidate.is_file() or not _is_within_dir(candidate, resolved_repo):
        return None
    resolved_cand = candidate.resolve()
    if spec_out is not None:
        resolved_out = spec_out.resolve()
        if resolved_out == resolved_cand:
            return None
        if not _is_within_dir(resolved_out.parent, resolved_repo):
            return None
    try:
        raw_data = json.loads(resolved_cand.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(raw_data, dict):
        return None
    keys = set(raw_data.keys())
    if not (keys & _MARKFRAME_THEME_REQUIRED_ANY) or not keys.issubset(_MARKFRAME_THEME_ALLOWED_KEYS):
        return None
    try:
        loaded = load_spec(resolved_cand)
        resolve_palette(loaded)
        if loaded.get("light_palette") is not None:
            resolve_palette(loaded, palette_key="light_palette", overrides_key="light_palette_overrides")
        if validate_layout(loaded):
            return None
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    spec_dir = spec_out.resolve().parent if spec_out is not None else resolved_repo
    try:
        return Path(os.path.relpath(resolved_cand, spec_dir)).as_posix()
    except ValueError:
        return None


def scaffold_spec_from_repo(
    repo_dir: Path,
    palette: str = "spectral-navy",
    extends: str | None = None,
    spec_out: Path | None = None,
    from_css: Path | None = None,
) -> dict[str, Any]:
    """Deterministically build a layout- and link-valid starter spec.json from a repo."""
    resolved_repo = repo_dir.resolve()
    meta = _detect_repo_metadata(resolved_repo)
    h1, first_para, h2s = _parse_readme_summary(resolved_repo / "README.md")

    project_name = h1 or meta["pkg_name"] or resolved_repo.name
    stacks: list[str] = meta["stacks"]
    gate_cmd: str = meta["gate_cmd"]
    license_name: str = meta["license"]

    mark_info = _discover_brand_mark(resolved_repo)
    has_lockup = mark_info is not None
    left_max_w = 480
    header_max_w = (516 - 86) if has_lockup else 480

    eyebrow_parts = [s.upper() for s in stacks[:2]] or ["REPOSITORY"]
    if license_name:
        eyebrow_parts.append(license_name.upper())
    eyebrow = _fit_single_line(
        "  ·  ".join(eyebrow_parts),
        header_max_w,
        10.5 if has_lockup else 11.0,
        family="mono",
        bold=True,
        letter_spacing=1.4 if has_lockup else 1.5,
    )

    hl_size = 29 if has_lockup else 30
    headline = _fit_wrapped_lines(project_name, left_max_w, 2, hl_size, family="serif", bold=True)
    if not headline:
        headline = [_fit_single_line(resolved_repo.name, left_max_w, hl_size, family="serif", bold=True)]

    raw_desc = first_para or meta["pkg_desc"] or f"Self-contained documentation and tooling for {project_name}."
    subtitle = _fit_wrapped_lines(raw_desc, left_max_w, 2, 13.5, family="sans")

    chip_candidates: list[tuple[str, str]] = []
    accents = ("cyan", "blue", "violet", "teal")
    for idx, st in enumerate(stacks[:2]):
        chip_candidates.append((st, accents[idx]))
    if gate_cmd:
        chip_candidates.append((gate_cmd, "teal"))
    elif license_name:
        chip_candidates.append((license_name, "violet"))
    if not chip_candidates:
        chip_candidates.append(("Local First", "cyan"))

    chips: list[dict[str, str]] = []
    used_w = 0
    for label, acc in chip_candidates[:3]:
        cw = chip_width({"label": label})
        next_w = used_w + (10 if chips else 0) + cw
        if 36 + next_w <= 516:
            chips.append({"label": label, "accent": acc})
            used_w = next_w

    status_text = _fit_single_line(
        f"gate: {gate_cmd}" if gate_cmd else "layout: verified  ·  svg: safe",
        231,
        10.0,
        family="mono",
    )
    center_title = _fit_single_line(project_name.upper(), 72, 10.5, family="mono", bold=True)
    hero: dict[str, Any] = {
        "eyebrow": eyebrow,
        "headline": headline,
        "subtitle": subtitle,
        "alt": f"{project_name} -- {' '.join(headline)}",
        "chips": chips,
        "schematic": {
            "title": "PROJECT OVERVIEW",
            "left": {"title": "SRC", "sub": (stacks[0].lower() if stacks else "code")[:10]},
            "center": {"title": center_title or "CORE", "sub1": "verified", "sub2": "local"},
            "right": {"title": "OUT", "sub": "ready"},
            "status": status_text,
            "status_accent": "teal",
        },
    }

    if mark_info is not None:
        mark_svg, preserve_colors = mark_info
        spec_dir = spec_out.resolve().parent if spec_out is not None else resolved_repo
        try:
            rel_mark = Path(os.path.relpath(mark_svg.resolve(), spec_dir)).as_posix()
        except ValueError:
            rel_mark = str(mark_svg.resolve())
        hero["wordmark"] = _fit_single_line(project_name, header_max_w, 16, family="mono", bold=True, letter_spacing=0.4)
        mark_obj: dict[str, Any] = {"svg_file": rel_mark}
        if preserve_colors:
            mark_obj["preserve_colors"] = True
        else:
            mark_obj["fill"] = "#ffffff"
        hero["mark"] = mark_obj

    nav: list[dict[str, str]] = []
    nav_accents = ("cyan", "teal", "blue", "violet", "amber")
    canonical_docs = [
        ("Design", "docs/DESIGN.md"),
        ("Phases", "docs/PHASES.md"),
        ("Roadmap", "ROADMAP.md"),
        ("Docs", "docs/README.md"),
        ("Contributing", "CONTRIBUTING.md"),
        ("Skill", "SKILL.md"),
    ]
    used_nav_urls: set[str] = set()
    used_nav_slugs: set[str] = set()
    for label, rel_path in canonical_docs:
        if len(nav) >= 4:
            break
        item_slug = slugify(label)
        if (resolved_repo / rel_path).exists() and item_slug not in used_nav_slugs:
            nav.append({"label": label, "url": f"./{rel_path}", "accent": nav_accents[len(nav) % len(nav_accents)]})
            used_nav_urls.add(f"./{rel_path}")
            used_nav_slugs.add(item_slug)
    for heading, slug in h2s:
        if len(nav) >= 4:
            break
        url = f"#{slug}"
        if url in used_nav_urls:
            continue
        short_label = _fit_single_line(heading, 140, 12.0, family="sans")
        if not short_label:
            continue
        item_slug = slugify(short_label)
        if item_slug in used_nav_slugs or item_slug.endswith("-light"):
            continue
        nav.append({"label": short_label, "url": url, "accent": nav_accents[len(nav) % len(nav_accents)]})
        used_nav_urls.add(url)
        used_nav_slugs.add(item_slug)

    while nav and (sum(nav_pill_width(item) for item in nav) + 6 * max(0, len(nav) - 1)) > 860:
        nav.pop()

    dir_catalog = [
        ("src", "CORE SOURCE", "Source Implementation", "Core modules, entrypoints, and domain logic."),
        ("cmd", "CLI ENTRYPOINTS", "Command Binaries", "Executable commands and CLI argument wiring."),
        ("pkg", "PACKAGES", "Reusable Packages", "Shared internal libraries and exported interfaces."),
        ("scripts", "TOOLING", "Automation & Scripts", "Zero-dependency build, render, and helper scripts."),
        ("docs", "DOCUMENTATION", "Guides & Architecture", "Design notes, quickstart guides, and references."),
        ("tests", "VERIFICATION", "Automated Test Suite", "Unit and integration tests pinning core behavior."),
        ("examples", "EXAMPLES", "Runnable Examples", "Sample configurations and reference walkthroughs."),
        ("app", "APPLICATION", "Desktop / App Shell", "User-facing application workspace and views."),
        ("rules", "RULE PACKS", "Declarative Rules", "Structured rule definitions and data tables."),
        ("crates", "RUST CRATES", "Workspace Crates", "Modular Rust crates and native library targets."),
    ]
    cards: list[dict[str, Any]] = []
    used_card_slugs: set[str] = set()
    for dname, eyebrow_txt, title_txt, desc_txt in dir_catalog:
        if len(cards) >= 4:
            break
        dpath = resolved_repo / dname
        if not dpath.is_dir():
            continue
        c_slug = slugify(dname)
        if c_slug in used_card_slugs:
            continue
        entries = [p for p in dpath.iterdir() if not p.name.startswith(".")]
        footer = _fit_single_line(
            f"{dname.upper()}/  ·  {len(entries)} item{'s' if len(entries) != 1 else ''}",
            378,
            10.5,
            family="mono",
        )
        cards.append(
            {
                "slug": c_slug,
                "eyebrow": eyebrow_txt,
                "title": _fit_single_line(title_txt, 378, 19, family="serif", bold=True),
                "url": f"./{dname}/",
                "accent": nav_accents[len(cards) % len(nav_accents)],
                "lines": _fit_wrapped_lines(desc_txt, 378, 2, 12.5, family="sans"),
                "footer": footer,
            }
        )
        used_card_slugs.add(c_slug)

    if len(cards) < 2:
        for heading, slug in h2s:
            if len(cards) >= 2:
                break
            c_slug = slugify(slug)
            if c_slug in used_card_slugs or c_slug.endswith("-light"):
                continue
            cards.append(
                {
                    "slug": c_slug,
                    "eyebrow": "SECTION",
                    "title": _fit_single_line(heading, 378, 19, family="serif", bold=True),
                    "url": f"#{slug}",
                    "accent": nav_accents[len(cards) % len(nav_accents)],
                    "lines": _fit_wrapped_lines(f"Jump directly to the {heading} section in README.md.", 378, 2, 12.5, family="sans"),
                    "footer": _fit_single_line(f"README  ·  #{slug}", 378, 10.5, family="mono"),
                }
            )
            used_card_slugs.add(c_slug)

    if len(cards) == 3:
        cards = cards[:2]

    spec: dict[str, Any] = {
        "$schema": "https://raw.githubusercontent.com/grassclaw/markframe/main/spec.schema.json",
    }
    if extends and from_css is not None:
        raise ValueError("--extends and --from-css are mutually exclusive")
    if extends:
        spec["extends"] = extends
    elif from_css is not None:
        css_text = from_css.read_text(encoding="utf-8")
        extracted = _extract_css_for_palette(css_text, base_palette=palette)
        spec.update(extracted)
    else:
        auto_theme = _discover_brand_theme(resolved_repo, spec_out)
        if auto_theme:
            spec["extends"] = auto_theme
        else:
            auto_css = _discover_brand_css(resolved_repo, base_palette=palette)
            if auto_css is not None:
                _, extracted = auto_css
                spec.update(extracted)
            elif mark_info is not None:
                mark_path_for_pal, _ = mark_info
                try:
                    svg_txt = mark_path_for_pal.read_text(encoding="utf-8")
                    chromatic, _ = _extract_svg_brand_colors(svg_txt)
                except (OSError, ValueError):
                    chromatic = []
                if chromatic:
                    if _is_light_preset(palette):
                        spec.update(extract_palette_from_svg(svg_txt, base_palette=palette))
                    else:
                        spec.update(extract_dual_palette_from_svg(svg_txt, base_palette=palette))
                else:
                    spec["palette"] = palette
            else:
                spec["palette"] = palette
    spec["hero"] = hero
    if nav:
        spec["nav"] = nav
    if cards:
        spec["cards"] = cards
    spec["attribution"] = False
    spec["divider"] = True
    return spec

