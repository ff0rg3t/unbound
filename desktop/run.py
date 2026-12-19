#!/usr/bin/env python3
"""Launch the Unbound desktop patcher from a source checkout."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from unbound_patcher.app import main

if __name__ == "__main__":
    raise SystemExit(main())
