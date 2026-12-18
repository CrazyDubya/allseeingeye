#!/usr/bin/env python3
"""
Minimal .gitignore support: plain names, globs, "dir/" and root-anchored paths.
Negation ("!pattern") is not supported and such lines are ignored.
"""

import fnmatch
import os
from typing import List

BINARY_SNIFF_BYTES = 8192


def load_ignore_file(path: str) -> List[str]:
    """Read gitignore-style patterns from a file; a missing file gives none."""
    patterns: List[str] = []
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            for raw in handle:
                line = raw.strip()
                if line and not line.startswith(("#", "!")):
                    patterns.append(line)
    except OSError:
        pass
    return patterns


def is_ignored(rel_path: str, is_dir: bool, patterns: List[str]) -> bool:
    """Match a root-relative POSIX path against gitignore-style patterns."""
    rel_path = rel_path.replace(os.sep, "/").strip("/")
    name = rel_path.rsplit("/", 1)[-1]
    for pattern in patterns:
        dir_only = pattern.endswith("/")
        pat = pattern.rstrip("/")
        if dir_only and not is_dir:
            continue
        if "/" in pat:
            anchored = pat.lstrip("/")
            if fnmatch.fnmatch(rel_path, anchored):
                return True
        elif fnmatch.fnmatch(name, pat):
            return True
    return False


def looks_binary(file_path: str) -> bool:
    """True when the first 8 KB contain a NUL byte. Unreadable files count as not binary."""
    try:
        with open(file_path, "rb") as handle:
            return b"\0" in handle.read(BINARY_SNIFF_BYTES)
    except OSError:
        return False
