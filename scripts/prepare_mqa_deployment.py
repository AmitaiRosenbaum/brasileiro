#!/usr/bin/env python3
"""Build a production-reconciled, one-PDF-per-episode MQA deployment batch."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from audit_mqa_catalog import (
    ARTIST_ALIASES,
    episode_artist,
    episode_number,
    episode_title,
    normalized,
    read_json_stream,
)


ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "mqa"
BOOK_TITLE = "Beto Chedid"

# These are source-title variants confirmed against production by title,
# composer credit, and the live version groups.
PRODUCTION_TITLE_BY_NUMBER = {
    4: "Preciso dizer que te amo",
    14: "Draão",
    37: "Super-Homem - A Canção",
    46: "Saudade da Bahia",
    91: "O Samba da Minha Terra",
    149: "O Cio da Terra",
    259: "Na Baixa do Sapateiro",
    305: "A tonga da mironga do kabuleté",
}
PRODUCTION_ARTIST_BY_NUMBER = {
    4: "Bebel Gilberto, Cazuza, Dé",
    5: "Antônio Carlos Jobim",
    14: "Gilberto Gil",
    37: "Gilberto Gil",
    46: "Dorival Caymmi",
    91: "Dorival Caymmi",
    107: "Jorge Ben Jor",
    149: "Chico Buarque, Milton Nascimento",
    197: "Luiz Gonzaga, Zé Dantas",
    234: "Antônio Carlos Jobim, Newton Mendonça",
    259: "Ary Barroso",
    305: "Toquinho, Vinícius de Moraes",
    309: "Antônio Adolfo, Tibério Gaspar",
    312: "Chico Buarque, Ruy Guerra",
    325: "Danilo Caymmi, Edmundo Souto, Paulinho Tapajós",
    338: "Caetano Veloso, Gilberto Gil",
}
SOURCE_TITLE_OVERRIDES = {
    25: "Quantas Voltas Dá Meu Mundo",
    74: "Estrela, Estrela",
    100: "Avôhai",
    117: "O Xote das Meninas",
    122: "Volver a los Diecisiete",
    123: "O Dever de Fazer Propaganda Deste Conhecimento",
    146: "Primavera",
    281: "O Que Foi Feito Deverá",
}
SOURCE_ARTIST_OVERRIDES = {
    1: "Luiz Galvão, Moraes Moreira",
    19: "Luiz Galvão, Moraes Moreira",
    21: "Luiz Coronel, Marco Aurélio Vasconcellos",
    42: "Luiz Galvão, Moraes Moreira",
    56: "Gerson Conrad, Vinícius de Moraes",
    62: "Baden Powell, Vinícius de Moraes",
    66: "Herivelto Martins, Roberto Roberti",
    76: "Álvaro RosaCosta, Giba Giba, Wanderley Falkenberg",
    102: "Joel Marques",
    106: "Ataulfo Alves, Matilde Alves, Paulo Gesta",
    117: "Luiz Gonzaga, Zé Dantas",
    123: "Robson Jorge",
    133: "Luiz Galvão, Moraes Moreira",
    146: "Cassiano, Sílvio Rochael",
    154: "Ernesto Pires, João do Vale, Silveira Júnior",
    156: "Aloísio Silva, Edson Conceição",
    161: "Péricles Cavalcanti",
    170: "Augusto Calheiros, Jararaca, Zé do Bambo",
    179: "Antônio Augusto Ferreira, Ewerton Ferreira",
    181: "Zé Flávio",
    183: "Luiz Galvão, Moraes Moreira",
    189: "Luiz Galvão, Moraes Moreira",
    192: "Luiz Galvão, Moraes Moreira",
    206: "Arnaldo Antunes, Arto Lindsay, Marisa Monte",
    207: "J.S. Bach, Vinícius de Moraes",
    210: "Alice Ruiz, Arnaldo Antunes, João Carvalho, Paulo Tatit",
    211: "Almira Castilho, Gordurinha",
    213: "Luiz Galvão, Moraes Moreira",
    237: "Luiz Galvão, Moraes Moreira",
    265: "Artur Ribeiro, Ferrer Trindade, Max",
    267: "Olinda de Ferri, Rita Lee",
    268: (
        "Ângelo Vitor Simplício da Silva, Gabriel de Moura Passos, "
        "Jorge Leandro Pereira da Silva, Jorge Mário da Silva"
    ),
    277: "Manuca Almeida, Raimundinho do Acordeon, Targino Gondim",
    278: "Tó Brandileone, Vinícius Calderoni",
    281: "Fernando Brant, Márcio Borges, Milton Nascimento",
    282: "Zé Flávio",
    283: "Francisco Alves, Francisco Scherer, Humberto Zanatta",
    293: "Lô Borges, Nando Reis, Samuel Rosa",
    299: "Dadinho, Mateus",
    307: "Dani Black, João Mosello, Lucas Nage, Tó Brandileone, Vitor Kley",
    310: "Dorival Caymmi",
    317: "Meredith Willson, Ronaldo Bastos",
    328: "General Johnson, Ron Dunbar",
}
DISPLAY_ARTIST_ALIASES = {
    **ARTIST_ALIASES,
    "jorge ben": "Jorge Ben Jor",
    "jorge benjor": "Jorge Ben Jor",
    "caetano": "Caetano Veloso",
    "gil": "Gilberto Gil",
    "moraes": "Moraes Moreira",
    "galvao": "Luiz Galvão",
    "marcio": "Márcio Borges",
    "marcio borges": "Márcio Borges",
    "lo borges": "Lô Borges",
    "a adolfo": "Antônio Adolfo",
    "t gaspar": "Tibério Gaspar",
    "d caymmi": "Dorival Caymmi",
    "p tapajos": "Paulinho Tapajós",
    "e souto": "Edmundo Souto",
    "t jobim": "Antônio Carlos Jobim",
    "n mendonca": "Newton Mendonça",
    "h bello de carvalho": "Hermínio Bello de Carvalho",
    "w batista": "Wilson Batista",
    "j castro": "Jorge de Castro",
    "c buarque": "Chico Buarque",
    "s bardotti": "Sergio Bardotti",
    "l bacalov": "Luis Bacalov",
    "m vinicius": "Marcus Vinícius",
    "a calcanhotto": "Adriana Calcanhotto",
    "a cicero": "Antônio Cícero",
    "v moraes": "Vinícius de Moraes",
    "f pessoa": "Fernando Pessoa",
    "j ricardo": "João Ricardo",
    "r seixas": "Raul Seixas",
    "c fonseca": "Celso Fonseca",
    "g conrad": "Gerson Conrad",
    "p mendonca": "Paulo Mendonça",
}


def slug(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_value = "".join(
        character for character in decomposed
        if not unicodedata.combining(character)
    ).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.casefold()).strip("-")


def split_artists(value: str) -> list[str]:
    value = re.split(
        r"(?:,\s*(?:ver\.?|vers[aã]o(?:\s+de)?|v\.)|\s+(?:na\s+vers[aã]o|por\s+Beto|p/?\s*Beto))(?=\s|$)",
        value,
        maxsplit=1,
        flags=re.I,
    )[0]
    parts = re.split(r"\s*(?:,|/|\s+e\s+)\s*", value, flags=re.I)
    return [part.strip(" .,-()") for part in parts if part.strip(" .,-()")]


def canonical_source_artist(value: str, production_names: dict[str, str]) -> str:
    names = []
    seen = set()
    for name in split_artists(value):
        identity = normalized(name)
        display = DISPLAY_ARTIST_ALIASES.get(identity)
        if display is None:
            display = production_names.get(identity, name)
        display_identity = normalized(display)
        if display_identity in seen:
            continue
        seen.add(display_identity)
        names.append(display)
    return ", ".join(sorted(names, key=normalized))


def load_production() -> list[dict[str, object]]:
    raw = sys.stdin.read()
    start = raw.find("[")
    if start < 0:
        raise SystemExit("Production JSON array was not found on stdin")
    return json.loads(raw[start:])


def load_episodes() -> dict[int, dict[str, str]]:
    episodes = {}
    for item in read_json_stream(DATA_ROOT / "metadata" / "videos.jsonl"):
        number = episode_number(item)
        if number is None:
            continue
        youtube_title = str(item.get("title", ""))
        episodes[number] = {
            "video_id": str(item.get("id", "")),
            "youtube_title": youtube_title,
            "source_title": SOURCE_TITLE_OVERRIDES.get(
                number, episode_title(number, youtube_title)
            ),
            "source_artist": SOURCE_ARTIST_OVERRIDES.get(
                number, episode_artist(number, youtube_title)
            ),
        }
    if set(episodes) != set(range(1, 346)):
        raise SystemExit(
            f"Expected MQA #1-#345, got {sorted(episodes)}"
        )
    return episodes


def merge_episode_pdf(
    number: int,
    video_id: str,
    output: Path,
    docx_pdf: Path,
) -> tuple[int, list[str]]:
    directory = DATA_ROOT / "materials" / f"{number:03d}-{video_id}"
    sources = sorted(
        directory.glob("*.pdf"),
        key=lambda path: ("cifra" not in path.name.casefold(), path.name.casefold()),
    )
    if number == 82:
        sources = [docx_pdf]
    if not sources:
        raise RuntimeError(f"MQA #{number} has no PDF source")
    writer = PdfWriter()
    page_count = 0
    for source in sources:
        reader = PdfReader(source)
        for page in reader.pages:
            writer.add_page(page)
            page_count += 1
    with output.open("wb") as handle:
        writer.write(handle)
    return page_count, [str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path) for path in sources]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--docx-pdf", type=Path, required=True)
    args = parser.parse_args()
    production = load_production()
    episodes = load_episodes()
    output_dir = args.output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise SystemExit(
            f"Refusing to stage into non-empty output directory: {output_dir}"
        )
    output_dir.mkdir(parents=True, exist_ok=True)

    production_names = {}
    production_by_title: defaultdict[str, list[dict[str, object]]] = defaultdict(list)
    for song in production:
        production_by_title[normalized(str(song["name"]))].append(song)
        for name in str(song["artist_text"]).split(","):
            cleaned = name.strip()
            if cleaned:
                production_names[normalized(cleaned)] = cleaned

    review_rows = []
    manifest_rows = []
    matched_count = 0
    used_identity_versions: defaultdict[tuple[str, str], set[int]] = defaultdict(set)
    for song in production:
        used_identity_versions[(normalized(str(song["name"])), normalized(str(song["artist_text"])))].add(int(song["version"]))

    for number, episode in sorted(episodes.items()):
        source_title = episode["source_title"]
        source_artist = canonical_source_artist(
            episode["source_artist"], production_names
        )
        lookup_title = PRODUCTION_TITLE_BY_NUMBER.get(number, source_title)
        candidates = production_by_title.get(normalized(lookup_title), [])
        groups: defaultdict[tuple[str, str], list[int]] = defaultdict(list)
        for candidate in candidates:
            groups[(str(candidate["name"]), str(candidate["artist_text"]))].append(
                int(candidate["version"])
            )

        target_artist = PRODUCTION_ARTIST_BY_NUMBER.get(number)
        selected = None
        if target_artist:
            for (title, artist), versions in groups.items():
                if normalized(artist) == normalized(target_artist):
                    selected = (title, artist, max(versions))
                    break
        if selected is None:
            source_names = {normalized(name) for name in split_artists(source_artist)}
            plausible = []
            for (title, artist), versions in groups.items():
                production_artist_names = {
                    normalized(name) for name in split_artists(artist)
                }
                if source_names.intersection(production_artist_names):
                    plausible.append((title, artist, max(versions)))
            if len(plausible) == 1:
                selected = plausible[0]

        if selected:
            title, artist, previous_version = selected
            version = previous_version + 1
            match_type = "existing_version"
            matched_count += 1
        else:
            title, artist = source_title, source_artist
            identity = (normalized(title), normalized(artist))
            version = max(used_identity_versions[identity], default=0) + 1
            previous_version = max(used_identity_versions[identity], default=0)
            match_type = "new_song"
        identity = (normalized(title), normalized(artist))
        while version in used_identity_versions[identity]:
            version += 1
        used_identity_versions[identity].add(version)

        song_key = f"{slug(title)}__{slug(artist)}"
        final_file = f"{song_key}__v{version:02d}.pdf"
        page_count, source_files = merge_episode_pdf(
            number,
            episode["video_id"],
            output_dir / final_file,
            args.docx_pdf.resolve(),
        )
        manifest_rows.append(
            {
                "index": number - 1,
                "source_file": f"MQA/{number:03d}-{episode['video_id']}",
                "final_file": final_file,
                "title": title,
                "artist": artist,
                "book_title": BOOK_TITLE,
                "book_song_index": number,
                "version": version,
                "song_key": song_key,
                "title_slug": slug(title),
                "artist_slug": slug(artist),
            }
        )
        review_rows.append(
            {
                "mqa_number": number,
                "video_id": episode["video_id"],
                "source_title": source_title,
                "source_artist": episode["source_artist"],
                "final_title": title,
                "final_artist": artist,
                "match_type": match_type,
                "previous_max_version": previous_version,
                "new_version": version,
                "page_count": page_count,
                "source_files": " | ".join(source_files),
                "final_file": final_file,
            }
        )

    if matched_count != 120:
        raise RuntimeError(
            f"Expected 120 production version matches, found {matched_count}. "
            "Review aliases before deployment."
        )
    manifest_fields = list(manifest_rows[0])
    with (output_dir / "manifest.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=manifest_fields)
        writer.writeheader()
        writer.writerows(manifest_rows)
    review_fields = list(review_rows[0])
    with (output_dir / "review.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=review_fields)
        writer.writeheader()
        writer.writerows(review_rows)
    print(f"Prepared {len(manifest_rows)} PDFs in {output_dir}")
    print(f"Existing song versions: {matched_count}")
    print(f"New song identities: {len(manifest_rows) - matched_count}")


if __name__ == "__main__":
    main()
