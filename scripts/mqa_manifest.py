#!/usr/bin/env python3
"""Build an auditable manifest of supplementary links from MQA descriptions."""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from urllib.parse import urlparse


URL_RE = re.compile(r"https?://[^\s<>\]\[\"']+")
MQA_RE = re.compile(r"\bMQA\s*#\s*(\d+)\b", re.IGNORECASE)
VIDEO_NUMBER_OVERRIDES = {
    # Early public entries use inconsistent titles on YouTube.
    "-9ResEO-hI4": 2,  # "Songs We Love #2"
    "maOt_QhK0YU": 3,  # typo: "MQL #3"
}
REDIRECT_TARGETS = {
    # These MQA descriptions intentionally point to a second YouTube video;
    # the supplementary Drive link lives in that target video's description.
    "xrLoC6UCVLA": (183, "aFEv-NQPKc0"),
    "FEGfDaGrMRk": (192, "6p6tOnvd35A"),
    "b5zFUYVfuDQ": (213, "jEWyVlJpz8w"),
    "BypFzlewXh0": (237, "JNuMypSVf9s"),
}
MATERIAL_MARKER_RE = re.compile(
    r"(?:material(?:\s+de\s+apoio)?|download|cifra|partitura|tablatura|\btab\b)",
    re.IGNORECASE,
)
SOCIAL_HOSTS = {
    "instagram.com",
    "www.instagram.com",
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "facebook.com",
    "www.facebook.com",
    "onerpm.com",
    "ps.onerpm.com",
}


def clean_url(value: str) -> str:
    return value.rstrip(".,;:!?)")


def is_material_link(url: str, context: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in SOCIAL_HOSTS:
        return False
    if host in {"drive.google.com", "docs.google.com"}:
        return True
    return bool(MATERIAL_MARKER_RE.search(context))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--metadata-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    video_by_id: dict[str, dict[str, str]] = {}
    jsonl = args.metadata_dir / "videos.jsonl"
    if jsonl.exists():
        content = jsonl.read_text(encoding="utf-8")
        decoder = json.JSONDecoder()
        offset = 0
        while offset < len(content):
            while offset < len(content) and content[offset].isspace():
                offset += 1
            if offset >= len(content):
                break
            try:
                item, offset = decoder.raw_decode(content, offset)
            except json.JSONDecodeError:
                # Preserve recovery from a truncated final checkpoint entry.
                next_line = content.find("\n", offset)
                if next_line < 0:
                    break
                offset = next_line + 1
                continue
            if item.get("id"):
                video_by_id[item["id"]] = item

    # A one-video validation or an interrupted run may have a full info JSON
    # before its compact JSONL ledger entry exists.
    for info_path in args.metadata_dir.glob("*.info.json"):
        video_id = info_path.name.removesuffix(".info.json")
        if video_id in video_by_id:
            continue
        try:
            full_item = json.loads(info_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        video_by_id[video_id] = {
            key: full_item.get(key, "")
            for key in ("id", "title", "upload_date", "webpage_url")
        }

    rows: list[dict[str, str | int]] = []
    for description_path in sorted(args.metadata_dir.glob("*.description")):
        video_id = description_path.stem
        item = video_by_id.get(video_id, {})
        title = item.get("title", "")
        match = MQA_RE.search(title)
        number = VIDEO_NUMBER_OVERRIDES.get(
            video_id, int(match.group(1)) if match else 0
        )
        description = description_path.read_text(encoding="utf-8", errors="replace")
        lines = description.splitlines()
        seen: set[str] = set()
        link_index = 0
        for line_no, line in enumerate(lines):
            for found in URL_RE.findall(line):
                url = clean_url(found)
                context = "\n".join(lines[max(0, line_no - 4) : line_no + 2])
                if url in seen or not is_material_link(url, context):
                    continue
                seen.add(url)
                link_index += 1
                rows.append(
                    {
                        "mqa_number": number,
                        "video_id": video_id,
                        "video_title": title,
                        "video_url": item.get(
                            "webpage_url", f"https://www.youtube.com/watch?v={video_id}"
                        ),
                        "upload_date": item.get("upload_date", ""),
                        "link_index": link_index,
                        "source_url": url,
                        "source_host": urlparse(url).hostname or "",
                        "context": " ".join(context.split()),
                        "status": "pending",
                        "local_path": "",
                        "sha256": "",
                        "error": "",
                    }
                )

    redirect_dir = args.metadata_dir.parent / "redirects"
    for target_id, (number, source_video_id) in REDIRECT_TARGETS.items():
        description_path = redirect_dir / f"{target_id}.description"
        if not description_path.exists():
            continue
        item = video_by_id.get(source_video_id, {})
        description = description_path.read_text(encoding="utf-8", errors="replace")
        drive_urls = [
            clean_url(url)
            for url in URL_RE.findall(description)
            if (urlparse(clean_url(url)).hostname or "").lower()
            in {"drive.google.com", "docs.google.com"}
        ]
        for link_index, url in enumerate(dict.fromkeys(drive_urls), start=1):
            rows.append(
                {
                    "mqa_number": number,
                    "video_id": source_video_id,
                    "video_title": item.get("title", ""),
                    "video_url": item.get(
                        "webpage_url",
                        f"https://www.youtube.com/watch?v={source_video_id}",
                    ),
                    "upload_date": item.get("upload_date", ""),
                    "link_index": link_index,
                    "source_url": url,
                    "source_host": urlparse(url).hostname or "",
                    "context": (
                        f"Material link followed from redirect target "
                        f"https://www.youtube.com/watch?v={target_id}"
                    ),
                    "status": "pending",
                    "local_path": "",
                    "sha256": "",
                    "error": "",
                }
            )

    # Manifest regeneration must not discard completed download checkpoints.
    existing_by_url: dict[str, dict[str, str]] = {}
    if args.output.exists():
        with args.output.open(encoding="utf-8", newline="") as handle:
            for existing in csv.DictReader(handle):
                if existing.get("source_url"):
                    existing_by_url[existing["source_url"]] = existing
    for row in rows:
        existing = existing_by_url.get(str(row["source_url"]))
        if not existing:
            continue
        for field in ("status", "local_path", "sha256", "error"):
            row[field] = existing.get(field, str(row[field]))

    rows.sort(key=lambda row: (int(row["mqa_number"]), int(row["link_index"])))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "mqa_number",
        "video_id",
        "video_title",
        "video_url",
        "upload_date",
        "link_index",
        "source_url",
        "source_host",
        "context",
        "status",
        "local_path",
        "sha256",
        "error",
    ]
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} material links from {len(list(args.metadata_dir.glob('*.description')))} descriptions to {args.output}")


if __name__ == "__main__":
    main()
