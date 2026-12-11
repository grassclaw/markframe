#!/usr/bin/env python3
"""CLI wrapper delegating to markframe.cli (kept for direct script invocation)."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from markframe import cli as _cli  # noqa: E402

# Re-export public and internal symbols so scripts and tests importing `render` remain compatible.
globals().update({k: v for k, v in vars(_cli).items() if not k.startswith("__")})

if __name__ == "__main__":
    raise SystemExit(_cli.main())
