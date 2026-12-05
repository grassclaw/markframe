---
name: markframe
description: Turn plain GitHub Markdown profiles and project READMEs into crisp, webpage-grade layouts using self-hosted, GitHub-safe SVG modules with zero external badge servers or third-party widget timeouts.
---

# markframe

Use this skill whenever a user wants a GitHub profile README (`<user>/<user>/README.md`)
or project `README.md` to look like an editorial dark- or light-mode webpage instead of
stock Markdown or `shields.io` badge soup.

## Core Design Rules

1. **Self-hosted SVGs only.** Commit generated SVGs under `./assets/` in the target repo.
   Never depend on third-party stat cards (e.g. Vercel widgets) or external badge servers
   that rate-limit, time out, or clash with the layout.
2. **Restraint beats banner soup.** Keep display headlines crisp solid foreground text
   (white on dark, ink on light). Reserve multi-stop gradients for 2-3px structural
   hairlines and thin schematic borders -- not noisy text fills or oversized banners.
3. **Never duplicate GitHub chrome.** On a profile README, the left sidebar already shows
   the avatar, name, and handle. Open straight into the positioning headline.
4. **GitHub-safe SVG only.** Pure SVG geometry (`rect`, `circle`, `line`, `polygon`,
   `text`, `linearGradient`, `radialGradient`, `pattern`, `clipPath`) and standard system
   font stacks. Never emit `<script>`, `<foreignObject>`, inline event handlers, or
   external `@import` URLs.
5. **Prevent 2-column card wrap.** In GitHub Markdown, place two bento cards per row using
   `width="48.8%"` separated by `&nbsp;` inside `<p align="center">` so desktop viewports
   never wrap pairs onto stacked single lines.
6. **Keep links real and accessible.** Every clickable card gets an `<a>` wrapper and
   meaningful `alt` text; keep individual secondary links (speaking, publications,
   companions) as real HTML/Markdown links in a compact footer.

## Workflow

1. **Scaffold deterministically first (zero AI boilerplate).**
   - Extract shared org tokens once if a brand CSS file exists:
     `python3 scripts/render.py theme --from-css tokens.css -o theme.json`
   - Scaffold a valid starter `spec.json` from repo manifests, README headings, docs, and brand marks:
     `python3 scripts/render.py init /path/to/repo --extends ../theme.json`
     (`--extends` is written verbatim and resolved relative to the generated `spec.json`, e.g. `../theme.json` from `brand/readme/spec.json` points to `brand/theme.json`).
   - Reference `"$schema"` ([spec.schema.json](spec.schema.json)) for editor validation, and use plain strings (or `"auto_wrap": true`) for subtitles, card descriptions, and feature pillar bodies so `render.py` wraps lines deterministically using proportional glyph metrics instead of manual char counting.
   - Optionally set `"light_palette": "warm-paper"` to emit paired `*-light.svg` modules and native GitHub `<picture>` light/dark switching.
2. **Polish copy only where needed.** Refine the headline, subtitle, schematic labels, or showcase card prose while keeping real verified repo links.
3. **Render, prune orphans, and verify:**
   ```bash
   # Full README generation (e.g. GitHub profile README):
   python3 scripts/render.py spec.json -o ./assets --readme README.md --check --clean

   # Non-destructive header update for an existing project README:
   python3 scripts/render.py brand/readme/spec.json \
     -o ./brand/readme --asset-prefix ./brand/readme \
     --update-readme README.md --check --clean --check-links

   # Non-mutating CI drift gate:
   python3 scripts/render.py brand/readme/spec.json \
     -o ./brand/readme --asset-prefix ./brand/readme \
     --update-readme README.md --verify --check-links
   ```
   `--update-readme` manages only the block between `<!-- markframe:start -->` and
   `<!-- markframe:end -->` (prepending it on first run) so existing prose, quickstarts,
   and tables remain untouched. Set `"divider": true` in `spec.json` to include a trailing
   `---` divider when `footer_lines` and `attribution` are omitted.
   `--check` enforces XML well-formedness, GitHub SVG safety rules, and deterministic
   pixel-width layout bounds (catching schematic collisions, card overflows, and nav row
   overflows) before returning exit code `0`.
4. **Preview before pushing.** Run `python3 scripts/render.py preview spec.json` for a
   live-reloading GitHub-styled local preview (`896px` desktop / `640px` split / `390px`
   mobile + Dark/Dimmed/Light canvas switchers), or inspect `README.md` directly in VS Code /
   Cursor's built-in Markdown Preview (`bierner.markdown-preview-github-styles` matches
   GitHub's styling).
5. **Credit cleanly (optional).** Set `"attribution": true` in `spec.json` to emit a
   subtle `Built with markframe` footer line.

## Layout Bounds (Enforced by `--check`)

`render.py --check` enforces exact pixel bounds using cross-platform proportional glyph metrics
(Helvetica/Arial sans, Georgia serif, SFMono monospace):

- Hero left column: `<= 480px` when schematic is enabled (`x=36..516`, leaving a `12px` gutter
  before the schematic at `x=528`; `<= 430px` for wordmark/eyebrow when a brand mark lockup shifts
  header text to `x=86`); `<= 788px` without schematic (`<= 738px` with lockup).
- Hero chips: up to 4 chips, total right edge `<= 516px` with schematic.
- Schematic status bar: `<= 231px` monospace inside the `264px` pill.
- Nav pill row: total width `<= 860px`.
- Bento cards (`422px` wide): eyebrow `<= 342px`; title, body (2 lines max), and footer `<= 378px`.
- Feature pillars (1–4 cards across `804px`): each pillar body (3 lines max) `<= card_w - 28px`.
