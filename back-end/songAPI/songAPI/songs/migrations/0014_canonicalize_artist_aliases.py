import unicodedata
from collections import defaultdict

from django.db import migrations

from songAPI.songs.artist_names import canonicalize_artist_text


def normalize_search_text(value):
    normalized = unicodedata.normalize('NFD', value or '')
    characters = []
    for character in normalized:
        if unicodedata.category(character) == 'Mn':
            continue
        characters.append(character.casefold() if character.isalnum() else ' ')
    return ' '.join(''.join(characters).split())


def canonicalize_existing_artists(apps, schema_editor):
    Song = apps.get_model('songs', 'Song')
    Artist = apps.get_model('songs', 'Artist')
    SongMetadataOverride = apps.get_model('songs', 'SongMetadataOverride')

    songs = list(Song.objects.select_related('book').order_by('id'))
    groups = defaultdict(list)
    canonical_text_by_id = {}
    for song in songs:
        canonical_text = canonicalize_artist_text(song.artist_text)
        canonical_text_by_id[song.pk] = canonical_text
        groups[(song.name, canonical_text)].append(song)

    for (_title, canonical_text), group in groups.items():
        if not any(song.artist_text != canonical_text for song in group):
            continue

        ordered_group = sorted(
            group,
            key=lambda song: (
                song.artist_text != canonical_text,
                song.version,
                song.pk,
            ),
        )
        for song in ordered_group:
            Song.objects.filter(pk=song.pk).update(version=1_000_000 + song.pk)

        artists = []
        for artist_name in canonical_text.split(','):
            artist_name = artist_name.strip()
            if artist_name:
                artist, _created = Artist.objects.get_or_create(name=artist_name)
                artists.append(artist)

        for version, song in enumerate(ordered_group, start=1):
            book_title = song.book.title if song.book_id else ''
            song.artist_text = canonical_text
            song.version = version
            song.search_text = normalize_search_text(
                f'{song.name} {canonical_text} {book_title}'
            )
            song.save(update_fields=['artist_text', 'version', 'search_text'])
            song.artist.set(artists)
            SongMetadataOverride.objects.filter(song_id=song.pk).update(
                artist_text=canonical_text,
                version=version,
            )

    for override in SongMetadataOverride.objects.all():
        canonical_text = canonicalize_artist_text(override.artist_text)
        if canonical_text != override.artist_text:
            override.artist_text = canonical_text
            override.save(update_fields=['artist_text'])

    for artist in Artist.objects.all():
        if not artist.song_set.exists():
            artist.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('songs', '0013_update_featured_book_covers'),
    ]

    operations = [
        migrations.RunPython(canonicalize_existing_artists, migrations.RunPython.noop),
    ]
