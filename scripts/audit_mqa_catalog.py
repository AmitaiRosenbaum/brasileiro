#!/usr/bin/env python3
"""Compare MQA episode titles with a production catalog JSON stream."""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VIDEO_LEDGER = ROOT / "data" / "mqa" / "metadata" / "videos.jsonl"
SPECIAL_VIDEO_NUMBERS = {"-9ResEO-hI4": 2, "maOt_QhK0YU": 3}
SPECIAL_TITLES = {183: "A Menina Dança"}
SPECIAL_ARTISTS = {183: "Moraes Moreira, Luiz Galvão"}
ARTIST_ALIASES = {
    "tom jobim": "Antônio Carlos Jobim",
    "vinicius": "Vinícius de Moraes",
    "v de moraes": "Vinícius de Moraes",
    "baden": "Baden Powell",
    "b powell": "Baden Powell",
    "j bosco": "João Bosco",
    "a blanc": "Aldir Blanc",
    "pc pinheiro": "Paulo César Pinheiro",
    "p c pinheiro": "Paulo César Pinheiro",
    "f brant": "Fernando Brant",
    "m nascimento": "Milton Nascimento",
    "r bastos": "Ronaldo Bastos",
    "c veloso": "Caetano Veloso",
    "g gil": "Gilberto Gil",
    "d caymmi": "Dorival Caymmi",
    "l gonzaga": "Luiz Gonzaga",
    "gonzagao": "Luiz Gonzaga",
    "h teixeira": "Humberto Teixeira",
    "e carlos": "Erasmo Carlos",
    "r carlos": "Roberto Carlos",
}


def normalized(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain.casefold()).split())


def read_json_stream(path: Path) -> list[dict[str, object]]:
    content = path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder()
    offset = 0
    items: list[dict[str, object]] = []
    while offset < len(content):
        while offset < len(content) and content[offset].isspace():
            offset += 1
        if offset >= len(content):
            break
        try:
            item, offset = decoder.raw_decode(content, offset)
        except json.JSONDecodeError:
            newline = content.find("\n", offset)
            if newline < 0:
                break
            offset = newline + 1
            continue
        items.append(item)
    return items


def episode_number(item: dict[str, object]) -> int | None:
    video_id = str(item.get("id", ""))
    if video_id in SPECIAL_VIDEO_NUMBERS:
        return SPECIAL_VIDEO_NUMBERS[video_id]
    match = re.search(r"\bMQA\s*#\s*(\d+)\b", str(item.get("title", "")), re.I)
    return int(match.group(1)) if match else None


def episode_title(number: int, youtube_title: str) -> str:
    if number in SPECIAL_TITLES:
        return SPECIAL_TITLES[number]
    rest = re.sub(r"^.*?MQA\s*#\s*\d+\s*-\s*", "", youtube_title, flags=re.I)
    rest = re.sub(
        r"^(?:como\s+tocar(?:\s+no\s+viol[aã]o|\s+o\s+viol[aã]o\s+de)?\s*)",
        "",
        rest,
        flags=re.I,
    )
    markers = [
        r",\s+d[aeo]s?\s+",
        r"\.\s+de\s+",
        r",\s+adapta[cç][aã]o\s+",
        r"\s+\([^()]*(?:Cazuza|Palmeira|Gilberto)[^()]*\)\s+p/",
    ]
    cut = len(rest)
    for marker in markers:
        match = re.search(marker, rest, flags=re.I)
        if match:
            cut = min(cut, match.start())
    title = rest[:cut].strip(" .,-")
    return re.sub(r"\s+", " ", title)


def episode_artist(number: int, youtube_title: str) -> str:
    if number in SPECIAL_ARTISTS:
        return SPECIAL_ARTISTS[number]
    if number == 4:
        match = re.search(r"\(([^()]*(?:Cazuza|Palmeira|Gilberto)[^()]*)\)", youtube_title)
        return match.group(1) if match else ""
    markers = list(re.finditer(r"[,\.]\s+d(?:e|a|o|os|as)\s+", youtube_title, re.I))
    if not markers:
        return ""
    raw = youtube_title[markers[0].end():]
    raw = re.split(
        r"(?:,\s*(?:ver\.?|vers[aã]o(?:\s+de)?|v\.)|\s+(?:na\s+vers[aã]o|por\s+Beto|p/?\s*Beto))(?=\s|$)",
        raw,
        maxsplit=1,
        flags=re.I,
    )[0]
    raw = re.sub(r"\s*\(YouTube\).*$", "", raw, flags=re.I)
    return re.sub(r"\s+", " ", raw).strip(" .,-")


def artist_parts(value: str) -> list[str]:
    parts = re.split(r"\s*(?:,|/|\s+e\s+)\s*", value, flags=re.I)
    result = []
    for part in parts:
        cleaned = part.strip()
        if not cleaned:
            continue
        result.append(ARTIST_ALIASES.get(normalized(cleaned), cleaned))
    return result


def load_mqa_titles() -> dict[int, dict[str, str]]:
    episodes: dict[int, dict[str, str]] = {}
    for item in read_json_stream(VIDEO_LEDGER):
        number = episode_number(item)
        if number is None:
            continue
        youtube_title = str(item.get("title", ""))
        episodes[number] = {
            "video_id": str(item.get("id", "")),
            "youtube_title": youtube_title,
            "title": episode_title(number, youtube_title),
            "artist": episode_artist(number, youtube_title),
        }
    return episodes


def main() -> None:
    raw = sys.stdin.read()
    start = raw.find("[")
    if start < 0:
        raise SystemExit("Production JSON array was not found on stdin")
    production = json.loads(raw[start:])
    episodes = load_mqa_titles()
    if set(episodes) != set(range(1, 346)):
        missing = sorted(set(range(1, 346)) - set(episodes))
        raise SystemExit(f"MQA title ledger is incomplete; missing={missing}")

    production_by_title: defaultdict[str, list[dict[str, object]]] = defaultdict(list)
    for song in production:
        production_by_title[normalized(str(song["name"]))].append(song)

    unmatched: list[tuple[int, str, str]] = []
    unique_group_matches: list[tuple[int, str, str, int]] = []
    title_only_mismatches: list[tuple[int, str, str, str]] = []
    ambiguous: list[tuple[int, str, dict[tuple[str, str], list[int]]]] = []
    for number, episode in sorted(episodes.items()):
        matches = production_by_title.get(normalized(episode["title"]), [])
        groups: defaultdict[tuple[str, str], list[int]] = defaultdict(list)
        for song in matches:
            groups[(str(song["name"]), str(song["artist_text"]))].append(
                int(song["version"])
            )
        if not groups:
            unmatched.append((number, episode["title"], episode["artist"]))
        elif len(groups) == 1:
            (title, artist), versions = next(iter(groups.items()))
            source_artists = {normalized(name) for name in artist_parts(episode["artist"])}
            production_artists = {normalized(name) for name in artist_parts(artist)}
            if source_artists & production_artists:
                unique_group_matches.append((number, title, artist, max(versions)))
            else:
                title_only_mismatches.append(
                    (number, episode["title"], episode["artist"], artist)
                )
        else:
            ambiguous.append((number, episode["title"], dict(groups)))

    print(f"MQA episodes: {len(episodes)}")
    print(f"Production songs: {len(production)}")
    print(f"Unique production title/artist group matches: {len(unique_group_matches)}")
    print(f"Single-title matches with artist mismatch: {len(title_only_mismatches)}")
    print(f"Ambiguous same-title production matches: {len(ambiguous)}")
    print(f"No normalized-title match: {len(unmatched)}")
    print("\nAMBIGUOUS MATCHES")
    for number, title, groups in ambiguous:
        print(f"MQA #{number}: {title}")
        for (prod_title, artist), versions in sorted(groups.items()):
            print(f"  {prod_title} — {artist} — versions {sorted(versions)}")
    print("\nSINGLE-TITLE ARTIST MISMATCHES")
    for number, title, source_artist, production_artist in title_only_mismatches:
        print(
            f"MQA #{number}: {title} — source={source_artist!r} — "
            f"production={production_artist!r}"
        )
    print("\nUNMATCHED TITLES")
    for number, title, artist in unmatched:
        print(f"MQA #{number}: {title} — {artist}")
    print("\nHIGH-CONFIDENCE FUZZY TITLE CANDIDATES")
    production_titles = {
        str(song["name"])
        for song in production
    }
    for number, title, artist in unmatched:
        source = normalized(title)
        candidates = sorted(
            (
                SequenceMatcher(None, source, normalized(candidate)).ratio(),
                candidate,
            )
            for candidate in production_titles
        )
        ratio, candidate = candidates[-1]
        if ratio >= 0.86:
            print(
                f"MQA #{number}: {title!r} -> {candidate!r} "
                f"({ratio:.3f}) — {artist}"
            )
    print("\nARTIST-OVERLAP FUZZY TITLE CANDIDATES")
    for number, title, artist in unmatched:
        source_artists = {normalized(name) for name in artist_parts(artist)}
        candidates = []
        for song in production:
            production_artists = {
                normalized(name)
                for name in artist_parts(str(song["artist_text"]))
            }
            if not source_artists.intersection(production_artists):
                continue
            ratio = SequenceMatcher(
                None,
                normalized(title),
                normalized(str(song["name"])),
            ).ratio()
            if ratio >= 0.65:
                candidates.append(
                    (ratio, str(song["name"]), str(song["artist_text"]))
                )
        for ratio, candidate, production_artist in sorted(set(candidates), reverse=True)[:3]:
            print(
                f"MQA #{number}: {title!r} -> {candidate!r} ({ratio:.3f}) "
                f"source={artist!r} production={production_artist!r}"
            )


if __name__ == "__main__":
    main()
