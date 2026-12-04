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
  <a href="./SKILL.md"><img src="./assets/card-skill.svg" width="48.8%" alt="SKILL.md -- Agent Skill"/></a>&nbsp;
  <a href="./scripts/render.py"><img src="./assets/card-renderer.svg" width="48.8%" alt="scripts/render.py -- Zero-dependency Python CLI"/></a>
</p>

---

## Agent Skill

`markframe` ships as a standard [SKILL.md](SKILL.md) compatible with coding agents that load skill folders (Claude Code, Cursor, Codex, Antigravity, and peers).

Clone or copy this repository into your agent's skills directory, then ask your agent to frame any profile or project `README.md` with `markframe`. The skill encodes:
- Layout restraint (solid headlines, thin accent hairlines, zero `shields.io` badge soup).
- Exact character-width budgets so SVG text never clips across platforms.
- The `width="48.8%"` + `&nbsp;` pairing pattern so 2-column bento cards never wrap awkwardly on GitHub desktop viewports.
- Built-in XML and GitHub-safety verification via `--check`.

## Quick Start

Requires Python 3.9+ with zero third-party packages.

```bash
# Render the included example into ./demo/assets and ./demo/README.md
python3 scripts/render.py examples/security-architect/spec.json \
  -o ./demo/assets \
  --readme ./demo/README.md \
  --check

# Or update only the marked header block of an existing project README non-destructively
python3 scripts/render.py brand/readme/spec.json \
  -o ./brand/readme \
  --asset-prefix ./brand/readme \
  --update-readme README.md \
  --check
```

Copy `examples/security-architect/spec.json` (or this repo's own [spec.json](spec.json)), edit the fields (including optional `hero.mark` / `hero.wordmark` for a project emblem tile), commit the generated SVGs alongside `README.md`, and push.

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

Every `--check` run (and `make check`) parses every generated SVG with `xml.etree.ElementTree` and rejects constructs GitHub strips or blocks (`<script>`, `<foreignObject>`, `javascript:` URIs, inline `on*=` handlers, and external `@import`).

```bash
make check
```

## Licence

MIT -- see [LICENSE](LICENSE).
