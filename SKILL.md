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

1. **Gather the spec.** Collect from the user (or existing docs/site CSS):
   - Palette preset (`spectral-navy`, `github-slate`, `obsidian-emerald`, `warm-paper`)
     plus optional custom hex overrides matching the user's site.
   - Hero block: optional emblem tile (`mark` via inline `path` or local `svg_file`) + `wordmark`,
     eyebrow, 1-2 line headline, 1-2 line subtitle, up to 3 chips, and an
     optional 3-node schematic (`left -> center -> right` + bottom telemetry line).
   - Navigation pills: 3-6 compact links (`label`, `url`, `accent` key).
   - Optional flagship feature card (`feature`): spotlight for a thesis, whitepaper, or
     primary product with 2-4 bento sub-cards.
   - 2-column showcase cards (`cards`): 2, 4, or 6 cards with eyebrow, title, 2-line
     description, footer tag, accent key, and link URL.
   - Compact footer lines (real clickable Markdown links).
2. **Write a declarative JSON spec** (see `examples/security-architect/spec.json` or the
   root `spec.json` in this repo).
3. **Render and validate:**
   ```bash
   # Full README generation (e.g. GitHub profile README):
   python3 scripts/render.py spec.json -o ./assets --readme README.md --check

   # Non-destructive header update for an existing project README:
   python3 scripts/render.py brand/readme/spec.json \
     -o ./brand/readme --asset-prefix ./brand/readme \
     --update-readme README.md --check
   ```
   `--update-readme` manages only the block between `<!-- markframe:start -->` and
   `<!-- markframe:end -->` (prepending it on first run) so existing prose, quickstarts,
   and tables remain untouched. Set `"divider": true` in `spec.json` to include a trailing
   `---` divider when `footer_lines` and `attribution` are omitted.
   `--check` parses every SVG with `xml.etree.ElementTree` and enforces the GitHub safety
   rules before returning exit code `0`.
4. **Preview before pushing.** Let the user review the rendered layout (or inspect line
   lengths and text padding) before committing and pushing to GitHub.
5. **Credit cleanly (optional).** Set `"attribution": true` in `spec.json` to emit a
   subtle `Built with markframe` footer line.

## Line-Length Budgets (Prevent SVG Clipping)

- Hero headline: <= 28 characters per line (2 lines max) when schematic is enabled.
- Hero subtitle: <= 68 characters per line (2 lines max).
- Feature sub-card body: <= 24 characters per line (3 lines max, 4 cards across 860px).
- Bento card title: <= 24 characters; body: <= 48 characters per line (2 lines max);
  footer: <= 42 characters.
