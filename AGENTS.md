# markframe -- Agent Authoring Guide

Read `SKILL.md` and `spec.schema.json` before authoring or editing any Markframe `spec.json`.

## 1. Brand Fidelity First (Never Rebrand a Project)

Markframe exists to express a project's **existing** identity cleanly in GitHub Markdown, never to invent an unrelated rebrand. Before picking colors, logos, or accents for any repository, resolve its brand strictly in this order:

1. **In-repo brand sources first:** when the repository already keeps a shared brand file (`brand.schema.json` format), point the spec at it with `"brand": "brand.json"` (or `--brand`) and let it derive the dark and light tokens. Otherwise inspect `brand/`, `assets/`, `tokens.css`, `theme.css`, `globals.css`, `docs/` stylesheets, `tailwind.config.*`, and existing local SVG marks. Run `markframe init <repo>` (which auto-detects local SVG marks, `brand/theme.json`, CSS token files, and chromatic brand hues from owned SVG logos), `markframe theme --from-css <file> --dual --fix-contrast -o theme.json`, or `markframe theme --from-svg <logo.svg> --dual -o theme.json`.
2. **Official project website or published brand guide second:** when styling a project whose brand lives on its website or brand page, extract the official hex colors from that source (for example, `curl.se/logo` uses `#093754` and `#0F564D`; OpenSSL uses `#721412`).
3. **Tool-native visual language third:** if a project has no formal brand palette, draw from the tool's own recognizable output or site styling (for example, `jqlang.org` monochrome plus `JQ_COLORS` green/blue, or `rg` terminal red/magenta/green).
4. **Neutral fallback last:** only fall back to a neutral preset (`github-slate` + `warm-paper`) when the repository genuinely has no brand or visual conventions yet. Never slap an arbitrary neon, gold, or purple palette onto someone else's project.

## 2. Trademarks, Logos, and Top-of-Page Identity

- **Use only authorized logo artwork.** Embed a local repo SVG via `hero.mark` only when the repository owns or licenses that SVG. Never copy, trace, or alter a third-party trademarked logo without permission. Use optional `hero.mark.light_svg_file`, `light_fill`, and `light_tile_*` overrides when light canvases need distinct mark contrast.
- **Show the project name immediately at the top.** Set `hero.wordmark` so the project name renders prominently at top-left even when `hero.mark` is omitted. Readers must never have to scroll past graphics to learn which project they are looking at.
- **Keep dark and light modes in the same hue family at WCAG AA contrast.** Adapt dark brand colors (such as deep maroon `#721412` or navy `#093754`) directly on light surfaces and lift them to accessible tints of the **same hue** on dark surfaces (`>= 4.5:1` WCAG AA contrast on `bg`, `card`, `subcard`, and `chip`). Enforce with `--check-contrast` or auto-adjust with `markframe theme --check <file> --fix-contrast` (note: built-in presets intentionally have quieter `dim` tokens below `4.5:1` by default, so run `--fix-contrast` or specify AA overrides when enabling `--check-contrast`).

## 3. Structure, Headings, and Verification

- **Preserve the maintainer's prose and links.** Use `--update-readme`, named `<!-- markframe:block:<id> -->` slots, and `"attribution": "footer"` (`<!-- markframe:footer:start/end -->`) instead of rewriting a repository's documentation. Use `markframe init <repo> --full` to scaffold H2 monograph headings and compact booktabs tables cleanly. Never invent benchmarks, metrics, or claims not verified in the repository.
- **Use semantic heading hierarchy and editorial body modules.** Use `section` blocks (`monograph`, `split`, `kicker`, `inline`, `ledger`, `strip`, or `native`) with `"level": 1 | 2 | 3`, optional `"lead"`, and `"anchor": "<slug>"` so nav pills jump directly to styled headings and pass `--check-links` (prefer `"variant": "inline"` when keeping native GitHub TOC and `Cmd+F` searchability on real `##` headings). Use `prose` (`marginalia`, `editorial`) and `list` (`grid`, `ruled`) with optional `"copy_fallback": true` to replace dense stock bullet walls while keeping long copy and multi-link paragraphs in real Markdown.
- **Choose the right authoring mode (`hybrid` vs `editorial`).** Use `markframe compile README.src.md --mode hybrid` (default) or standard `spec.json` slots for engineering and open-source repos (keeps prose, inline links, `Cmd+F`, and 1-click code copy native while styling headers via `inline`, tables via `booktabs`, and alerts via `callout`). Use `markframe compile README.src.md --mode editorial` (with `--link-mode extract|native`, optional `--copy-fallback`, and `<!-- markframe:raw -->` escapes) for profile, org homepage, and launch pages that want unified dark/light SVG typography top-to-bottom without hand-writing JSON per paragraph.
- **Preview and verify every change before finishing:**
  - Full-page preview: `markframe preview <spec.json> --readme README.md [--export-html preview.html]`
  - Target repo: `markframe <spec.json> -o <out> --asset-prefix <prefix> --update-readme README.md --check --clean --check-links --check-contrast --warn-mobile` and `--verify --check-links --check-contrast`.
  - This repo: run `make check` on its own line and confirm exit code `0`.
