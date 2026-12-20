---
name: markframe
description: Turn plain GitHub Markdown profiles and project READMEs into crisp, webpage-grade layouts using self-hosted, GitHub-safe SVG modules with zero external badge servers or third-party widget timeouts.
---

# markframe

Use this skill whenever a user wants a GitHub profile README (`<user>/<user>/README.md`)
or project `README.md` to look like an editorial dark- or light-mode webpage instead of
stock Markdown or `shields.io` badge soup.

## Core Design Rules

1. **Match the project's real brand -- never rebrand it.** Before choosing any palette or accent color, resolve the repository's real identity in strict priority order:
   1. **In-repo brand assets and CSS tokens first** (`brand/`, `assets/`, `tokens.css`, `theme.css`, `globals.css`, `docs/` CSS, or `brand/theme.json`). Run `markframe init <repo>` (which auto-discovers local SVG marks, CSS token files, and chromatic brand hues from owned SVG logos), `markframe theme --from-css <file> --dual --fix-contrast -o theme.json`, or `markframe theme --from-svg <logo.svg> --dual -o theme.json`.
   2. **Official website or published brand guidelines second** (e.g. `curl.se/logo` `#093754` / `#0F564D`; OpenSSL `#721412`).
   3. **Tool-native visual conventions third** when no formal brand exists (e.g. `jqlang.org` monochrome + `JQ_COLORS`, or `rg` terminal output colors).
   4. **Neutral fallback last** (`github-slate` + `warm-paper`) only when the repo truly has no existing visual identity.
   Keep dark (`palette_overrides`) and light (`light_palette_overrides`) modes inside the **same brand hue family** at WCAG AA contrast (`>= 4.5:1`, enforced via `--check-contrast` and auto-adjusted with `markframe theme --check <file> --fix-contrast`), and never copy or alter third-party trademarked logos without permission (use a typographic `hero.wordmark` lockup instead). When dark and light canvases need distinct emblem ink or tiles, set optional `hero.mark.light_svg_file`, `light_fill`, and `light_tile_from` / `light_tile_to` / `light_tile_border`.
2. **Lead with the project name at the top.** For project READMEs, set `hero.wordmark` (rendered beside `hero.mark` or as a top-left accent-bar lockup when `mark` is omitted) so readers immediately see the project name above the fold.
3. **Self-hosted SVGs only.** Commit generated SVGs under `./assets/` in the target repo.
   Never depend on third-party stat cards (e.g. Vercel widgets) or external badge servers
   that rate-limit, time out, or clash with the layout.
4. **Restraint beats banner soup.** Keep display headlines crisp solid foreground text
   (white on dark, ink on light). Reserve multi-stop gradients for 2-3px structural
   hairlines and thin schematic borders -- not noisy text fills or oversized banners.
5. **Never duplicate GitHub chrome.** On a profile README, the left sidebar already shows
   the avatar, name, and handle. Open straight into the positioning headline.
6. **GitHub-safe SVG only.** Pure SVG geometry (`rect`, `circle`, `line`, `polygon`,
   `text`, `linearGradient`, `radialGradient`, `pattern`, `clipPath`) and standard system
   font stacks. Never emit `<script>`, `<foreignObject>`, inline event handlers, or
   external `@import` URLs.
7. **Prevent 2-column card wrap.** In GitHub Markdown, place two bento cards per row using
   `width="48.8%"` separated by `&nbsp;` inside `<p align="center">` so desktop viewports
   never wrap pairs onto stacked single lines.
8. **Keep links real and accessible.** Every clickable card gets an `<a>` wrapper and
   meaningful `alt` text; use `section` blocks with `"level": 1 | 2 | 3` and `"anchor"`
   so `#anchor` nav pills jump straight to styled headings; keep secondary links as real
   HTML/Markdown links in a compact footer.

## Workflow

0. **Run the deterministic CLI** via `markframe ...` (after `pip install git+https://github.com/grassclaw/markframe.git`, or `pip install markframe` / `uvx markframe ...` once published on PyPI) or directly from a checkout via `python3 scripts/render.py ...` / `python3 -m markframe ...`.
1. **Extract brand tokens and scaffold deterministically first (zero AI guesswork).**
   - Extract shared dark+light WCAG AA org tokens once from CSS or an owned SVG logo:
     `markframe theme --from-css tokens.css --dual --fix-contrast -o theme.json`
     `markframe theme --from-svg assets/logo.svg --dual -o theme.json`
     Audit or auto-fix any existing theme or spec with `markframe theme --check theme.json [--fix-contrast -o theme.json]`.
   - Reuse a shared brand file when the project already has one (`brand.schema.json`: `name`, `colors.primary` / `secondary` / `ink` / `paper`, `mark`, `fonts`, `voice`; the same file the sibling frame tools read). Set `"brand": "brand.json"` in `spec.json` (a relative path read from the directory of the file that declares it; an absolute path is refused, and `..` is allowed on purpose so one brand file can serve several projects) or pass `--brand brand.json` (wins over the spec key) to `render` or `compile`; `preview` takes no `--brand` and reads only the spec key. The brand file must be a regular file of at most 1 MB. An error about a brand file can quote the value it refused, so build only specs you trust to name the file. `ink` becomes the dark ground and `paper` the light ground, `primary` feeds the default accent (`cyan`), `secondary` feeds `blue`, and every text and accent token is hue-preserve adjusted toward WCAG AA on the derived surfaces. `--check-contrast` still judges the result: a brand whose `ink` or `paper` is a mid-tone can fail it. A brand turns light mode on unless the spec sets `"light_palette": null`. `mark.svg` / `mark.svg_light` fill `hero.mark.svg_file` / `light_svg_file` when the spec has a `hero` without a `mark`; a brand-only `compile` with no hero draws no mark. Only the spec's own `palette_overrides`, `light_palette_overrides`, and `hero.mark` win over the brand; a named `palette` / `light_palette` supplies just the hue of `violet`, `teal`, `amber`, and `coral`. `fonts`, `voice`, and `mark.shapes` are validated and not used by markframe. See [examples/branded](examples/branded/spec.json).
   - Scaffold a valid starter `spec.json` from repo manifests, README headings (preserving exact `readme.md` / `README.md` filename casing), docs, local brand SVG marks, and discovered CSS/SVG brand tokens (`--from-css` optional override):
     `markframe init /path/to/repo --extends ../theme.json`
     Pass `--full` (`markframe init /path/to/repo --full --render --update-readme README.md`) to promote README `##` headings into `monograph` H2 blocks (with matching `<a id>` anchors), promote compact GFM tables into `booktabs` blocks with `copy_fallback: true`, and place managed attribution in a bottom footer block.
     (`--extends` is written verbatim and resolved relative to the generated `spec.json`, e.g. `../theme.json` from `brand/readme/spec.json` points to `brand/theme.json`; without `--extends`, `markframe init` automatically checks for `brand/theme.json`, common CSS token files, and chromatic brand hues in an owned SVG mark).
   - Reference `"$schema"` ([spec.schema.json](spec.schema.json)) for editor validation, and use plain strings (or `"auto_wrap": true`) for subtitles, card descriptions, and feature pillar bodies so `markframe` wraps lines deterministically using proportional glyph metrics instead of manual char counting.
   - Pair `"light_palette": "warm-paper"` (with brand-matched `"light_palette_overrides"`) so GitHub switches dark and light `<picture>` modules natively.
2. **Polish copy only where needed.** Refine the headline, subtitle, schematic labels, or showcase card prose while keeping real verified repo links.
3. **Render, prune orphans, and verify:**
   ```bash
   # Full README generation (e.g. GitHub profile README):
   python3 scripts/render.py spec.json -o ./assets --readme README.md --check --clean

   # Non-destructive header & block update for an existing project README:
   python3 scripts/render.py brand/readme/spec.json \
     -o ./brand/readme --asset-prefix ./brand/readme \
     --update-readme README.md --check --clean --check-links --check-contrast --warn-mobile

   # Non-mutating CI drift gate:
   python3 scripts/render.py brand/readme/spec.json \
     -o ./brand/readme --asset-prefix ./brand/readme \
     --update-readme README.md --verify --check-links --check-contrast

   # Compile plain Markdown directly (zero paragraph-by-paragraph JSON):
   # --mode hybrid (default, engineering repos: inline headers + tables + alerts + native prose)
   python3 scripts/render.py compile README.src.md --mode hybrid \
     --spec spec.json -o ./assets --readme README.md --check --clean --check-links

   # --mode editorial (full visual showcase/profile pages: all bands compiled to dark/light SVG)
   python3 scripts/render.py compile README.src.md --mode editorial \
     --spec spec.json -o ./assets --readme README.md --copy-fallback --check --clean
   ```
   In `compile` mode, choose `--mode hybrid` for engineering/OSS repositories (keeps prose, inline links, `Cmd+F`, and code copy buttons native while promoting headings, tables, alerts, and opt-in `<!-- markframe:prose -->` / `<!-- markframe:list -->` / `<!-- markframe:code -->` / `<!-- markframe:block:<id> -->` slots) or `--mode editorial` for profile/landing pages (compiles headings, paragraphs with inline code chips, blockquotes, lists, tables, alerts, and code fences into unified dark/light SVG bands, with `--link-mode extract|native` and `<!-- markframe:raw -->` / `<!-- markframe:raw:start/end -->` escape hatches). Set `"compile_mode": "hybrid" | "editorial"` in `spec.json` to make a repo's mode persistent.
   `--update-readme` manages the top block between `<!-- markframe:start -->` and
   `<!-- markframe:end -->` (prepending it on first run), any named mid-README slots
   marked with `<!-- markframe:block:<id> -->` (which expand on first run into paired
   `<!-- markframe:block:<id>:start -->` / `<!-- markframe:block:<id>:end -->` blocks),
   and when `"attribution": "footer"` is set, the bottom-of-README block between
   `<!-- markframe:footer:start -->` and `<!-- markframe:footer:end -->`, leaving
   surrounding prose, quickstarts, and tables untouched. Unchanged files are skipped on
   render to avoid mtime churn. Define named blocks in `spec.json` under
   `"blocks": { "<id>": { "type": "stats|section|diagram|callout|table|code|prose|list|feature|cards", ... } }`
   to frame entire READMEs instead of only the top header. Set `"divider": true` in
   `spec.json` to include a trailing `---` divider when `footer_lines` and top attribution
   are omitted.
   `--check` enforces XML well-formedness, GitHub SVG safety rules, and deterministic
   pixel-width layout bounds (catching schematic collisions, card overflows, and nav row
   overflows) before returning exit code `0`. Add `--check-contrast` (optional `--min-contrast`,
   default `4.5`) to enforce WCAG AA contrast across dark and light palettes, and `--warn-mobile`
   for non-fatal 390px mobile readability lint warnings. Add `--json` to any subcommand to
   replace the text output with one JSON object of seven fields (`tool`, `version`, `command`,
   `ok`, `outputs`, `errors`, `warnings`). `outputs` holds the absolute paths of the files the
   run produced, whether or not their content changed. `--help`, `--version`, `--list-palettes`,
   and `--list-components` print text and are refused with `--json`.
4. **Preview before pushing.** Run `python3 scripts/render.py preview spec.json --readme README.md`
   (or `--export-html preview.html`) for a live-reloading GitHub-styled local preview weaving
   actual README Markdown prose around live SVG modules (`896px` desktop / `640px` split /
   `390px` mobile + Dark/Dimmed/Light canvas switchers), or inspect `README.md` directly in
   VS Code / Cursor's built-in Markdown Preview (`bierner.markdown-preview-github-styles` matches
   GitHub's styling).
5. **Credit cleanly (optional).** Set `"attribution": "footer"` for a managed bottom-of-README
   attribution block (`<!-- markframe:footer:start/end -->`), `"attribution": true` (or `"top"`)
   to include `Built with markframe` inside the top block, or `false` to omit it.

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
- Stats strip (`monograph`, `ticker`, `tiles`, `boxed`, `native`, default `boxed`; 2–5 items):
  - `monograph` (`820px` inner / `860px` canvas booktabs KPI strip): optional `eyebrow` and `meta` do not collide (`<= 820px`); per column, `label` + right-aligned `delta`, `25px` serif `value`, and optional `11.5px` `detail` fit cleanly without overlapping vertical hairlines; optional `caption` `<= 820px`.
  - `ticker` (`820px` inner compact `44–58px` tabular mono telemetry bar): optional `eyebrow`/`meta` do not collide; per column, `label` + `delta`, `18px` mono `value`, and optional `detail` fit inside the column span after the `2px` accent tick.
  - `tiles` (`820px` inner / `860px` canvas recessed tiles, `12px` gaps): optional `32px` header `eyebrow`/`meta` fit within `792px`; per tile (`tile_w - 28px`), `label` + `delta`, `22px` serif `value`, and `detail` fit cleanly; optional `caption` `<= 820px`.
  - `boxed` (`860px` legacy framed card, 2–5 tiles across `804px`): optional `eyebrow` `<= 804px`; each tile's `label`, `value`, and `detail` `<= card_w - 28px`.
- Section divider (`monograph`, `ledger`, `strip`, `split`, `kicker`, `inline`, `boxed`, `native`, default `boxed`; optional `"level": 1 | 2 | 3` for H1/H2/H3 scale, default `2`; optional `"lead"` deck copy; optional `"anchor"` slug emitting `<a id="..."></a>`):
  - `monograph` (`820px` inner / `860px` canvas booktabs chapter rule + accent tick, open bottom): optional `index` (`<= 80px`) + `eyebrow` do not collide with right-aligned `meta`; serif `title` (`26px` H1 / `21px` H2 / `16.5px` H3) `<= 820px`; optional 1–2 line `lead` deck `<= 820px`.
  - `ledger` (`820px` inner compact inline rule): optional `eyebrow` `<= 820px`, optional `index` (`<= 80px`), sans `title` (`21px` H1 / `17px` H2 / `14px` H3) + `index` do not collide with right `meta` (`<= 300px`, `24px` minimum gutter).
  - `strip` (`820px` inner recessed band + inset accent bar): optional `index` `<= 44px`, optional hairline `meta` pill `<= 280px`; `eyebrow` and sans `title` (`19px` H1 / `15.5px` H2 / `13.5px` H3) fit within the remaining span.
  - `split` (`820px` inner two-column chapter opener): left column (`256–276px`) fits `index`/`eyebrow` + Georgia serif `title`; vertical divider; right column (`~512px`) fits 1–3 wrapped `lead` deck lines.
  - `kicker` (`820px` inner pill-kicker header): rounded accent-tinted kicker pill above Georgia serif `title`, optional right `meta` pill (`<= 240px`), and optional 1–2 line `lead` deck.
  - `inline`: real selectable GitHub Markdown heading (`#`/`##`/`###`) prefixed by a compact dark/light SVG accent badge (`<= 64×20px` numeral pill or `10×20px` accent bar), preserving GitHub's native Table of Contents and `Cmd+F` searchability.
  - `boxed` (`860px` legacy ribbon, `70px` H1 / `62px` H2 / `52px` H3): optional `index` badge `<= 28px`, optional `meta` pill `<= 300px`; `eyebrow` and `title` fit without colliding with `meta`.
- Editorial prose (`prose`: `marginalia`, `editorial`, `native`, default `marginalia`; optional `anchor` & `copy_fallback: true`): reserve for 1–2 signature overview or manifesto blocks per page (never author running documentation paragraph-by-paragraph in JSON; keep regular paragraphs in native Markdown).
  - `marginalia` (`820px` inner Tufte two-column spread): `184px` left margin rail (`index`/`eyebrow`, wrapped Georgia `title`, `note`, optional recessed `badge`) + vertical hairline + `594px` right editorial column (`lead`, `body`, up to 6 key `points` with colored dots).
  - `editorial` (`820px` inner single-column reading panel): top hairline + accent bar, serif `title`/`lead`, crisp sans `body` (up to 6 lines), optional `points` and `caption`.
- Editorial list (`list`: `grid`, `ruled`, `native`, default `grid`; optional `anchor` & `copy_fallback: true`): reserve for high-signal principle or guarantee grids rather than every bullet list in a README.
  - `grid` (`820px` inner Swiss 2-column numbered spec grid, 2–6 items): borderless hairline-ruled cells (`398px` wide) with accent numerals (`01`..`06`, `<= 24px`), bold titles, wrapped body lines, and optional right mono `tag` pills.
  - `ruled` (`820px` inner single-column ruled rows, 2–8 items): crisp horizontal hairlines with mono numerals, aligned bold labels, wrapped descriptions, and optional right `tag` pills (optimal on 390px mobile).
- Architecture diagram (`schematic`, `layers`, `boxed`, `auto`, `native`):
  - `schematic` (`820px` inner / `860px` canvas monograph flow, 2–5 linear stages across `820px` with `40px`/`64px` arrow gaps): header `title` and `meta` do not collide; each node's `title`, `sub`/`sub1`/`sub2` `<= node_w - 22px`; optional `arrow_label` `<= gap - 6px`; optional `status` and `caption` fit within `820px`.
  - `layers` (`820px` inner recessed architectural stack, 2–4 tiers, 1–6 component chips per tier): left column (`160–240px`) fits `label` and `sub`; optional right `tag` pill `<= 180px`; each chip fits `item_w - 14px`.
  - `boxed` (`860px` framed dark/light band, backwards-compatible default for `nodes`-only specs): 2–5 nodes across `804px`, `title`/`caption` do not collide, `arrow_label` `<= arrow_gap - 4px`, `status` `<= 764px`.
  - `auto` router & top-level `"diagram_preference": "auto" | "svg" | "mermaid"`: explicit per-block `variant` always wins; otherwise `auto` renders compact linear flows as `schematic`, 2–4 tier stacks as `layers`, and routes branching `edges`, `>5` nodes, `>4` layers, typed `kind` (`sequence|state|er|graph`), or raw `mermaid` to `native` interactive GitHub Mermaid (zero SVGs).
  - `"interactive": true` on any SVG diagram variant appends a collapsible `<details><summary>Interactive diagram (Mermaid)</summary>` drawer compiled from `nodes`/`layers` (or a supplied deep-dive `"mermaid"` string) so readers get GitHub's native pan/zoom/fullscreen Mermaid canvas without cluttering the page.
- Callout (`rule`, `monograph`, `notice`, `boxed`, `native`, default `boxed`): `kind` in `note|tip|important|warning|caution`;
  - `rule` (`820px` inner / `860px` canvas quiet `2.5px` left semantic bar, 0–3 wrappable lines `<= 802px`): `badge` does not collide with inline right `cta`; `14.5px` sans `title` `<= 802px`.
  - `monograph` (`820px` inner / `860px` canvas booktabs top/bottom rules + left semantic margin rail `124–168px`, 0–3 lines): `badge` fits inside the rail; `14px` sans `title` does not collide with inline right `cta`; body lines fit within `820 - rail_w - 18px`.
  - `notice` (`820px` inner recessed `subcard` bar + inset accent tick, 0–3 lines `<= 784px`): `badge` does not collide with hairline `cta` pill (`<= 240px`); `14px` sans `title` `<= 784px`.
  - `boxed` (`860px` legacy framed card): `badge` does not collide with `cta` pill; `title` and body (0–2 wrappable lines) `<= 808px`.
- Data table (`820px` inner / `860px` canvas wide, Markdown-matched type scale): `variant` in `booktabs|spec|matrix|native`
  (default `booktabs`); 2–6 columns and 1–20 rows; auto-computed column widths must fit within the
  `820px` budget (`20px` column gaps); optional `groups` column spanners must be non-overlapping and
  fit their span; optional `bar` values must be in `[0.0, 1.0]`; optional `copy_fallback: true`
  emits a collapsible `<details>` GFM table. All eight Markdown-outwards SVG components (`table`,
  `code`, `prose`, `list`, `diagram`, `callout`, `section`, `stats`) default to `"surface": "canvas"` (painting a
  palette-matched `860px` backdrop with `20px` side padding so ink stays legible even when OS
  `prefers-color-scheme` disagrees with GitHub's manual theme setting); set `"surface": "transparent"`
  (top-level or per component) for borderless `820px` host-canvas blending (`surface` is a valid no-op on
  `boxed` and `native` variants), and pair with `"light_palette": "warm-paper"` when targeting both dark
  and light GitHub themes.
- Code block (`820px` inner / `860px` canvas wide, Markdown-matched type scale): `variant` in `listing|terminal|diff|split|native`
  (default `listing`); 1–30 lines/entries (`split`: 1–25 lines per 400px pane); shares `surface`
  (`canvas` default or `transparent` opt-in) with `booktabs`/`spec`/`matrix` tables; enforces horizontal pixel bounds for line numbers,
  code text, Tufte margin annotations, recessed terminal status pills, diff `+N/-M` headers, and split
  spanners; optional `copy_fallback: true` emits a collapsible `<details>` fenced GFM block (and for
  `terminal`, emits only the clean runnable commands without prompts or stdout).
- Universal `native` variant: every registered component (`python3 scripts/render.py --list-components`)
  supports `"variant": "native"` (plus top-level `"nav_variant": "native"` and `"cards_variant": "native"`),
  emitting pure GitHub-Flavored Markdown with zero SVG files generated.
- Named mid-README `blocks`: every block ID must match `^[a-z0-9]+(?:-[a-z0-9]+)*$` (no `--`
  runs inside HTML comments), and every `<!-- markframe:block:<id> -->` marker outside Markdown
  code fences/backticks must reference a defined block ID. For blocks-only specs that should not
  prepend a top `<!-- markframe:start -->` block, set `"attribution": false`. Note that `--clean`
  prunes orphaned managed SVGs matching `hero|feature|stats|diagram|callout|table|code|prose|list` and
  `(nav|card|feature|stats|section|diagram|callout|table|code|prose|list|compile)-*.svg` in `--out`.
