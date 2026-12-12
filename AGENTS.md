# markframe -- Agent Authoring Guide

Read `SKILL.md` and `spec.schema.json` before authoring or editing any Markframe `spec.json`.

## 1. Brand Fidelity First (Never Rebrand a Project)

Markframe exists to express a project's **existing** identity cleanly in GitHub Markdown, never to invent an unrelated rebrand. Before picking colors, logos, or accents for any repository, resolve its brand strictly in this order:

1. **In-repo brand sources first:** inspect `brand/`, `assets/`, `tokens.css`, `theme.css`, `globals.css`, `docs/` stylesheets, `tailwind.config.*`, and existing local SVG marks. Run `markframe init <repo>` (which auto-detects local SVG marks, `brand/theme.json`, and CSS token files) or `markframe theme --from-css <file> --dual -o theme.json`.
2. **Official project website or published brand guide second:** when styling a project whose brand lives on its website or brand page, extract the official hex colors from that source (for example, `curl.se/logo` uses `#093754` and `#0F564D`; OpenSSL uses `#721412`).
3. **Tool-native visual language third:** if a project has no formal brand palette, draw from the tool's own recognizable output or site styling (for example, `jqlang.org` monochrome plus `JQ_COLORS` green/blue, or `rg` terminal red/magenta/green).
4. **Neutral fallback last:** only fall back to a neutral preset (`github-slate` + `warm-paper`) when the repository genuinely has no brand or visual conventions yet. Never slap an arbitrary neon, gold, or purple palette onto someone else's project.

## 2. Trademarks, Logos, and Top-of-Page Identity

- **Use only authorized logo artwork.** Embed a local repo SVG via `hero.mark` only when the repository owns or licenses that SVG. Never copy, trace, or alter a third-party trademarked logo without permission.
- **Show the project name immediately at the top.** Set `hero.wordmark` so the project name renders prominently at top-left even when `hero.mark` is omitted. Readers must never have to scroll past graphics to learn which project they are looking at.
- **Keep dark and light modes in the same hue family.** Adapt dark brand colors (such as deep maroon `#721412` or navy `#093754`) directly on light surfaces and lift them to accessible tints of the **same hue** on dark surfaces (`>= 4.5:1` WCAG AA contrast on `bg`, `card`, and `subcard`).

## 3. Structure, Headings, and Verification

- **Preserve the maintainer's prose and links.** Use `--update-readme` and named `<!-- markframe:block:<id> -->` slots instead of rewriting a repository's documentation. Never invent benchmarks, metrics, or claims not verified in the repository.
- **Use semantic heading hierarchy.** Use `section` blocks with `"level": 1 | 2 | 3` (`monograph`, `ledger`, `strip`, or `native`) and `"anchor": "<slug>"` so nav pills jump directly to styled headings and pass `--check-links`.
- **Verify every change before finishing:**
  - Target repo: `markframe <spec.json> -o <out> --asset-prefix <prefix> --update-readme README.md --check --clean --check-links` and `--verify --check-links`.
  - This repo: run `make check` on its own line and confirm exit code `0`.
