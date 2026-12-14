# Dual-Mode Compiler Demo

Write standard Markdown once in `README.src.md` and choose **`--mode hybrid`** (engineering repos) or **`--mode editorial`** (showcase/profile pages) without authoring paragraph-by-paragraph JSON. See [SKILL.md](../../SKILL.md) for all flags.

## Mode Comparison

| Mode | Best For | Prose & Links | Headings |
| :--- | :--- | :--- | :--- |
| `hybrid` | Open-source & engineering repos | Native Markdown (`Cmd+F` & links) | `inline` SVG badge + real `##` |
| `editorial` | Profiles, org homepages, launches | Dark/light SVG bands + link bar | `monograph` SVG + `<a id>` |

> [!TIP]
> **Escape hatch anywhere** — Prefix any single block with `<!-- markframe:raw -->` or wrap a region in `<!-- markframe:raw:start -->` / `<!-- markframe:raw:end -->` to pass raw Markdown or HTML through untouched.

## Quickstart

Install nothing. Compile the exact same source file in either mode:

```bash
# Engineering / OSS repo (default):
$ markframe compile README.src.md --mode hybrid -o ./assets --readme README.md
# Full visual profile / showcase:
$ markframe compile README.src.md --mode editorial --copy-fallback -o ./assets --readme README.md
```

- **Inline code chips** — backtick tokens like `--verify` and `"surface": "canvas"` typeset cleanly inside editorial SVG bands.
- **Safe link handling** — `--link-mode extract` surfaces clickable links beneath `<img>`, or `--link-mode native` keeps link-heavy paragraphs native.
- **Deterministic CI gate** — pass `--verify --check-links --check-contrast` to fail closed on drift.
