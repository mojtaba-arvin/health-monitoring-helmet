#!/usr/bin/env python3
"""Expose the repository local branch validator through the consumer contract."""
from __future__ import annotations

from check_branch_name import validate


def is_valid_branch_name(name: str) -> bool:
    """Return whether name satisfies the canonical local branch policy."""
    if not isinstance(name, str):
        return False
    errors = validate(name)
    if type(errors) is not list or any(type(error) is not str for error in errors):
        raise TypeError("check_branch_name.validate must return list[str]")
    return not errors
