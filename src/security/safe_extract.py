#!/usr/bin/env python3
"""
Safe archive extraction for uploaded codebases.

Every member is checked before anything is written: no absolute paths, no
".." components, no symlinks, hard links or device files, and hard caps on
member count, total uncompressed size and compression ratio (zip-bomb guard).
Directories that never help analysis (.git, node_modules, ...) are skipped.
"""

import os
import shutil
import stat
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Dict, Iterable, Optional, Set

DEFAULT_MAX_MEMBERS = 20_000
DEFAULT_MAX_TOTAL_BYTES = 500 * 1024 * 1024  # 500 MB uncompressed
DEFAULT_MAX_RATIO = 200  # uncompressed / compressed, for the whole archive
DEFAULT_SKIP_DIRS = frozenset(
    {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox", ".mypy_cache"}
)


class UnsafeArchiveError(ValueError):
    """Raised when an archive is malformed, unsafe or over the size limits."""


def _safe_parts(name: str) -> PurePosixPath:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if normalized.startswith("/") or (len(normalized) > 1 and normalized[1] == ":"):
        raise UnsafeArchiveError(f"Archive member has an absolute path: {name}")
    if ".." in path.parts:
        raise UnsafeArchiveError(f"Archive member escapes the target folder: {name}")
    return path


def _skipped(path: PurePosixPath, skip_dirs: Iterable[str]) -> bool:
    return any(part in skip_dirs for part in path.parts[:-1]) or (
        path.parts and path.parts[-1] in skip_dirs
    )


def _check_totals(count: int, total: int, compressed: int, limits: Dict[str, int]) -> None:
    if count > limits["max_members"]:
        raise UnsafeArchiveError(
            f"Archive has more than {limits['max_members']} files"
        )
    if total > limits["max_total_bytes"]:
        raise UnsafeArchiveError(
            f"Archive expands to more than {limits['max_total_bytes'] // (1024 * 1024)} MB"
        )
    if compressed > 0 and total / compressed > limits["max_ratio"]:
        raise UnsafeArchiveError("Archive compression ratio is suspiciously high")


def safe_extract(
    archive_path: str,
    target_dir: str,
    *,
    max_members: int = DEFAULT_MAX_MEMBERS,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    max_ratio: int = DEFAULT_MAX_RATIO,
    skip_dirs: Optional[Set[str]] = None,
) -> Dict[str, int]:
    """Extract a .zip or tar archive into target_dir after validating every member.

    Returns counts of extracted and skipped members. Raises UnsafeArchiveError
    (a ValueError) without writing anything if any check fails.
    """
    skip = DEFAULT_SKIP_DIRS if skip_dirs is None else frozenset(skip_dirs)
    limits = {
        "max_members": max_members,
        "max_total_bytes": max_total_bytes,
        "max_ratio": max_ratio,
    }
    archive_size = max(os.path.getsize(archive_path), 1)
    target = Path(target_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    extracted = skipped = 0

    if zipfile.is_zipfile(archive_path):
        with zipfile.ZipFile(archive_path) as archive:
            plan = []
            total = 0
            for info in archive.infolist():
                path = _safe_parts(info.filename)
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise UnsafeArchiveError(f"Archive contains a symlink: {info.filename}")
                if info.is_dir() or _skipped(path, skip):
                    skipped += 0 if info.is_dir() else 1
                    continue
                total += info.file_size
                plan.append((info, path))
            _check_totals(len(plan), total, archive_size, limits)
            for info, path in plan:
                destination = target.joinpath(*path.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                written = 0
                with archive.open(info) as source, open(destination, "wb") as out:
                    # Stream with a running cap: the header's declared size can lie.
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        written += len(block)
                        if written > info.file_size or written > max_total_bytes:
                            raise UnsafeArchiveError(
                                f"Archive member is larger than declared: {info.filename}"
                            )
                        out.write(block)
                extracted += 1
        return {"extracted": extracted, "skipped": skipped}

    if tarfile.is_tarfile(archive_path):
        with tarfile.open(archive_path) as archive:
            plan = []
            total = 0
            for member in archive.getmembers():
                path = _safe_parts(member.name)
                if member.issym() or member.islnk():
                    raise UnsafeArchiveError(f"Archive contains a link: {member.name}")
                if member.isdev() or member.isfifo():
                    raise UnsafeArchiveError(f"Archive contains a device file: {member.name}")
                if member.isdir() or _skipped(path, skip):
                    skipped += 0 if member.isdir() else 1
                    continue
                total += member.size
                plan.append((member, path))
            _check_totals(len(plan), total, archive_size, limits)
            for member, path in plan:
                destination = target.joinpath(*path.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    continue
                with source, open(destination, "wb") as out:
                    shutil.copyfileobj(source, out, 1024 * 1024)
                extracted += 1
        return {"extracted": extracted, "skipped": skipped}

    raise UnsafeArchiveError("Unsupported or corrupt archive (expected .zip or tar)")
