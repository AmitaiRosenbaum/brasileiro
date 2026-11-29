#!/usr/bin/env python3
"""Sequential, resumable downloader for the MQA material manifest."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import mimetypes
import os
import random
import shutil
import subprocess
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_name(value: str) -> str:
    cleaned = "".join(c if c.isalnum() or c in " ._()-" else "_" for c in value)
    return cleaned.strip(" .")[:180] or "material"


def unique_destination(directory: Path, name: str) -> Path:
    candidate = directory / safe_name(name)
    if not candidate.exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    for index in range(2, 1000):
        candidate = directory / f"{stem}-{index}{suffix}"
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Could not find a unique destination for {name}")


def download_drive(url: str, temporary: Path) -> Path:
    command = [
        "uvx",
        "--from",
        "gdown",
        "gdown",
        "--continue",
        "--retries",
        "3",
        "--timeout",
        "60",
        "-O",
        f"{temporary}{os.sep}",
        url,
    ]
    result = subprocess.run(command, text=True, capture_output=True, timeout=900)
    if result.returncode:
        message = (result.stderr or result.stdout).strip()
        raise RuntimeError(message[-1000:] or f"gdown exited {result.returncode}")
    files = [path for path in temporary.rglob("*") if path.is_file()]
    if len(files) != 1:
        raise RuntimeError(f"Expected one Drive file, found {len(files)}")
    return files[0]


def response_name(response: object, url: str) -> str:
    headers = response.headers  # type: ignore[attr-defined]
    disposition = headers.get("Content-Disposition", "")
    for part in disposition.split(";"):
        key, separator, value = part.strip().partition("=")
        if separator and key.lower() in {"filename", "filename*"}:
            value = value.strip('"')
            if "''" in value:
                value = value.split("''", 1)[1]
            return unquote(value)
    name = Path(unquote(urlparse(url).path)).name
    if name and "." in name:
        return name
    content_type = headers.get_content_type()
    return f"material{mimetypes.guess_extension(content_type) or ''}"


def download_http(url: str, temporary: Path) -> Path:
    request = Request(url, headers={"User-Agent": "Brasileiro-MQA-Archiver/1.0"})
    with urlopen(request, timeout=90) as response:
        name = response_name(response, url)
        destination = temporary / safe_name(name)
        with destination.open("wb") as handle:
            shutil.copyfileobj(response, handle, length=1024 * 1024)
    return destination


def save_manifest(path: Path, rows: list[dict[str, str]], fields: list[str]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def log_attempt(path: Path, record: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def download_one(
    row: dict[str, str],
    args: argparse.Namespace,
    start_lock: Lock,
    move_lock: Lock,
    last_start: list[float],
    cooldown_until: list[float],
) -> dict[str, str]:
    with start_lock:
        now = time.monotonic()
        pacing_wait = last_start[0] + random.uniform(args.min_delay, args.max_delay) - now
        cooldown_wait = cooldown_until[0] - now
        time.sleep(max(0, pacing_wait, cooldown_wait))
        last_start[0] = time.monotonic()

    number = int(row["mqa_number"] or 0)
    directory = args.output_dir / f"{number:03d}-{row['video_id']}"
    directory.mkdir(parents=True, exist_ok=True)
    result = {"status": "error", "local_path": "", "sha256": "", "error": ""}
    try:
        with tempfile.TemporaryDirectory(prefix="mqa-", dir=args.output_dir) as temp:
            temporary = Path(temp)
            host = (urlparse(row["source_url"]).hostname or "").lower()
            if host in {"drive.google.com", "docs.google.com"}:
                fetched = download_drive(row["source_url"], temporary)
            else:
                fetched = download_http(row["source_url"], temporary)
            with move_lock:
                destination = unique_destination(directory, fetched.name)
                shutil.move(str(fetched), destination)
        result["status"] = "downloaded"
        result["local_path"] = str(destination.relative_to(args.output_dir.parent))
        result["sha256"] = sha256(destination)
    except Exception as error:  # Preserve evidence; cool down only on throttling.
        result["error"] = str(error).replace("\n", " ")[:1500]
        normalized = result["error"].lower()
        throttle_markers = (
            "429",
            "403",
            "too many requests",
            "rate limit",
            "quota exceeded",
            "download quota",
        )
        if any(marker in normalized for marker in throttle_markers):
            with start_lock:
                cooldown_until[0] = max(cooldown_until[0], time.monotonic() + 60)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--min-delay", type=float, default=8)
    parser.add_argument("--max-delay", type=float, default=18)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 3))
    args = parser.parse_args()

    with args.manifest.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        rows = list(reader)

    # Recover completed files if a process was interrupted after the atomic
    # move but before the manifest checkpoint. Only reconcile when the mapping
    # within a video directory is unambiguous.
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[(row["mqa_number"], row["video_id"])].append(row)
    reconciled = False
    for (number_text, video_id), group in grouped.items():
        directory = args.output_dir / f"{int(number_text):03d}-{video_id}"
        files = sorted(path for path in directory.glob("*") if path.is_file())
        tracked = {
            (args.output_dir.parent / row["local_path"]).resolve()
            for row in group
            if row["status"] == "downloaded" and row["local_path"]
        }
        untracked = [path for path in files if path.resolve() not in tracked]
        unfinished = [row for row in group if row["status"] != "downloaded"]
        if untracked and len(untracked) == len(unfinished):
            for row, path in zip(unfinished, untracked):
                row["status"] = "downloaded"
                row["local_path"] = str(path.relative_to(args.output_dir.parent))
                row["sha256"] = sha256(path)
                row["error"] = ""
                reconciled = True
    if reconciled:
        save_manifest(args.manifest, rows, fields)

    pending = [row for row in rows if row["status"] != "downloaded"]
    if args.limit:
        pending = pending[: args.limit]
    start_lock = Lock()
    move_lock = Lock()
    last_start = [0.0]
    cooldown_until = [0.0]

    def checkpoint(row: dict[str, str], result: dict[str, str]) -> None:
        row.update(result)
        save_manifest(args.manifest, rows, fields)
        log_attempt(
            args.log,
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "mqa_number": int(row["mqa_number"] or 0),
                "video_id": row["video_id"],
                "source_url": row["source_url"],
                "status": row["status"],
                "local_path": row["local_path"],
                "error": row["error"],
            },
        )

    if args.workers == 1:
        for row in pending:
            result = download_one(
                row.copy(), args, start_lock, move_lock, last_start, cooldown_until
            )
            checkpoint(row, result)
        return

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                download_one,
                row.copy(),
                args,
                start_lock,
                move_lock,
                last_start,
                cooldown_until,
            ): row
            for row in pending
        }
        for future in as_completed(futures):
            row = futures[future]
            checkpoint(row, future.result())


if __name__ == "__main__":
    main()
