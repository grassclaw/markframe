## Architecture

<!-- markframe:block:sec-architecture -->

Every README asset is compiled deterministically from one `spec.json` file with zero external services.

<!-- markframe:block:pipeline-flow -->

<!-- markframe:block:diagram-schematic -->

<!-- markframe:block:diagram-layers -->

<!-- markframe:block:diagram-auto-mermaid -->

## Modules

<!-- markframe:block:sec-modules -->

Place shorthand markers like `<!-- markframe:block:module-cards -->` anywhere in Markdown to splice reusable modules mid-document:

<!-- markframe:block:module-cards -->

<!-- markframe:block:table-booktabs -->

<!-- markframe:block:table-spec -->

<!-- markframe:block:table-matrix -->

<!-- markframe:block:table-native -->

<!-- markframe:block:code-listing -->

<!-- markframe:block:code-terminal -->

<!-- markframe:block:code-diff -->

<!-- markframe:block:code-split -->

<!-- markframe:block:code-native -->

## Verification

<!-- markframe:block:sec-verification -->

<!-- markframe:block:ci-warning -->

<!-- markframe:block:sec-monograph -->

<!-- markframe:block:callout-rule -->

<!-- markframe:block:sec-ledger -->

<!-- markframe:block:callout-monograph -->

<!-- markframe:block:sec-strip -->

<!-- markframe:block:callout-notice -->

<!-- markframe:block:stats-monograph -->

<!-- markframe:block:stats-ticker -->

<!-- markframe:block:stats-tiles -->

## Quick Start

```bash
python3 scripts/render.py examples/full-page/spec.json \
  -o ./assets --update-readme README.md --check --clean --check-links
```
