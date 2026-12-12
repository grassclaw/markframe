"""Allow `python3 -m markframe ...` CLI invocation."""

from __future__ import annotations

from markframe.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
