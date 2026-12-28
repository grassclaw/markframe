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

<!-- markframe:block:agent-skill:start -->
<a id="agent-skill"></a>
<p align="center">
  <a href="./SKILL.md">
    <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/prose-agent-skill.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/prose-agent-skill-light.svg"/><img src="./assets/prose-agent-skill.svg" width="100%" alt="Agent Skill -- Encode restraint, pixel bounds, and safe SVG rules once."/></picture>
  </a>
</p>

<details>
<summary>Copy text</summary>

### [§ 01 · Agent Skill](./SKILL.md)

<sub>**AGENT SKILL**</sub>

**Encode restraint, pixel bounds, and safe SVG rules once.**

Clone this repository into your agent's skills directory, then ask your agent to frame any profile or project README cleanly.

Standard SKILL.md format for Claude Code, Cursor, Codex, and Antigravity.

- **Layout restraint** — Solid headlines, thin accent hairlines, zero shields.io badge soup.
- **Pixel bounds** — Cross-platform glyph widths enforced in --check so text never clips.
- **Grid alignment** — 48.8% + &nbsp; card pairing keeps 2-column grids aligned on desktop.
- **Safe XML gate** — Blocks scripts, foreignObject, event handlers, and remote imports.

</details>
<!-- markframe:block:agent-skill:end -->

<!-- markframe:block:sec-body-modules:start -->
<a id="body-modules"></a>
<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/section-sec-body-modules.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/section-sec-body-modules-light.svg"/><img src="./assets/section-sec-body-modules.svg" width="100%" alt="02 -- Body Modules"/></picture>
</p>
<!-- markframe:block:sec-body-modules:end -->

Beyond the top header (`hero`, `nav`, `feature`, `cards`), `markframe` is driven by a component registry (`python3 scripts/render.py --list-components`) where **every component supports `"variant": "native"`** (pure GitHub-Flavored Markdown with zero SVG output) alongside its visual SVG variants:

<!-- markframe:block:modules-table:start -->
<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/table-modules-table.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/table-modules-table-light.svg"/><img src="./assets/table-modules-table.svg" width="100%" alt="TABLE 1 — REGISTERED BODY COMPONENTS · EVERY COMPONENT ALSO SUPPORTS VARIANT='NATIVE'"/></picture>
</p>

<details>
<summary>Copy as Markdown</summary>

| Component | Purpose | Variants | Status |
| :--- | :--- | :--- | ---: |
| `table` | Booktabs, spec sheet & benchmark matrix | `booktabs, spec, matrix, native` | verified |
| `code` | Monograph listing, terminal, diff & split | `listing, terminal, diff, split, native` | verified |
| `prose` | Tufte marginalia spread & editorial text | `marginalia, editorial, native` | verified |
| `list` | Swiss 2x2 spec grid & ruled rows | `grid, ruled, native` | verified |
| `stats` | Editorial monograph KPIs, ticker & tiles | `monograph, ticker, tiles, boxed, native` | verified |
| `section` | Monograph, split, kicker & inline badge | `monograph..inline, boxed, native` | verified |
| `diagram` | Schematic flow, layer stack & Mermaid | `schematic, layers, boxed, auto, native` | verified |
| `callout` | Quiet rule, monograph rail & GFM alert | `rule, monograph, notice, boxed, native` | verified |

<sub>TABLE 1 — REGISTERED BODY COMPONENTS · EVERY COMPONENT ALSO SUPPORTS VARIANT='NATIVE'</sub>

</details>
<!-- markframe:block:modules-table:end -->

All eight body components build from Markdown outwards on an `820px` inner layout inside a fail-safe `860px` `"surface": "canvas"` backdrop (or opt into `"surface": "transparent"` for borderless blending), with optional `"copy_fallback": true` drawers, `"diagram_preference"` (`auto` / `svg` / `mermaid`), and `"interactive": true` Mermaid diagrams.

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

<!-- markframe:block:sec-quick-start:start -->
<sub><strong>ZERO DEPENDENCIES</strong> &nbsp;·&nbsp; Python 3.9+</sub>

## <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/section-sec-quick-start.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/section-sec-quick-start-light.svg"/><img src="./assets/section-sec-quick-start.svg" alt=""/></picture> Quick Start
<!-- markframe:block:sec-quick-start:end -->

Requires Python 3.9+ with zero third-party packages.

<!-- markframe:block:quickstart-cli:start -->
<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/code-quickstart-cli.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/code-quickstart-cli-light.svg"/><img src="./assets/code-quickstart-cli.svg" width="100%" alt="SESSION 1 — INSTALL, SCAFFOLD, PREVIEW &amp; VERIFY · EXPAND BELOW FOR RUNNABLE COMMANDS"/></picture>
</p>

<details>
<summary>Copy runnable commands</summary>

```bash
pip install git+https://github.com/grassclaw/markframe.git
markframe init /path/to/repo --full --render
markframe preview spec.json --readme README.md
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

Prefer writing plain Markdown once instead of per-block JSON? Compile `README.src.md` in **`hybrid`** mode (default for engineering repos: styled `inline` headers, `booktabs` tables, and `callout` alerts around selectable native prose) or **`editorial`** mode (full visual dark/light SVG bands with inline code chips, automatic link extraction, and `<!-- markframe:raw -->` escapes):

```bash
markframe compile README.src.md --mode hybrid --spec spec.json -o ./assets --readme README.md --check --clean
markframe compile README.src.md --mode editorial --spec spec.json -o ./assets --readme README.md --copy-fallback --check --clean
```

Prefer running straight from a checkout without installing? `python3 -m markframe ...` and `python3 scripts/render.py ...` accept the exact same arguments.

- **Cursor plugin:** this repository ships a ready-to-install Cursor plugin manifest (`.cursor-plugin/plugin.json`), skill (`skills/markframe/SKILL.md`), path-scoped rule (`rules/markframe.mdc`), and `/markframe` command (`commands/markframe.md`).
- **Editor autocomplete:** add `"$schema": "./spec.schema.json"` (or the raw GitHub URL) to any `spec.json` for schema validation and hover docs in Cursor and VS Code.
- **Shared themes & dual dark/light:** use `"extends": "../theme.json"` across sibling repos and `"light_palette": "warm-paper"` (with optional `hero.mark.light_svg_file`, `light_fill`, and `light_tile_*` overrides) for automatic GitHub `<picture>` theme switching.
- **Shared brand file:** set `"brand": "brand.json"` in `spec.json` (a relative path from the spec's directory; `..` is allowed on purpose so one brand file can serve several projects, an absolute path is refused, and the file must be a regular file of at most 1 MB; or pass `--brand brand.json` to `render` or `compile`, which wins; `preview` takes no `--brand` and reads only the spec key) to derive dark and light palette overrides from one [brand.schema.json](brand.schema.json) file, the same file the sibling tools read. `ink` becomes the dark ground and `paper` the light ground, `primary` feeds the default accent (`cyan`), `secondary` feeds `blue`, and every text and accent token is hue-preserve adjusted toward WCAG AA on the derived surfaces. `--check-contrast` still judges the result: a brand whose `ink` or `paper` is a mid-tone can fail it. A brand turns light mode on unless the spec sets `"light_palette": null`. `mark.svg` / `mark.svg_light` fill `hero.mark.svg_file` / `light_svg_file` when the spec has a `hero` without a `mark`; a brand-only `compile` with no hero draws no mark. Only the spec's own `palette_overrides`, `light_palette_overrides`, and `hero.mark` win over the brand; a named `palette` / `light_palette` supplies just the hue of `violet`, `teal`, `amber`, and `coral`. An error about a brand file can quote the value it refused, so build only specs you trust to name the file. See [examples/branded](examples/branded/spec.json).
- **Machine-readable runs:** add `--json` to any subcommand to report the run as one JSON object in place of the text output, with the same seven fields the sibling tools print: `tool`, `version`, `command`, `ok`, `outputs`, `errors`, `warnings`.
- **Managed footer attribution:** set `"attribution": "footer"` to manage a bottom-of-README block between `<!-- markframe:footer:start -->` and `<!-- markframe:footer:end -->`.

<!-- markframe:block:sec-github-action:start -->
<sub><strong>FAIL-CLOSED CI</strong></sub>

## <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/section-sec-github-action.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/section-sec-github-action-light.svg"/><img src="./assets/section-sec-github-action.svg" alt=""/></picture> GitHub Action
<!-- markframe:block:sec-github-action:end -->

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

<!-- markframe:block:sec-brand-fidelity:start -->
<a id="brand-fidelity-ai-authoring"></a>
<p align="center">
  <a href="./AGENTS.md">
    <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/section-sec-brand-fidelity.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/section-sec-brand-fidelity-light.svg"/><img src="./assets/section-sec-brand-fidelity.svg" width="100%" alt="05 -- Brand Fidelity &amp; AI Authoring"/></picture>
  </a>
</p>
<!-- markframe:block:sec-brand-fidelity:end -->

<!-- markframe:block:brand-principles:start -->
<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/list-brand-principles.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/list-brand-principles-light.svg"/><img src="./assets/list-brand-principles.svg" width="100%" alt="Editorial list (4 items)"/></picture>
</p>

<details>
<summary>Copy list</summary>

- **Auto Brand Discovery** — Finds local SVG marks, brand/theme.json, CSS tokens, and exact readme.md casing. (`init`)
- **CSS & SVG Theme Extract** — Extracts hue-matched dark and light tokens from CSS stylesheets or owned logos. (`--from-svg`)
- **WCAG AA Contrast Gate** — Audits dark and light pairs at &gt;= 4.5:1 and auto-adjusts failing hues safely. (`--check-contrast`)
- **Trademark Guardrails** — Embeds only owned SVGs; uses clean hero.wordmark lockups for third-party repos. (`AGENTS.md`)

</details>
<!-- markframe:block:brand-principles:end -->

`markframe` ships with [AGENTS.md](AGENTS.md) and [SKILL.md](SKILL.md) so AI coding agents (Cursor, Claude Code, Codex, Antigravity) follow strict brand priority: in-repo tokens and marks first, official project brand colors second, tool-native conventions third, and neutral presets (`github-slate` + `warm-paper`) only when a repo has no visual identity yet.

<!-- markframe:block:sec-showcase:start -->
<sub><strong>BEFORE &amp; AFTER</strong></sub>

## <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/section-sec-showcase.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/section-sec-showcase-light.svg"/><img src="./assets/section-sec-showcase.svg" alt=""/></picture> Showcase
<!-- markframe:block:sec-showcase:end -->

Explore the interactive **Before & After Showcase** (generated in [docs/index.html](docs/index.html) and published to [grassclaw.github.io/markframe](https://grassclaw.github.io/markframe/)), featuring unofficial dual-mode dark/light demos styled to each project's real visual identity (`curl` `#093754`/`#0F564D`, `jq` monochrome + `JQ_COLORS`, `ripgrep` `rg` terminal colors, and `OpenSSL` `#721412` crimson) alongside real repositories running `markframe` in production:

- **Unofficial Before/After Demos:** [showcase/curl](showcase/curl/spec.json), [showcase/jq](showcase/jq/spec.json), [showcase/ripgrep](showcase/ripgrep/spec.json), [showcase/openssl](showcase/openssl/spec.json) (rebuild locally with `make build-showcase`).
- **Live in the Wild:** [cipherTLS-io](https://github.com/cipherTLS-io), [Oakfall](https://github.com/Oakfall), and [grassclaw/markframe](https://github.com/grassclaw/markframe).
- **Want a Markframe README for your repo?** Open a thread in [Discussions](https://github.com/grassclaw/markframe/discussions) with your repo link — we only submit README PRs when invited.

<!-- markframe:block:sec-preview:start -->
<sub><strong>LOCAL AUTHORING</strong></sub>

## <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/section-sec-preview.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/section-sec-preview-light.svg"/><img src="./assets/section-sec-preview.svg" alt=""/></picture> Viewing in Cursor & VS Code
<!-- markframe:block:sec-preview:end -->

- **No custom plugin is required to view rendered READMEs.** Because `markframe` emits standard HTML and self-hosted GitHub-safe SVGs, Cursor and VS Code's built-in Markdown Preview (<kbd>Cmd+Shift+V</kbd> / <kbd>Cmd+K V</kbd>) renders them out of the box.
- **Match GitHub's exact dark/light canvas:** install the free **`bierner.markdown-preview-github-styles`** extension (available on both VS Code Marketplace and Open VSX for Cursor).
- **Live authoring preview:** run `python3 scripts/render.py preview spec.json --readme README.md` for a live-reloading local browser preview weaving real README Markdown prose around live SVG modules with GitHub Desktop (`896px`), Split (`640px`), and Mobile (`390px`) viewport toggles plus live layout diagnostics, or pass `--export-html preview.html` for a standalone offline snapshot.

<!-- markframe:block:sec-palettes:start -->
<sub><strong>BUILT-IN THEMES</strong></sub>

## <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/section-sec-palettes.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/section-sec-palettes-light.svg"/><img src="./assets/section-sec-palettes.svg" alt=""/></picture> Palettes
<!-- markframe:block:sec-palettes:end -->

Run `python3 scripts/render.py --list-palettes` to list built-in themes:

| Palette | Base | Accent range | Best for |
|---|---|---|---|
| `spectral-navy` | `#070d1d` | `#5bc8ff` · `#6f8eff` · `#a285f2` | Editorial dark-mode profiles and security/systems docs |
| `github-slate` | `#0d1117` | `#58a6ff` · `#3fb950` · `#bc8cff` | Seamless match with native GitHub dark canvas |
| `obsidian-emerald` | `#07110e` | `#34d399` · `#2dd4bf` · `#60a5fa` | Infrastructure, telemetry, and CLI projects |
| `warm-paper` | `#faf8f5` | `#0284c7` · `#2563eb` · `#7c3aed` | Light-mode academic and research repositories |

Any token can be overridden per spec via `"palette_overrides": { "cyan": "#..." }`.

<!-- markframe:block:sec-gate:start -->
<sub><strong>ZERO-DRIFT VERIFICATION</strong></sub>

## <picture><source media="(prefers-color-scheme: dark)" srcset="./assets/section-sec-gate.svg"/><source media="(prefers-color-scheme: light)" srcset="./assets/section-sec-gate-light.svg"/><img src="./assets/section-sec-gate.svg" alt=""/></picture> Safety & Verification Gate
<!-- markframe:block:sec-gate:end -->

Every `--check` run (and `make check`) validates deterministic pixel-width layout bounds (catching chip/subtitle collisions with the schematic box and card overflows), parses every generated SVG with `xml.etree.ElementTree`, and rejects constructs GitHub strips or blocks (`<script>`, `<foreignObject>`, `javascript:` URIs, inline `on*=` handlers, and external `@import`). Add `--verify --check-links --check-contrast` in CI to catch stale SVGs, orphaned files, broken relative links or anchors, and sub-WCAG AA palette pairs, plus `--warn-mobile` for 390px mobile readability lint warnings. Unchanged SVGs and READMEs are skipped on render to avoid mtime churn.

```bash
make check
```

## Sibling tools

Two other tools take one spec file and draw for a renderer you do not control, and both frame their own READMEs with markframe:

- [mailframe](https://github.com/grassclaw/mailframe) builds HTML mail with an animated hero and checks it before it is sent.
- [deckframe](https://github.com/grassclaw/deckframe) builds a presentation from Markdown or JSON as offline HTML, editable PowerPoint and PDF.

## Show some support ❤️

markframe is free and MIT licensed. If it framed your README, please give us credit. One small line at the foot of the page helps the next person find the tool:

```markdown
<sub>Built with [markframe](https://github.com/grassclaw/markframe)</sub>
```

Or set `"attribution": "footer"` in `spec.json`, and markframe writes the line and keeps it there.

## Licence

MIT -- see [LICENSE](LICENSE).
