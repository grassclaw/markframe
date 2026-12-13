<!-- markframe:start -->
<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/hero.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/hero-light.svg"/><img src="./assets/hero.svg" width="100%" alt="markframe -- Make GitHub Markdown look like a webpage"/></picture>
</p>

<p align="center">
  <a href="#agent-skill"><picture><source media="(prefers-color-scheme: dark)" srcset="./assets/nav-agent-skill.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/nav-agent-skill-light.svg"/><img src="./assets/nav-agent-skill.svg" alt="Agent Skill"/></picture></a>&nbsp;
  <a href="#body-modules"><picture><source media="(prefers-color-scheme: dark)" srcset="./assets/nav-body-modules.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/nav-body-modules-light.svg"/><img src="./assets/nav-body-modules.svg" alt="Body Modules"/></picture></a>&nbsp;
  <a href="#quick-start"><picture><source media="(prefers-color-scheme: dark)" srcset="./assets/nav-quick-start.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/nav-quick-start-light.svg"/><img src="./assets/nav-quick-start.svg" alt="Quick Start"/></picture></a>&nbsp;
  <a href="#palettes"><picture><source media="(prefers-color-scheme: dark)" srcset="./assets/nav-palettes.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/nav-palettes-light.svg"/><img src="./assets/nav-palettes.svg" alt="Palettes"/></picture></a>&nbsp;
  <a href="#showcase"><picture><source media="(prefers-color-scheme: dark)" srcset="./assets/nav-showcase.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/nav-showcase-light.svg"/><img src="./assets/nav-showcase.svg" alt="Showcase"/></picture></a>
</p>

<p align="center">
  <a href="./SKILL.md">
    <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/feature.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/feature-light.svg"/><img src="./assets/feature.svg" width="100%" alt="Editorial dark- and light-mode READMEs without external services"/></picture>
  </a>
</p>

<p align="center">
  <a href="./SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="./assets/card-skill.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/card-skill-light.svg"/><img src="./assets/card-skill.svg" width="48.8%" alt="SKILL.md"/></picture></a>&nbsp;
  <a href="./scripts/render.py"><picture><source media="(prefers-color-scheme: dark)" srcset="./assets/card-renderer.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/card-renderer-light.svg"/><img src="./assets/card-renderer.svg" width="48.8%" alt="scripts/render.py"/></picture></a>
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

## Body Modules

Beyond the top header (`hero`, `nav`, `feature`, `cards`), `markframe` is driven by a component registry (`python3 scripts/render.py --list-components`) where **every component supports `"variant": "native"`** (pure GitHub-Flavored Markdown with zero SVG output) alongside its visual SVG variants. Components can live in the top block or anywhere inside a README via named `blocks` slots:

<!-- markframe:block:modules-table:start -->
<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/table-modules-table.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/table-modules-table-light.svg"/><img src="./assets/table-modules-table.svg" width="100%" alt="TABLE 1 — REGISTERED BODY COMPONENTS · EVERY COMPONENT ALSO SUPPORTS VARIANT='NATIVE'"/></picture>
</p>
<!-- markframe:block:modules-table:end -->

All six body components — `table` (`booktabs`, `spec`, `matrix`, `native`), `code` (`listing`, `terminal`, `diff`, `split`, `native`), `diagram` (`schematic`, `layers`, `boxed`, `auto`, `native`), `callout` (`rule`, `monograph`, `notice`, `boxed`, `native`), `section` (`monograph`, `ledger`, `strip`, `boxed`, `native`, with `"level": 1 | 2 | 3` for H1/H2/H3 hierarchy and optional `"anchor"` HTML jump IDs), and `stats` (`monograph`, `ticker`, `tiles`, `boxed`, `native`) — build from Markdown outwards on an `820px` inner layout wrapped in a fail-safe `860px` palette-matched `"surface": "canvas"` backdrop by default (so ink stays legible even if OS and GitHub theme settings disagree; opt into `"surface": "transparent"` for borderless `820px` blending), with optional `"copy_fallback": true` on tables/code, repo-level `"diagram_preference"` (`auto` / `svg` / `mermaid`), and `"interactive": true` Mermaid drawers on diagrams.

<!-- markframe:block:pipeline:start -->
<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/diagram-pipeline.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/diagram-pipeline-light.svg"/><img src="./assets/diagram-pipeline.svg" width="100%" alt="DETERMINISTIC BUILD FLOW -- SPEC → BOUNDS → RENDER → README"/></picture>
</p>

<details>
<summary>Interactive diagram (Mermaid)</summary>

```mermaid
flowchart LR
  N0["SPEC<br/>spec.json + extends"]
  N1["BOUNDS<br/>glyph metrics"]
  N2["RENDER<br/>dark + light SVGs<br/>XML sanitized"]
  N3["README<br/>top + named slots"]
  N0 -->|JSON| N1
  N1 -->|CHECK| N2
  N2 -->|SPLICE| N3
```

</details>
<!-- markframe:block:pipeline:end -->

Define named blocks under `"blocks"` in `spec.json` and drop a shorthand marker anywhere in `README.md`:

```markdown
<!-- markframe:block:pipeline -->
```

On the first `--update-readme` run, `markframe` expands the shorthand into paired `<!-- markframe:block:pipeline:start -->` / `<!-- markframe:block:pipeline:end -->` markers and keeps every slot in sync under `--verify`. Markers inside Markdown code fences or inline backticks are ignored. See [examples/full-page/spec.json](examples/full-page/spec.json) for a complete dark + light spec.

<!-- markframe:block:ci-gate:start -->
<p align="center">
  <a href="./examples/full-page/spec.json">
    <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/callout-ci-gate.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/callout-ci-gate-light.svg"/><img src="./assets/callout-ci-gate.svg" width="100%" alt="TIP: Frame entire READMEs without breaking hand-written Markdown"/></picture>
  </a>
</p>
<!-- markframe:block:ci-gate:end -->

## Quick Start

Requires Python 3.9+ with zero third-party packages.

<!-- markframe:block:quickstart-cli:start -->
<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/code-quickstart-cli.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/code-quickstart-cli-light.svg"/><img src="./assets/code-quickstart-cli.svg" width="100%" alt="SESSION 1 — INSTALL, SCAFFOLD, PREVIEW &amp; VERIFY · EXPAND BELOW FOR RUNNABLE COMMANDS"/></picture>
</p>

<details>
<summary>Copy runnable commands</summary>

```bash
pip install git+https://github.com/grassclaw/markframe.git
markframe init /path/to/repo --render
markframe preview spec.json
markframe spec.json -o ./assets --update-readme README.md --check --clean
markframe spec.json -o ./assets --update-readme README.md --verify --check-links
```

</details>
<!-- markframe:block:quickstart-cli:end -->

Optional shared org theme extraction from CSS tokens or an owned SVG logo, plus WCAG AA contrast audit/auto-fix:

```bash
markframe theme --from-css ./site/tokens.css --dual --fix-contrast -o ./theme.json
markframe theme --from-svg ./assets/logo.svg --dual -o ./theme.json
markframe theme --check ./theme.json --fix-contrast -o ./theme.json
```

Scaffold a full-page README (`##` headings promoted to `monograph` blocks, compact tables promoted to `booktabs` with `copy_fallback: true`, and managed bottom-of-README `"attribution": "footer"`):

```bash
markframe init /path/to/repo --full --render --update-readme README.md
```

Prefer running straight from a checkout without installing? `python3 -m markframe ...` and `python3 scripts/render.py ...` accept the exact same arguments.

Add `"$schema": "./spec.schema.json"` (or the raw GitHub URL) to any `spec.json` for native autocomplete, hex validation, and hover docs in Cursor and VS Code. Use `"extends": "../theme.json"` to share palettes and emblem tile defaults across sibling repositories, `"light_palette": "warm-paper"` (with optional `hero.mark.light_svg_file`, `light_fill`, and `light_tile_*` overrides) to emit paired `*-light.svg` modules with native GitHub `<picture>` dark/light switching, and `"attribution": "footer"` to manage bottom-of-README attribution between `<!-- markframe:footer:start -->` and `<!-- markframe:footer:end -->`.

## GitHub Action

Drop the reusable composite action (`action.yml`) into any repository to enforce fail-closed SVG parity, glyph bounds, XML safety, and local link checks on every pull request (zero Docker build, runs on standard Python 3.9+):

```yaml
name: README Gate
on: [push, pull_request]
jobs:
  markframe:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: grassclaw/markframe@main
        with:
          spec: spec.json
          out: ./assets
          readme: README.md
          mode: verify
```

Set `mode: render` to regenerate SVGs and splice `README.md` in automation workflows.

## Brand Fidelity & AI Authoring

`markframe` ships with [AGENTS.md](AGENTS.md) and [SKILL.md](SKILL.md) so AI coding agents (Cursor, Claude Code, Codex, Antigravity) style a repository **according to its real brand** instead of inventing an arbitrary color scheme:

- **Automatic brand detection:** `markframe init /path/to/repo` discovers local brand SVG marks (`brand/`, `assets/`), shared `brand/theme.json` files, project CSS custom-property stylesheets (`tokens.css`, `theme.css`, `globals.css`, `docs/theme.css`, etc.), and chromatic brand hues from an owned SVG logo, or accepts `--from-css <file>` explicitly (while preserving exact `readme.md` / `README.md` filename casing).
- **Dual-mode CSS & SVG theme extraction + WCAG AA gating:** `markframe theme --from-css tokens.css --dual --fix-contrast -o theme.json` and `markframe theme --from-svg logo.svg --dual -o theme.json` extract hue-matched dark and light tokens meeting WCAG AA contrast (`>= 4.5:1`), enforced in CI via `--check-contrast` and audited via `markframe theme --check <file>`.
- **Strict brand priority & trademark guardrails:** use in-repo tokens/marks first, official project brand colors second, tool-native visual conventions third, and neutral presets (`github-slate` + `warm-paper`) only when a repo has no visual identity yet. Never copy or alter third-party trademarked logos without permission -- use `hero.wordmark` for a clean typographic top lockup instead.

## Showcase

Explore the interactive **Before & After Showcase** (generated in [docs/index.html](docs/index.html) and published to [grassclaw.github.io/markframe](https://grassclaw.github.io/markframe/)), featuring unofficial dual-mode dark/light demos styled to each project's real visual identity (`curl` `#093754`/`#0F564D`, `jq` monochrome + `JQ_COLORS`, `ripgrep` `rg` terminal colors, and `OpenSSL` `#721412` crimson) alongside real repositories running `markframe` in production:

- **Unofficial Before/After Demos:** [showcase/curl](showcase/curl/spec.json), [showcase/jq](showcase/jq/spec.json), [showcase/ripgrep](showcase/ripgrep/spec.json), [showcase/openssl](showcase/openssl/spec.json) (rebuild locally with `make build-showcase`).
- **Live in the Wild:** [cipherTLS-io](https://github.com/cipherTLS-io), [Oakfall](https://github.com/Oakfall), [tided-io](https://github.com/tided-io), and [grassclaw/markframe](https://github.com/grassclaw/markframe).
- **Want a Markframe README for your repo?** Open a thread in [Discussions](https://github.com/grassclaw/markframe/discussions) with your repo link — we only submit README PRs when invited.

## Viewing in Cursor & VS Code

- **No custom plugin is required to view rendered READMEs.** Because `markframe` emits standard HTML and self-hosted GitHub-safe SVGs, Cursor and VS Code's built-in Markdown Preview (`Cmd+Shift+V` / `Cmd+K V`) renders them out of the box.
- **Match GitHub's exact dark/light canvas:** install the free **`bierner.markdown-preview-github-styles`** extension (available on both VS Code Marketplace and Open VSX for Cursor).
- **Live authoring preview:** run `python3 scripts/render.py preview spec.json --readme README.md` for a live-reloading local browser preview weaving real README Markdown prose around live SVG modules with GitHub Desktop (`896px`), Split (`640px`), and Mobile (`390px`) viewport toggles plus live layout diagnostics, or pass `--export-html preview.html` for a standalone offline snapshot.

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

Every `--check` run (and `make check`) validates deterministic pixel-width layout bounds (catching chip/subtitle collisions with the schematic box and card overflows), parses every generated SVG with `xml.etree.ElementTree`, and rejects constructs GitHub strips or blocks (`<script>`, `<foreignObject>`, `javascript:` URIs, inline `on*=` handlers, and external `@import`). Add `--verify --check-links --check-contrast` in CI to catch stale SVGs, orphaned files, broken relative links or anchors, and sub-WCAG AA palette pairs, plus `--warn-mobile` for 390px mobile readability lint warnings. Unchanged SVGs and READMEs are skipped on render to avoid mtime churn.

```bash
make check
```

## Licence

MIT -- see [LICENSE](LICENSE).
