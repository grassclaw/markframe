#!/usr/bin/env python3
"""Generate the interactive Before/After Markframe showcase site into docs/.

Zero third-party dependencies (Python 3.9+ standard library only).
Supports --verify so CI / `make check` guarantees docs/ matches showcase/ specs.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from markframe import __version__  # noqa: E402
from markframe.cli import build_from_spec, github_heading_slug, load_spec, verify_from_spec  # noqa: E402

SHOWCASE_ITEMS: list[dict[str, str]] = [
    {
        "slug": "curl",
        "name": "curl",
        "tagline": "URL transfer CLI & libcurl C library",
        "upstream": "https://curl.se/",
        "repo_label": "curl/curl",
        "palette_label": "Curl Blue #093754 + Curl Green #0F564D",
    },
    {
        "slug": "jq",
        "name": "jq",
        "tagline": "Lightweight portable C JSON processor",
        "upstream": "https://jqlang.org/",
        "repo_label": "jqlang/jq",
        "palette_label": "jqlang.org Monochrome + JQ_COLORS",
    },
    {
        "slug": "ripgrep",
        "name": "ripgrep",
        "tagline": "SIMD recursive regex search in Rust",
        "upstream": "https://github.com/BurntSushi/ripgrep",
        "repo_label": "BurntSushi/ripgrep",
        "palette_label": "rg(1) Terminal Colors (Red · Magenta · Green)",
    },
    {
        "slug": "openssl",
        "name": "OpenSSL",
        "tagline": "TLS, DTLS, QUIC & provider cryptography",
        "upstream": "https://openssl-library.org/",
        "repo_label": "openssl/openssl",
        "palette_label": "OpenSSL Crimson #721412 + Neutral Paper",
    },
]

LIVE_IN_THE_WILD: list[dict[str, str]] = [
    {
        "name": "cipherTLS-io",
        "url": "https://github.com/cipherTLS-io",
        "kind": "4 repositories · Indigo & Gold + Warm Paper",
        "desc": "Verifiable OpenSSL companion engine, CLI, and workshop labs with schematic flows, terminal captures, and booktabs phase matrices.",
    },
    {
        "name": "Oakfall",
        "url": "https://github.com/Oakfall",
        "kind": "Public org · Forest Dark + Moss Paper",
        "desc": "Plain-Markdown writing studio plugin, static site, and Scrivener 3 importer pairing custom CSS-matched Moss light SVGs with forest dark mode.",
    },
    {
        "name": "tided-io",
        "url": "https://github.com/tided-io",
        "kind": "Public org · Dual-Mode Dark + Light",
        "desc": "Self-hosted dual-mode Markframe headers and structured documentation modules synced with --verify.",
    },
    {
        "name": "grassclaw/markframe",
        "url": "https://github.com/grassclaw/markframe",
        "kind": "Dogfooded · Spectral Navy + Warm Paper",
        "desc": "markframe renders its own README.md on every commit and validates every SVG under make check.",
    },
]


def _render_inline_md(text: str) -> str:
    """Render minimal inline Markdown (code spans, links, bold) safely to HTML."""
    tokens: list[str] = []

    def _stash(fragment: str) -> str:
        idx = len(tokens)
        tokens.append(fragment)
        return f"\x00T{idx}\x00"

    # Inline code first so brackets/asterisks inside code stay literal.
    text = re.sub(
        r"`([^`]+)`",
        lambda m: _stash(f"<code>{html.escape(m.group(1))}</code>"),
        text,
    )
    text = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        lambda m: _stash(
            f'<a href="{html.escape(m.group(2), quote=True)}" target="_blank" rel="noopener noreferrer">'
            f"{html.escape(m.group(1))}</a>"
        ),
        text,
    )
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(
        r"(https?://[^\s<]+)",
        lambda m: f'<a href="{m.group(1)}" target="_blank" rel="noopener noreferrer">{m.group(1)}</a>',
        escaped,
    )
    for idx, fragment in enumerate(tokens):
        escaped = escaped.replace(f"\x00T{idx}\x00", fragment)
    return escaped


_SAFE_ANCHOR_LINE_RE = re.compile(r'^<a id="([a-z0-9][a-z0-9_-]*)"></a>$')
_SAFE_SUMMARY_LINE_RE = re.compile(r"^<summary>([^<>]+)</summary>$")


def _markdown_to_html(md: str, *, allow_markframe_html: bool = False) -> str:
    """Convert the controlled showcase README / before.md subset cleanly to HTML."""
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    in_list = False

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Skip HTML comment markers cleanly.
        if stripped.startswith("<!--") and stripped.endswith("-->"):
            i += 1
            continue

        # Pass through strictly validated Markframe-rendered HTML blocks only for rendered `after` panes.
        if allow_markframe_html:
            m_anchor = _SAFE_ANCHOR_LINE_RE.fullmatch(stripped)
            if m_anchor:
                close_list()
                anchor_id = m_anchor.group(1)
                out.append(f'<span class="mf-anchor" data-mf-anchor="{anchor_id}"></span>')
                i += 1
                continue
            if stripped == '<p align="center">':
                close_list()
                block_lines = [line]
                while i + 1 < len(lines) and lines[i].strip() != "</p>":
                    i += 1
                    block_lines.append(lines[i])
                block_str = "\n".join(block_lines)
                if re.search(r"<script\b|\bon[a-z]+\s*=", block_str, re.IGNORECASE):
                    raise ValueError("unsafe HTML attribute or script detected in rendered showcase block")
                out.append(block_str)
                i += 1
                continue
            if stripped in ("<details>", "</details>"):
                close_list()
                out.append(stripped)
                i += 1
                continue
            m_sum = _SAFE_SUMMARY_LINE_RE.fullmatch(stripped)
            if m_sum:
                close_list()
                out.append(f"<summary>{html.escape(m_sum.group(1))}</summary>")
                i += 1
                continue

        # Fenced code block.
        if stripped.startswith("```"):
            close_list()
            lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            lang_attr = f' class="lang-{html.escape(lang, quote=True)}"' if lang else ""
            out.append(f"<pre><code{lang_attr}>{html.escape(chr(10).join(code_lines))}</code></pre>")
            i += 1
            continue

        if stripped == "---":
            close_list()
            out.append("<hr/>")
            i += 1
            continue

        if not stripped:
            close_list()
            i += 1
            continue

        # Headings.
        m_h = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if m_h:
            close_list()
            level = len(m_h.group(1))
            title = m_h.group(2).strip()
            anchor = github_heading_slug(title)
            anchor_attr = f' data-mf-anchor="{html.escape(anchor, quote=True)}"' if anchor else ""
            out.append(f"<h{level}{anchor_attr}>{_render_inline_md(title)}</h{level}>")
            i += 1
            continue

        # Bullet list.
        if stripped.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_render_inline_md(stripped[2:].strip())}</li>")
            i += 1
            continue

        close_list()
        out.append(f"<p>{_render_inline_md(stripped)}</p>")
        i += 1

    close_list()
    html_text = "\n".join(out)
    # Tag <source media="(prefers-color-scheme: ...)"> so the interactive dark/light button toggles them cleanly.
    html_text = html_text.replace(
        '<source media="(prefers-color-scheme: dark)"',
        '<source data-mf-theme="dark" media="(prefers-color-scheme: dark)"',
    )
    html_text = html_text.replace(
        '<source media="(prefers-color-scheme: light)"',
        '<source data-mf-theme="light" media="(prefers-color-scheme: light)"',
    )
    return html_text


def _render_showcase_panels(repo_root: Path, docs_dir: Path, verify_only: bool) -> tuple[list[dict[str, Any]], list[str]]:
    drifts: list[str] = []
    panels: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp:
        for item in SHOWCASE_ITEMS:
            slug = item["slug"]
            src_dir = repo_root / "showcase" / slug
            spec_path = src_dir / "spec.json"
            tmpl_path = src_dir / "README.template.md"
            before_path = src_dir / "before.md"
            out_assets = docs_dir / "showcase" / slug
            asset_prefix = f"./showcase/{slug}"

            spec = load_spec(spec_path)
            tmp_readme = Path(tmp) / f"{slug}-README.md"
            shutil.copyfile(tmpl_path, tmp_readme)

            if verify_only:
                item_drifts = verify_from_spec(
                    spec,
                    out_assets,
                    asset_prefix=asset_prefix,
                    check=True,
                    base_dir=spec_path.parent,
                    check_links=False,
                )
                drifts.extend([f"showcase/{slug}: {d}" for d in item_drifts])
                # Also build into tmp so we can reconstruct expected docs/index.html byte-for-byte.
                tmp_assets = Path(tmp) / f"{slug}-assets"
                written = build_from_spec(
                    spec,
                    tmp_assets,
                    update_readme_path=tmp_readme,
                    asset_prefix=asset_prefix,
                    check=True,
                    base_dir=spec_path.parent,
                    clean=True,
                    check_links=True,
                    repo_root=Path(tmp),
                )
            else:
                written = build_from_spec(
                    spec,
                    out_assets,
                    update_readme_path=tmp_readme,
                    asset_prefix=asset_prefix,
                    check=True,
                    base_dir=spec_path.parent,
                    clean=True,
                    check_links=True,
                    repo_root=Path(tmp),
                )

            after_md = tmp_readme.read_text(encoding="utf-8")
            before_md = before_path.read_text(encoding="utf-8")
            panels.append(
                {
                    **item,
                    "svg_count": len(written),
                    "before_html": _markdown_to_html(before_md, allow_markframe_html=False),
                    "after_html": _markdown_to_html(after_md, allow_markframe_html=True),
                    "spec_pretty": json.dumps(spec, indent=2),
                }
            )
    return panels, drifts


# The same bar is on the markframe, mailframe and deckframe project pages. Change all three together.
FRAME_NAV = """  <!-- frame-nav:start  The same bar is on the markframe, mailframe and deckframe pages. Change all three together. -->
  <style>.fnav{display:flex;flex-wrap:wrap;justify-content:flex-start;align-items:center;gap:4px 22px;margin:0;padding:9px 24px;background:#0d0d12;border-bottom:1px solid #2a2a35;color:#b4b4c2;font:500 13px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;letter-spacing:0}.fnav-label{font-size:11px;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:#8a8a9a}.fnav a{color:#b4b4c2;font-weight:500;text-decoration:none;padding:2px 0;border-bottom:2px solid transparent}.fnav a b{color:#fff;font-weight:700;font-size:13px;letter-spacing:0}.fnav a span{font-size:13px;font-weight:500;letter-spacing:0;color:#b4b4c2}.fnav a:hover,.fnav a:focus-visible{border-bottom-color:#8a8a9a}.fnav a[aria-current=page]{border-bottom-color:#fff}@media(max-width:560px){.fnav{padding:8px 18px;gap:4px 16px}.fnav-label,.fnav a span{display:none}}</style>
  <nav class="fnav" aria-label="Frame tools">
    <span class="fnav-label" aria-hidden="true">Frame tools</span>
    <a href="https://grassclaw.github.io/markframe/" aria-current="page"><b>markframe</b> <span>READMEs</span></a>
    <a href="https://grassclaw.github.io/mailframe/"><b>mailframe</b> <span>email</span></a>
    <a href="https://grassclaw.github.io/deckframe/"><b>deckframe</b> <span>presentations</span></a>
  </nav>
  <!-- frame-nav:end -->
"""


def _build_index_html(panels: list[dict[str, Any]]) -> str:
    tabs_html = []
    sections_html = []
    for idx, panel in enumerate(panels):
        slug = panel["slug"]
        active_cls = " active" if idx == 0 else ""
        selected = "true" if idx == 0 else "false"
        tabs_html.append(
            f'<button type="button" class="tab-btn{active_cls}" role="tab" '
            f'aria-selected="{selected}" data-tab="{slug}">'
            f'<span class="tab-name">{html.escape(panel["name"])}</span>'
            f'<span class="tab-sub">{html.escape(panel["repo_label"])}</span>'
            f"</button>"
        )
        sections_html.append(
            f"""
    <section class="showcase-panel{active_cls}" data-panel="{slug}">
      <div class="panel-meta">
        <div>
          <span class="badge-demo">UNOFFICIAL MARKFRAME DEMO</span>
          <span class="meta-text">{html.escape(panel["tagline"])} &middot; {panel["svg_count"]} dark+light SVGs &middot; {html.escape(panel["palette_label"])}</span>
        </div>
        <a class="upstream-link" href="{html.escape(panel["upstream"], quote=True)}" target="_blank" rel="noopener noreferrer">Official project &nearr;</a>
      </div>

      <div class="compare-grid" data-view="split">
        <div class="pane pane-before">
          <div class="pane-head">
            <span class="pane-dot before"></span>
            <strong>Before</strong>
            <span class="pane-sub">Plain GitHub Markdown</span>
          </div>
          <div class="gh-canvas">
            <article class="markdown-body">{panel["before_html"]}</article>
          </div>
        </div>
        <div class="pane pane-after">
          <div class="pane-head">
            <span class="pane-dot after"></span>
            <strong>After</strong>
            <span class="pane-sub">Markframe (dark + light SVG)</span>
          </div>
          <div class="gh-canvas">
            <article class="markdown-body">{panel["after_html"]}</article>
          </div>
        </div>
      </div>

      <details class="spec-drawer">
        <summary>Inspect <code>showcase/{slug}/spec.json</code> ({len(panel["spec_pretty"].splitlines())} lines &rarr; {panel["svg_count"]} SVGs)</summary>
        <pre><code>{html.escape(panel["spec_pretty"])}</code></pre>
      </details>
    </section>"""
        )

    wild_cards = []
    for item in LIVE_IN_THE_WILD:
        wild_cards.append(
            f"""
        <a class="wild-card" href="{html.escape(item["url"], quote=True)}" target="_blank" rel="noopener noreferrer">
          <div class="wild-top">
            <strong>{html.escape(item["name"])}</strong>
            <span class="wild-arrow">&nearr;</span>
          </div>
          <div class="wild-kind">{html.escape(item["kind"])}</div>
          <p>{html.escape(item["desc"])}</p>
        </a>"""
        )

    action_yaml = html.escape(
        """name: README Gate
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
          mode: verify"""
    )

    return f"""<!doctype html>
<html lang="en" data-theme="dark" data-viewport="desktop">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>markframe — Before &amp; After GitHub README Showcase</title>
  <meta name="description" content="Zero-dependency Python renderer for webpage-grade, GitHub-safe dark and light SVG README modules. Interactive before-and-after demos for curl, jq, ripgrep, and OpenSSL."/>
  <style>
    :root {{
      --bg: #070b14;
      --surface: #0e1422;
      --surface-2: #141c2f;
      --border: #22304d;
      --fg: #eef3fc;
      --muted: #9eb0cc;
      --dim: #7386a6;
      --accent: #5bc8ff;
      --accent-2: #34d399;
      --gh-bg: #0d1117;
      --gh-fg: #e6edf3;
      --gh-muted: #8b949e;
      --gh-border: #30363d;
      --gh-code: #161b22;
      --gh-link: #58a6ff;
    }}
    html[data-theme="light"] {{
      --bg: #f6f4ef;
      --surface: #ffffff;
      --surface-2: #f0ece4;
      --border: #d9d2c5;
      --fg: #181a24;
      --muted: #4b5264;
      --dim: #666d80;
      --accent: #0284c7;
      --accent-2: #0f766e;
      --gh-bg: #ffffff;
      --gh-fg: #1f2328;
      --gh-muted: #59636e;
      --gh-border: #d0d7de;
      --gh-code: #f6f8fa;
      --gh-link: #0969da;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
      background: var(--bg);
      color: var(--fg);
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
    }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .wrap {{ max-width: 1440px; margin: 0 auto; padding: 0 24px; }}

    /* Top hero */
    header.site-hero {{
      border-bottom: 1px solid var(--border);
      padding: 40px 0 32px;
      background: radial-gradient(60% 90% at 50% 0%, rgba(91, 200, 255, 0.10), transparent 70%);
    }}
    .hero-top {{
      display: flex;
      flex-wrap: wrap;
      align-items: flex-start;
      justify-content: space-between;
      gap: 20px;
    }}
    .eyebrow {{
      font: 700 12px/1 ui-monospace, SFMono-Regular, Menlo, monospace;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      color: var(--accent);
      margin-bottom: 10px;
    }}
    h1 {{
      margin: 0 0 10px;
      font-size: clamp(28px, 3.8vw, 44px);
      line-height: 1.1;
      letter-spacing: -0.025em;
    }}
    .lead {{
      margin: 0;
      max-width: 68ch;
      color: var(--muted);
      font-size: 16px;
    }}
    .hero-actions {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      margin-top: 20px;
    }}
    .btn {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 9px 16px;
      border-radius: 8px;
      font-size: 14px;
      font-weight: 600;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--fg);
      cursor: pointer;
    }}
    .btn.primary {{
      background: var(--accent);
      color: #06131f;
      border-color: var(--accent);
    }}
    html[data-theme="light"] .btn.primary {{ color: #ffffff; }}
    .install-chip {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      padding: 8px 12px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface);
      font: 13px/1.2 ui-monospace, SFMono-Regular, Menlo, monospace;
      color: var(--fg);
    }}
    .copy-btn {{
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--muted);
      border-radius: 6px;
      padding: 4px 8px;
      font-size: 12px;
      cursor: pointer;
    }}
    .copy-btn:hover {{ color: var(--fg); border-color: var(--accent); }}

    /* Sticky toolbar */
    .toolbar {{
      position: sticky;
      top: 0;
      z-index: 20;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
      padding: 12px 0;
    }}
    .toolbar-inner {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .tabs {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .tab-btn {{
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      padding: 7px 14px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: transparent;
      color: var(--muted);
      cursor: pointer;
      text-align: left;
    }}
    .tab-btn.active {{
      background: var(--surface-2);
      border-color: var(--accent);
      color: var(--fg);
    }}
    .tab-name {{ font-weight: 700; font-size: 14px; }}
    .tab-sub {{ font: 11px/1.2 ui-monospace, SFMono-Regular, Menlo, monospace; color: var(--dim); }}
    .controls {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }}
    .seg {{
      display: inline-flex;
      border: 1px solid var(--border);
      border-radius: 8px;
      overflow: hidden;
      background: var(--surface-2);
    }}
    .seg button {{
      border: 0;
      background: transparent;
      color: var(--muted);
      padding: 7px 12px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
    }}
    .seg button.active {{
      background: var(--accent);
      color: #06131f;
    }}
    html[data-theme="light"] .seg button.active {{ color: #ffffff; }}

    /* Showcase panels */
    main {{ padding: 28px 0 64px; }}
    .showcase-panel {{ display: none; }}
    .showcase-panel.active {{ display: block; }}
    .panel-meta {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 16px;
    }}
    .badge-demo {{
      display: inline-block;
      padding: 3px 8px;
      border-radius: 999px;
      font: 700 11px/1.2 ui-monospace, SFMono-Regular, Menlo, monospace;
      background: rgba(91, 200, 255, 0.14);
      color: var(--accent);
      border: 1px solid rgba(91, 200, 255, 0.35);
      margin-right: 10px;
    }}
    .meta-text {{ color: var(--muted); font-size: 14px; }}
    .upstream-link {{ font-size: 13px; font-weight: 600; }}

    .compare-grid {{
      display: grid;
      grid-template-columns: 1fr 1.35fr;
      gap: 18px;
      align-items: start;
    }}
    .compare-grid[data-view="after"] {{ grid-template-columns: 1fr; max-width: 960px; margin: 0 auto; }}
    .compare-grid[data-view="after"] .pane-before {{ display: none; }}
    .compare-grid[data-view="before"] {{ grid-template-columns: 1fr; max-width: 960px; margin: 0 auto; }}
    .compare-grid[data-view="before"] .pane-after {{ display: none; }}
    html[data-viewport="mobile"] .compare-grid {{
      grid-template-columns: 390px 390px;
      justify-content: center;
      overflow-x: auto;
    }}
    html[data-viewport="mobile"] .compare-grid[data-view="after"],
    html[data-viewport="mobile"] .compare-grid[data-view="before"] {{
      grid-template-columns: 390px;
    }}
    @media (max-width: 1040px) {{
      .compare-grid {{ grid-template-columns: 1fr; }}
    }}

    .pane {{
      border: 1px solid var(--border);
      border-radius: 12px;
      overflow: hidden;
      background: var(--gh-bg);
    }}
    .pane-head {{
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 10px 14px;
      border-bottom: 1px solid var(--gh-border);
      background: var(--surface-2);
      font-size: 13px;
    }}
    .pane-dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; }}
    .pane-dot.before {{ background: var(--dim); }}
    .pane-dot.after {{ background: var(--accent-2); }}
    .pane-sub {{ color: var(--muted); font-size: 12px; margin-left: auto; }}

    /* Simulated GitHub README canvas */
    .gh-canvas {{
      padding: 24px;
      background: var(--gh-bg);
      color: var(--gh-fg);
    }}
    html[data-viewport="mobile"] .gh-canvas {{ padding: 14px; }}
    .markdown-body {{ font-size: 15px; line-height: 1.6; }}
    .markdown-body [data-mf-anchor],
    .markdown-body h1,
    .markdown-body h2,
    .markdown-body h3 {{ scroll-margin-top: 72px; }}
    .mf-anchor {{ display: block; height: 0; }}
    .markdown-body h1 {{
      font-size: 26px;
      padding-bottom: 8px;
      border-bottom: 1px solid var(--gh-border);
      margin: 18px 0 12px;
    }}
    .markdown-body h2 {{
      font-size: 20px;
      padding-bottom: 6px;
      border-bottom: 1px solid var(--gh-border);
      margin: 22px 0 12px;
    }}
    .markdown-body p {{ margin: 0 0 14px; }}
    .markdown-body ul {{ margin: 0 0 14px; padding-left: 22px; }}
    .markdown-body li {{ margin: 4px 0; }}
    .markdown-body hr {{ border: 0; border-top: 1px solid var(--gh-border); margin: 20px 0; }}
    .markdown-body a {{ color: var(--gh-link); }}
    .markdown-body code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 85%;
      background: var(--gh-code);
      padding: 2px 6px;
      border-radius: 5px;
    }}
    .markdown-body pre {{
      background: var(--gh-code);
      border: 1px solid var(--gh-border);
      border-radius: 8px;
      padding: 14px;
      overflow-x: auto;
      margin: 0 0 14px;
    }}
    .markdown-body pre code {{ background: transparent; padding: 0; font-size: 13px; }}
    .markdown-body img {{ max-width: 100%; height: auto; vertical-align: middle; }}
    .markdown-body details {{
      border: 1px solid var(--gh-border);
      border-radius: 8px;
      padding: 8px 12px;
      margin: 0 0 14px;
      background: var(--gh-code);
    }}
    .markdown-body summary {{ cursor: pointer; font-weight: 600; font-size: 13px; color: var(--gh-muted); }}

    .spec-drawer {{
      margin-top: 16px;
      border: 1px solid var(--border);
      border-radius: 10px;
      background: var(--surface);
      padding: 10px 14px;
    }}
    .spec-drawer summary {{ cursor: pointer; font-weight: 600; font-size: 13px; color: var(--muted); }}
    .spec-drawer pre {{
      margin: 12px 0 0;
      padding: 14px;
      border-radius: 8px;
      background: var(--gh-bg);
      color: var(--gh-fg);
      overflow-x: auto;
      font-size: 12px;
      max-height: 420px;
    }}

    /* Lower sections */
    section.lower {{
      margin-top: 56px;
      padding-top: 36px;
      border-top: 1px solid var(--border);
    }}
    section.lower h2 {{
      margin: 0 0 8px;
      font-size: 24px;
      letter-spacing: -0.02em;
    }}
    section.lower .sub {{ margin: 0 0 22px; color: var(--muted); }}
    .wild-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 14px;
    }}
    .wild-card {{
      display: block;
      padding: 18px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--fg);
      transition: border-color 0.15s ease;
    }}
    .wild-card:hover {{ border-color: var(--accent); text-decoration: none; }}
    .wild-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }}
    .wild-arrow {{ color: var(--accent); font-weight: 700; }}
    .wild-kind {{
      font: 600 11px/1.3 ui-monospace, SFMono-Regular, Menlo, monospace;
      color: var(--accent-2);
      margin-bottom: 8px;
    }}
    .wild-card p {{ margin: 0; font-size: 13.5px; color: var(--muted); }}

    .cta-grid {{
      display: grid;
      grid-template-columns: 1.1fr 0.9fr;
      gap: 20px;
      align-items: stretch;
    }}
    @media (max-width: 900px) {{ .cta-grid {{ grid-template-columns: 1fr; }} }}
    .cta-box {{
      padding: 22px;
      border-radius: 12px;
      border: 1px solid var(--border);
      background: var(--surface);
    }}
    .cta-box h3 {{ margin: 0 0 8px; font-size: 18px; }}
    .cta-box p {{ margin: 0 0 14px; color: var(--muted); font-size: 14px; }}
    .cta-box pre {{
      margin: 0;
      padding: 14px;
      border-radius: 8px;
      background: var(--gh-bg);
      color: var(--gh-fg);
      border: 1px solid var(--gh-border);
      overflow-x: auto;
      font-size: 12.5px;
    }}
    footer {{
      border-top: 1px solid var(--border);
      padding: 24px 0 40px;
      color: var(--dim);
      font-size: 13px;
    }}
  </style>
</head>
<body>
{FRAME_NAV}  <header class="site-hero">
    <div class="wrap">
      <div class="eyebrow">MARKFRAME v{html.escape(__version__)} &middot; ZERO-DEPENDENCY GITHUB README ENGINE</div>
      <h1>Before &amp; After: Iconic OSS READMEs in Markframe</h1>
      <p class="lead">
        One small JSON spec compiles into self-hosted, GitHub-safe dark and light SVG modules &mdash;
        zero third-party badge outages, pixel-bounds verified, readable on GitHub Desktop and Mobile.
      </p>
      <div class="hero-actions">
        <a class="btn primary" href="https://github.com/grassclaw/markframe" target="_blank" rel="noopener noreferrer">View on GitHub &nearr;</a>
        <a class="btn" href="https://github.com/grassclaw/markframe/discussions" target="_blank" rel="noopener noreferrer">Request a README Remake &nearr;</a>
        <span class="install-chip">
          <code id="install-cmd">pip install git+https://github.com/grassclaw/markframe.git</code>
          <button type="button" class="copy-btn" data-copy="install-cmd">Copy</button>
        </span>
      </div>
    </div>
  </header>

  <div class="toolbar">
    <div class="wrap toolbar-inner">
      <div class="tabs" role="tablist" aria-label="Showcase projects">
        {"".join(tabs_html)}
      </div>
      <div class="controls">
        <div class="seg" role="group" aria-label="View mode">
          <button type="button" class="active" data-set-view="split">Split</button>
          <button type="button" data-set-view="after">After</button>
          <button type="button" data-set-view="before">Before</button>
        </div>
        <div class="seg" role="group" aria-label="Color theme">
          <button type="button" class="active" data-set-theme="dark">Dark</button>
          <button type="button" data-set-theme="light">Light</button>
        </div>
        <div class="seg" role="group" aria-label="Viewport width">
          <button type="button" class="active" data-set-viewport="desktop">Desktop</button>
          <button type="button" data-set-viewport="mobile">Mobile</button>
        </div>
      </div>
    </div>
  </div>

  <main class="wrap">
    {"".join(sections_html)}

    <section class="lower" id="live-in-the-wild">
      <h2>Live in the Wild</h2>
      <p class="sub">Real repositories running self-hosted Markframe dark + light modules today.</p>
      <div class="wild-grid">
        {"".join(wild_cards)}
      </div>
    </section>

    <section class="lower" id="adopt">
      <h2>Zero-Friction Maintainer Adoption</h2>
      <p class="sub">Keep SVGs byte-for-byte synced in CI, or invite a dark + light PR for your repo.</p>
      <div class="cta-grid">
        <div class="cta-box">
          <h3>Reusable GitHub Action (CI Drift Gate)</h3>
          <p>Drop this workflow into any repository to verify layout bounds, XML safety, and local links on every PR:</p>
          <pre><code>{action_yaml}</code></pre>
        </div>
        <div class="cta-box">
          <h3>Want a Markframe README for your repo?</h3>
          <p>
            We never spam unsolicited README redesign PRs. Drop your repository link in Discussions
            and we will build an opt-in dark + light <code>spec.json</code> preview for you to review first.
          </p>
          <p>
            Or scaffold your own starter spec in 5 seconds locally with zero third-party dependencies:
          </p>
          <pre><code>markframe init /path/to/repo --render
markframe preview spec.json</code></pre>
          <div style="margin-top: 16px;">
            <a class="btn primary" href="https://github.com/grassclaw/markframe/discussions" target="_blank" rel="noopener noreferrer">Drop Your Repo in Discussions &nearr;</a>
          </div>
        </div>
      </div>
    </section>
  </main>

  <footer>
    <div class="wrap">
      Unofficial visual showcase demos for curl, jq, ripgrep, and OpenSSL are independent demonstrations of Markframe and are not affiliated with or endorsed by those projects. Built with MIT-licensed <a href="https://github.com/grassclaw/markframe">markframe</a>.
    </div>
  </footer>

  <script>
    (function () {{
      var root = document.documentElement;
      function applyTheme(theme) {{
        root.setAttribute("data-theme", theme);
        document.querySelectorAll("[data-set-theme]").forEach(function (btn) {{
          btn.classList.toggle("active", btn.getAttribute("data-set-theme") === theme);
        }});
        document.querySelectorAll("source[data-mf-theme]").forEach(function (src) {{
          var kind = src.getAttribute("data-mf-theme");
          src.media = kind === theme ? "all" : "not all";
        }});
      }}
      function applyView(view) {{
        document.querySelectorAll("[data-set-view]").forEach(function (btn) {{
          btn.classList.toggle("active", btn.getAttribute("data-set-view") === view);
        }});
        document.querySelectorAll(".compare-grid").forEach(function (grid) {{
          grid.setAttribute("data-view", view);
        }});
      }}
      function applyViewport(vp) {{
        root.setAttribute("data-viewport", vp);
        document.querySelectorAll("[data-set-viewport]").forEach(function (btn) {{
          btn.classList.toggle("active", btn.getAttribute("data-set-viewport") === vp);
        }});
      }}
      function applyTab(slug) {{
        document.querySelectorAll(".tab-btn").forEach(function (btn) {{
          var on = btn.getAttribute("data-tab") === slug;
          btn.classList.toggle("active", on);
          btn.setAttribute("aria-selected", on ? "true" : "false");
        }});
        document.querySelectorAll(".showcase-panel").forEach(function (panel) {{
          panel.classList.toggle("active", panel.getAttribute("data-panel") === slug);
        }});
      }}
      document.querySelectorAll("[data-set-theme]").forEach(function (btn) {{
        btn.addEventListener("click", function () {{ applyTheme(btn.getAttribute("data-set-theme")); }});
      }});
      document.querySelectorAll("[data-set-view]").forEach(function (btn) {{
        btn.addEventListener("click", function () {{ applyView(btn.getAttribute("data-set-view")); }});
      }});
      document.querySelectorAll("[data-set-viewport]").forEach(function (btn) {{
        btn.addEventListener("click", function () {{ applyViewport(btn.getAttribute("data-set-viewport")); }});
      }});
      document.querySelectorAll(".tab-btn").forEach(function (btn) {{
        btn.addEventListener("click", function () {{ applyTab(btn.getAttribute("data-tab")); }});
      }});
      document.querySelectorAll("[data-copy]").forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          var el = document.getElementById(btn.getAttribute("data-copy"));
          if (!el || !navigator.clipboard) return;
          navigator.clipboard.writeText(el.textContent.trim()).then(function () {{
            var prev = btn.textContent;
            btn.textContent = "Copied";
            setTimeout(function () {{ btn.textContent = prev; }}, 1200);
          }});
        }});
      }});
      document.querySelectorAll(".pane a[href^='#']").forEach(function (link) {{
        link.addEventListener("click", function (ev) {{
          var pane = link.closest(".pane");
          var frag = (link.getAttribute("href") || "").slice(1);
          if (!pane || !frag) return;
          var target = Array.prototype.find.call(
            pane.querySelectorAll("[data-mf-anchor]"),
            function (el) {{ return el.getAttribute("data-mf-anchor") === frag; }}
          );
          if (target) {{
            ev.preventDefault();
            target.scrollIntoView({{ behavior: "smooth", block: "start" }});
          }}
        }});
      }});
      var params = new URLSearchParams(window.location.search);
      var reqDemo = (params.get("demo") || "").toLowerCase();
      var validTab = Array.prototype.find.call(
        document.querySelectorAll(".tab-btn"),
        function (btn) {{ return btn.getAttribute("data-tab") === reqDemo; }}
      );
      if (validTab) {{ applyTab(reqDemo); }}
      var reqTheme = params.get("theme");
      applyTheme(reqTheme === "light" ? "light" : "dark");
    }})();
  </script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or verify the Markframe Before/After showcase site in docs/.")
    parser.add_argument("--verify", action="store_true", help="Verify docs/ matches showcase/ specs byte-for-byte.")
    args = parser.parse_args(argv)

    docs_dir = _REPO_ROOT / "docs"
    panels, drifts = _render_showcase_panels(_REPO_ROOT, docs_dir, verify_only=args.verify)
    expected_html = _build_index_html(panels)
    index_path = docs_dir / "index.html"

    if args.verify:
        if not index_path.is_file() or index_path.read_text(encoding="utf-8") != expected_html:
            drifts.append("docs/index.html differs from generated showcase HTML")
        if not (docs_dir / ".nojekyll").is_file():
            drifts.append("docs/.nojekyll is missing")
        if drifts:
            for d in drifts:
                print(f"drift: {d}", file=sys.stderr)
            return 1
        print(f"verified docs/ showcase ({len(panels)} demos, {sum(p['svg_count'] for p in panels)} SVGs)")
        return 0

    docs_dir.mkdir(parents=True, exist_ok=True)
    index_path.write_text(expected_html, encoding="utf-8")
    # Write .nojekyll so GitHub Pages serves docs/ as pure static assets without Jekyll transforms.
    (docs_dir / ".nojekyll").write_text("", encoding="utf-8")
    print(f"built docs/index.html with {len(panels)} showcase demos ({sum(p['svg_count'] for p in panels)} SVGs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
