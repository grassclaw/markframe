---
name: markframe
description: Frame the current repository's README with Markframe (brand discovery, hybrid or editorial mode, live preview, and deterministic verification).
---

Frame this repository's `README.md` using **Markframe** (deterministic zero-dependency Python 3.9+ CLI).

## Steps

1. **Check CLI availability:**
   - Run `markframe --version` (or `uvx markframe --version`).
   - If not installed yet, run via `uvx markframe ...` (once published on PyPI) or install cleanly with `pip install git+https://github.com/grassclaw/markframe.git`.
2. **Resolve the repository's real brand first (never invent an unrelated rebrand):**
   - Inspect in-repo assets (`brand/`, `assets/`, `tokens.css`, `theme.css`, `globals.css`, `docs/`, owned SVG logos).
   - If CSS tokens or an owned SVG logo exist, extract a dual dark/light WCAG AA theme:
     - `markframe theme --from-css <file> --dual --fix-contrast -o brand/theme.json`
     - or `markframe theme --from-svg <logo.svg> --dual -o brand/theme.json`
3. **Pick the right authoring workflow:**
   - **Engineering / open-source repo (recommended default):**
     - Scaffold with `markframe init . --full --render --update-readme README.md` (or compile plain Markdown via `markframe compile README.src.md --mode hybrid --spec spec.json -o ./assets --readme README.md --check --clean --check-links`).
     - Keep running prose, inline links, `Cmd+F`, and copyable code fences as native Markdown; use `section` `inline` headers, `booktabs` tables with `copy_fallback: true`, `callout` alerts, and at most 1-2 signature `prose`/`list` highlight blocks.
   - **Profile, org homepage, or showcase page:**
     - Compile plain Markdown via `markframe compile README.src.md --mode editorial --spec spec.json -o ./assets --readme README.md --copy-fallback --check --clean --check-links`.
4. **Verify and preview before finishing:**
   - Run `--check --clean --check-links --warn-mobile` and confirm non-mutating `--verify --check-links` exits `0`.
   - Open a live dark/light/mobile preview with `markframe preview brand/readme/spec.json --readme README.md` (or your `<spec.json>` path; add `--export-html preview.html` for a standalone snapshot).
