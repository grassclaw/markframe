<!-- markframe:start -->
<p align="center">
  <img src="./assets/hero.svg" width="100%" alt="markframe -- Make GitHub Markdown look like a webpage"/>
</p>

<p align="center">
  <a href="#agent-skill"><img src="./assets/nav-agent-skill.svg" alt="Agent Skill"/></a>&nbsp;
  <a href="#quick-start"><img src="./assets/nav-quick-start.svg" alt="Quick Start"/></a>&nbsp;
  <a href="#palettes"><img src="./assets/nav-palettes.svg" alt="Palettes"/></a>&nbsp;
  <a href="https://github.com/grassclaw"><img src="./assets/nav-live-example.svg" alt="Live Example"/></a>
</p>

<p align="center">
  <a href="./SKILL.md">
    <img src="./assets/feature.svg" width="100%" alt="Editorial dark- and light-mode READMEs without external services"/>
  </a>
</p>

<p align="center">
  <a href="./SKILL.md"><img src="./assets/card-skill.svg" width="48.8%" alt="SKILL.md"/></a>&nbsp;
  <a href="./scripts/render.py"><img src="./assets/card-renderer.svg" width="48.8%" alt="scripts/render.py"/></a>
</p>

---
<!-- markframe:end -->

## Agent Skill

`markframe` ships as a standard [SKILL.md](SKILL.md) compatible with coding agents that load skill folders (Claude Code, Cursor, Codex, Antigravity, and peers).

Clone or copy this repository into your agent's skills directory, then ask your agent to frame any profile or project `README.md` with `markframe`. The skill encodes:
- Layout restraint (solid headlines, thin accent hairlines, zero `shields.io` badge soup).
- Exact pixel-width layout bounds enforced in `--check` so SVG text never clips across platforms.
- The `width="48.8%"` + `&nbsp;` pairing pattern so 2-column bento cards never wrap awkwardly on GitHub desktop viewports.
- Built-in XML and GitHub-safety verification via `--check`.

## Quick Start

Requires Python 3.9+ with zero third-party packages.

```bash
# 1. Scaffold a layout- and link-valid starter spec deterministically (zero AI)
python3 scripts/render.py init /path/to/repo --render --update-readme /path/to/repo/README.md

# 2. Extract a shared org theme from CSS custom properties (optional)
python3 scripts/render.py theme --from-css ./site/tokens.css -o ./theme.json

# 3. Preview live with GitHub Dark/Dimmed/Light & 896px/640px/390px viewports
python3 scripts/render.py preview ./brand/readme/spec.json

# 4. Update only the marked header block of an existing README + prune orphans
python3 scripts/render.py brand/readme/spec.json \
  -o ./brand/readme \
  --asset-prefix ./brand/readme \
  --update-readme README.md \
  --check --clean --check-links

# 5. CI drift gate (exits non-zero if SVGs, README block, layout, or links drift)
python3 scripts/render.py brand/readme/spec.json \
  -o ./brand/readme \
  --asset-prefix ./brand/readme \
  --update-readme README.md \
  --verify --check-links
```

Add `"$schema": "./spec.schema.json"` (or the raw GitHub URL) to any `spec.json` for native autocomplete, hex validation, and hover docs in Cursor and VS Code. Use `"extends": "../theme.json"` to share palettes and emblem tile defaults across sibling repositories, and `"light_palette": "warm-paper"` to emit paired `*-light.svg` modules with native GitHub `<picture>` dark/light switching.

## Viewing in Cursor & VS Code

- **No custom plugin is required to view rendered READMEs.** Because `markframe` emits standard HTML and self-hosted GitHub-safe SVGs, Cursor and VS Code's built-in Markdown Preview (`Cmd+Shift+V` / `Cmd+K V`) renders them out of the box.
- **Match GitHub's exact dark/light canvas:** install the free **`bierner.markdown-preview-github-styles`** extension (available on both VS Code Marketplace and Open VSX for Cursor).
- **Live authoring preview:** run `python3 scripts/render.py preview spec.json` for a live-reloading local browser preview with GitHub Desktop (`896px`), Split (`640px`), and Mobile (`390px`) viewport toggles plus live layout diagnostics, or pass `--export-html preview.html` for a standalone offline snapshot.

## Palettes

Run `python3 scripts/render.py --list-palettes` to list built-in themes:

| Palette | Base | Accent range | Best for |
|---|---|---|---|
| `spectral-navy` | `#070d1d` | `#5bc8ff` · `#6f8eff` · `#a285f2` | Editorial dark-mode profiles and security/systems docs |
| `github-slate` | `#0d1117` | `#58a6ff` · `#3fb950` · `#bc8cff` | Seamless match with native GitHub dark canvas |
| `obsidian-emerald` | `#07110e` | `#34d399` · `#2dd4bf` · `#60a5fa` | Infrastructure, telemetry, and CLI projects |
| `warm-paper` | `#faf8f5` | `#0284c7` · `#2563eb` · `#7c3aed` | Light-mode academic and research repositories |

Any token can be overridden per spec via `"palette_overrides": { "cyan": "#..." }`.

## Safety & Verification Gate

Every `--check` run (and `make check`) validates deterministic pixel-width layout bounds (catching chip/subtitle collisions with the schematic box and card overflows), parses every generated SVG with `xml.etree.ElementTree`, and rejects constructs GitHub strips or blocks (`<script>`, `<foreignObject>`, `javascript:` URIs, inline `on*=` handlers, and external `@import`). Add `--verify --check-links` in CI to catch stale SVGs, orphaned files, and broken relative links or anchors.

```bash
make check
```

## Licence

MIT -- see [LICENSE](LICENSE).
