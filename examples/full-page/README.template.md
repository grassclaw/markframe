## Architecture

<!-- markframe:block:sec-architecture -->

Every README asset is compiled deterministically from one `spec.json` file with zero external services.

<!-- markframe:block:pipeline-flow -->

## Modules

<!-- markframe:block:sec-modules -->

Place shorthand markers like `<!-- markframe:block:module-cards -->` anywhere in Markdown to splice reusable modules mid-document:

<!-- markframe:block:module-cards -->

<!-- markframe:block:table-booktabs -->

<!-- markframe:block:table-spec -->

<!-- markframe:block:table-matrix -->

<!-- markframe:block:table-native -->

## Verification

<!-- markframe:block:sec-verification -->

<!-- markframe:block:ci-warning -->

## Quick Start

```bash
python3 scripts/render.py examples/full-page/spec.json \
  -o ./assets --update-readme README.md --check --clean --check-links
```
