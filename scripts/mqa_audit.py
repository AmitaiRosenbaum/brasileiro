#!/usr/bin/env python3
"""Verify an MQA archive and optionally remove byte-identical untracked files."""

from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--remove-untracked-duplicates", action="store_true")
    args = parser.parse_args()

    manifest = args.data_root / "manifest.csv"
    with manifest.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    tracked_paths: set[Path] = set()
    tracked_hashes: set[str] = set()
    problems: list[str] = []
    for row in rows:
        path = (args.data_root / row["local_path"]).resolve()
        tracked_paths.add(path)
        if not path.is_file():
            problems.append(f"missing: {path}")
            continue
        actual = digest(path)
        if actual != row["sha256"]:
            problems.append(f"checksum mismatch: {path}")
        tracked_hashes.add(actual)

    extras = [
        path
        for path in (args.data_root / "materials").rglob("*")
        if path.is_file() and path.resolve() not in tracked_paths
    ]
    duplicate_extras: list[Path] = []
    unique_extras: list[Path] = []
    for path in extras:
        if digest(path) in tracked_hashes:
            duplicate_extras.append(path)
        else:
            unique_extras.append(path)

    if args.remove_untracked_duplicates:
        for path in duplicate_extras:
            path.unlink()

    print(f"manifest rows: {len(rows)}")
    print(f"verified tracked files: {len(tracked_paths) - len(problems)}")
    print(f"integrity problems: {len(problems)}")
    print(f"untracked duplicate files: {len(duplicate_extras)}")
    print(f"untracked unique files: {len(unique_extras)}")
    if args.remove_untracked_duplicates:
        print(f"removed byte-identical untracked files: {len(duplicate_extras)}")
    for problem in problems:
        print(problem)
    for path in unique_extras:
        print(f"unique untracked file retained: {path}")
    if problems or unique_extras:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
