#!/usr/bin/env python3
"""Consumer adapter exposing the repository branch policy to shared detectors."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from check_branch_name import validate  # noqa: E402


def is_valid_branch_name(name: str) -> bool:
    """Return whether name satisfies the repository's existing branch policy."""
    if not isinstance(name, str):
        return False
    return not validate(name)
