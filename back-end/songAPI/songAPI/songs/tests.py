from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.test.utils import override_settings
from rest_framework.test import APIClient
from io import BytesIO
from tempfile import NamedTemporaryFile
from unittest.mock import MagicMock, patch

import json

from songAPI.authorization.models import RecentlyOpenedSong
from songAPI.songs.models import Artist, Book, Song, SongMetadataOverride
from songAPI.songs.artist_names import canonicalize_artist_text
from songAPI.songs.views import serialize_book, serialize_song_group
from songAPI.songs.management.commands.apply_reviewed_catalogue_corrections import (
    song_identity,
)
from songAPI.songs.management.commands.normalize_song_catalog import split_artist_text


class SongsAuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='song-tester',
            password='super-secret-password',
        )

    def test_song_list_requires_authentication(self):
        response = self.client.get('/songs/')

        self.assertEqual(response.status_code, 403)

    def test_catalogue_identity_ignores_title_case_accents_and_artist_order(self):
        self.assertEqual(
            song_identity('A Rã', 'Caetano Veloso, João Donato'),
            song_identity('a ra', 'João Donato, Caetano Veloso'),
        )

    def test_catalogue_identity_ignores_optional_leading_portuguese_article(self):
        self.assertEqual(
            song_identity(
                'O Amor em Paz',
                'Antônio Carlos Jobim, Vinícius de Moraes',
            ),
            song_identity(
                'Amor em Paz',
                'Vinícius de Moraes, Antônio Carlos Jobim',
            ),
        )

    def test_artist_aliases_are_canonicalized_and_sorted(self):
        self.assertEqual(
            canonicalize_artist_text('Newton Mendonça, Tom Jobim'),
            'Antônio Carlos Jobim, Newton Mendonça',
        )
        self.assertEqual(
            canonicalize_artist_text(
                'Vinicius de Moraes, Antonio Carlos Jobim, Tom Jobim'
            ),
            'Antônio Carlos Jobim, Vinícius de Moraes',
        )

    def test_artist_parser_preserves_compound_name_containing_e(self):
        self.assertEqual(
            split_artist_text('Carlos Lyra, Nelson Lins e Barros'),
            ['Carlos Lyra', 'Nelson Lins e Barros'],
        )

    def test_song_url_requires_authentication(self):
        response = self.client.get('/songs/getSongUrl', {'key': 'example.pdf'})

        self.assertEqual(response.status_code, 403)

    @patch('songAPI.songs.views.build_b2_client')
    def test_song_urls_are_generated_in_one_request(self, mock_build_client):
        self.client.force_authenticate(user=self.user)
        songs = [
            Song.objects.create(
                name='Wave',
                version=version,
                artist_text='Tom Jobim',
                file=f'wave-{version}.pdf',
                storage_key=f'scores/wave-{version}.pdf',
            )
            for version in [1, 2]
        ]
        client = mock_build_client.return_value
        client.generate_presigned_url.side_effect = [
            'https://files.example/wave-1',
            'https://files.example/wave-2',
        ]

        response = self.client.get(
            '/songs/getSongUrl',
            {'ids': ','.join(str(song.id) for song in songs)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data['urls'],
            {
                songs[0].id: 'https://files.example/wave-1',
                songs[1].id: 'https://files.example/wave-2',
            },
        )
        mock_build_client.assert_called_once_with()
        self.assertEqual(client.generate_presigned_url.call_count, 2)

    def test_authenticated_user_can_list_songs(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.get('/songs/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 0)

    @override_settings(PUBLIC_API_BASE_URL='https://api.example.com')
    def test_books_use_stable_static_urls_for_optimized_covers(self):
        self.client.force_authenticate(user=self.user)
        book = Book.objects.create(
            title='Instant Cover',
            cover_image='book-covers/optimized/instant-cover-v1.webp',
        )

        response = self.client.get('/songs/books/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data[0]['cover_image'],
            'https://api.example.com/static/book-covers/instant-cover-v1.webp',
        )
        self.assertEqual(
            serialize_book(book)['cover_image'],
            'https://api.example.com/static/book-covers/instant-cover-v1.webp',
        )

    def test_authenticated_user_can_get_all_song_metadata_with_ids(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='tom jobim')
        book = Book.objects.create(title='Bossa Nova I')
        song = Song.objects.create(
            name='wave',
            version=1,
            artist_text='tom jobim',
            file='brasileiro-songs/wave__tom-jobim__v01.pdf',
            storage_key='brasileiro-songs/wave__tom-jobim__v01.pdf',
            book=book,
            book_song_index=12,
        )
        song.artist.add(artist)

        with patch('songAPI.songs.views.boto3.resource') as mock_b2_resource:
            response = self.client.get('/songs/getAllSongs')

        mock_b2_resource.assert_not_called()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']), 1)
        self.assertEqual(response.data['data'][0]['title'], 'wave')
        self.assertEqual(response.data['data'][0]['artists'], ['tom jobim'])
        self.assertEqual(response.data['data'][0]['versions'][0]['version'], 1)
        self.assertEqual(response.data['data'][0]['versions'][0]['book_title'], 'Bossa Nova I')
        self.assertEqual(response.data['data'][0]['versions'][0]['book_song_index'], 12)
        self.assertEqual(Song.objects.count(), 1)

    @patch('songAPI.songs.views.build_b2_client')
    def test_song_detail_can_include_all_version_urls(self, mock_build_client):
        self.client.force_authenticate(user=self.user)
        songs = [
            Song.objects.create(
                name='Wave',
                version=version,
                artist_text='Tom Jobim',
                file=f'wave-{version}.pdf',
            )
            for version in [1, 2]
        ]
        client = mock_build_client.return_value
        client.generate_presigned_url.side_effect = [
            'https://files.example/wave-1',
            'https://files.example/wave-2',
        ]

        response = self.client.get(
            '/songs/getAllSongs',
            {'id': songs[0].id, 'include_urls': 'true'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data['urls'],
            {
                songs[0].id: 'https://files.example/wave-1',
                songs[1].id: 'https://files.example/wave-2',
            },
        )
        mock_build_client.assert_called_once_with()

    def test_recently_opened_songs_are_ordered_and_scoped_to_user(self):
        other_user = User.objects.create_user(username='other-song-tester')
        artist = Artist.objects.create(name='Tom Jobim')
        wave = Song.objects.create(
            name='Wave',
            version=1,
            artist_text='Tom Jobim',
            file='wave.pdf',
        )
        triste = Song.objects.create(
            name='Triste',
            version=1,
            artist_text='Tom Jobim',
            file='triste.pdf',
        )
        wave.artist.add(artist)
        triste.artist.add(artist)
        self.client.force_authenticate(user=self.user)
        self.client.post(f'/songs/{wave.id}/opened', {}, format='json')
        self.client.post(f'/songs/{triste.id}/opened', {}, format='json')

        response = self.client.get('/songs/recent/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [song['title'] for song in response.data['data']],
            ['Triste', 'Wave'],
        )

        self.client.force_authenticate(user=other_user)
        other_response = self.client.get('/songs/recent/')
        self.assertEqual(other_response.data['data'], [])

    def test_recently_opened_songs_deduplicate_versions_and_keep_eight_groups(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Tom Jobim')
        duplicate_versions = []
        for version in [1, 2, 3]:
            song = Song.objects.create(
                name='Amor em Paz',
                version=version,
                artist_text='Tom Jobim',
                file=f'amor-em-paz-{version}.pdf',
            )
            song.artist.add(artist)
            duplicate_versions.append(song)
            RecentlyOpenedSong.objects.create(user=self.user, song=song)

        for index in range(7):
            song = Song.objects.create(
                name=f'Song {index}',
                version=1,
                artist_text='Tom Jobim',
                file=f'song-{index}.pdf',
            )
            song.artist.add(artist)
            RecentlyOpenedSong.objects.create(user=self.user, song=song)

        response = self.client.get('/songs/recent/')

        self.assertEqual(response.status_code, 200)
        titles = [song['title'] for song in response.data['data']]
        self.assertEqual(len(titles), 8)
        self.assertEqual(titles.count('Amor em Paz'), 1)

        self.client.post(
            f'/songs/{duplicate_versions[-1].id}/opened',
            {},
            format='json',
        )
        remaining_duplicate_entries = RecentlyOpenedSong.objects.filter(
            user=self.user,
            song__name='Amor em Paz',
            song__artist_text='Tom Jobim',
        )
        self.assertEqual(remaining_duplicate_entries.count(), 1)
        self.assertEqual(
            remaining_duplicate_entries.get().song_id,
            duplicate_versions[0].id,
        )

    def test_get_artist_songs_returns_only_that_artists_grouped_songs(self):
        self.client.force_authenticate(user=self.user)
        jobim = Artist.objects.create(name='Antônio Carlos Jobim')
        vinicius = Artist.objects.create(name='Vinícius de Moraes')
        for version in [1, 2]:
            song = Song.objects.create(
                name='Triste',
                version=version,
                artist_text='Antônio Carlos Jobim',
                file=f'triste-{version}.pdf',
            )
            song.artist.add(jobim)
        song = Song.objects.create(
            name='A Casa',
            version=1,
            artist_text='Vinícius de Moraes',
            file='a-casa.pdf',
        )
        song.artist.add(vinicius)

        response = self.client.get(
            '/songs/artists/by-name/songs',
            {'name': 'Antônio Carlos Jobim'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['artist']['name'], 'Antônio Carlos Jobim')
        self.assertEqual(len(response.data['data']), 1)
        self.assertEqual(response.data['data'][0]['title'], 'Triste')
        self.assertEqual(len(response.data['data'][0]['versions']), 2)

    def test_get_artist_songs_requires_a_valid_name(self):
        self.client.force_authenticate(user=self.user)

        missing_name_response = self.client.get('/songs/artists/by-name/songs')
        unknown_response = self.client.get(
            '/songs/artists/by-name/songs',
            {'name': 'Unknown Artist'},
        )

        self.assertEqual(missing_name_response.status_code, 400)
        self.assertEqual(unknown_response.status_code, 404)

    def test_opening_another_version_moves_one_song_group_to_the_front(self):
        artist = Artist.objects.create(name='Tom Jobim')
        wave_versions = []
        for version in [1, 2]:
            song = Song.objects.create(
                name='Wave',
                version=version,
                artist_text='Tom Jobim',
                file=f'wave-{version}.pdf',
            )
            song.artist.add(artist)
            wave_versions.append(song)
        self.client.force_authenticate(user=self.user)

        self.client.post(f'/songs/{wave_versions[1].id}/opened', {}, format='json')
        self.client.post(f'/songs/{wave_versions[0].id}/opened', {}, format='json')
        response = self.client.get('/songs/recent/')

        self.assertEqual(len(response.data['data']), 1)
        self.assertEqual(
            [version['id'] for version in response.data['data'][0]['versions']],
            [wave_versions[0].id, wave_versions[1].id],
        )

    def test_get_all_songs_groups_distinct_versions_for_duplicate_titles(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='tom jobim')
        for version in [1, 2]:
            song = Song.objects.create(
                name='wave',
                version=version,
                artist_text='tom jobim',
                file=f'brasileiro-songs/wave__tom-jobim__v{version:02d}.pdf',
                storage_key=f'brasileiro-songs/wave__tom-jobim__v{version:02d}.pdf',
            )
            song.artist.add(artist)

        response = self.client.get('/songs/getAllSongs')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']), 1)
        self.assertEqual(response.data['data'][0]['title'], 'wave')
        self.assertEqual(
            [version['version'] for version in response.data['data'][0]['versions']],
            [1, 2],
        )

    def test_get_all_songs_keeps_same_title_different_artist_separate(self):
        self.client.force_authenticate(user=self.user)
        for artist_name in ['tom jobim', 'chico buarque']:
            artist = Artist.objects.create(name=artist_name)
            song = Song.objects.create(
                name='sabiá',
                version=1,
                artist_text=artist_name,
                file=f'brasileiro-songs/sabia__{artist_name.replace(" ", "-")}__v01.pdf',
                storage_key=f'brasileiro-songs/sabia__{artist_name.replace(" ", "-")}__v01.pdf',
            )
            song.artist.add(artist)

        response = self.client.get('/songs/getAllSongs')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']), 2)

    def test_get_all_songs_groups_same_artists_with_reordered_text(self):
        self.client.force_authenticate(user=self.user)
        variant_rows = [
            ('Olha Maria', 'Antonio Carlos Jobim, Chico Buarque, Vinicius de Moraes'),
            ('Olha Maria', 'Chico Buarque, Vinicius de Moraes, Antonio Carlos Jobim'),
        ]

        for index, (_title, artist_text) in enumerate(variant_rows, start=1):
            song = Song.objects.create(
                name='Olha Maria',
                version=1,
                artist_text=artist_text,
                file=f'brasileiro-songs/olha-maria-{index}.pdf',
                storage_key=f'brasileiro-songs/olha-maria-{index}.pdf',
            )
            for artist_name in [name.strip() for name in artist_text.split(',')]:
                artist, _created = Artist.objects.get_or_create(name=artist_name)
                song.artist.add(artist)

        response = self.client.get('/songs/getAllSongs')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']), 2)

    def test_get_all_songs_can_paginate_title_results(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='tom jobim')
        for index in range(3):
            song = Song.objects.create(
                name=f'song {index}',
                version=1,
                artist_text='tom jobim',
                file=f'brasileiro-songs/song-{index}.pdf',
                storage_key=f'brasileiro-songs/song-{index}.pdf',
            )
            song.artist.add(artist)

        response = self.client.get('/songs/getAllSongs', {'mode': 'title', 'page': 2, 'page_size': 2})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']), 1)
        self.assertEqual(response.data['pagination']['page'], 2)
        self.assertEqual(response.data['pagination']['total'], 3)
        self.assertEqual(response.data['pagination']['total_pages'], 2)

    def test_get_all_songs_only_serializes_the_requested_title_page(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Tom Jobim')
        for index in range(20):
            song = Song.objects.create(
                name=f'Song {index:02d}',
                version=1,
                artist_text='Tom Jobim',
                file=f'song-{index}.pdf',
            )
            song.artist.add(artist)

        with patch(
            'songAPI.songs.views.serialize_song_group',
            wraps=serialize_song_group,
        ) as serializer:
            response = self.client.get(
                '/songs/getAllSongs',
                {'mode': 'title', 'page': 2, 'page_size': 5},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']), 5)
        self.assertEqual(serializer.call_count, 5)

    def test_get_all_songs_can_paginate_within_title_section(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='tom jobim')
        for title in ['A Felicidade', 'Triste', 'Wave']:
            song = Song.objects.create(
                name=title,
                version=1,
                artist_text='tom jobim',
                file=f'brasileiro-songs/{title}.pdf',
                storage_key=f'brasileiro-songs/{title}.pdf',
            )
            song.artist.add(artist)

        response = self.client.get(
            '/songs/getAllSongs',
            {'mode': 'title', 'section': 'T', 'page': 1, 'page_size': 10},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['pagination']['total'], 1)
        self.assertEqual(response.data['pagination']['sections'], ['A', 'T', 'W'])
        self.assertEqual(response.data['data'][0]['title'], 'Triste')

    @patch('songAPI.songs.views.random.shuffle')
    def test_get_all_songs_can_return_random_page_across_all_titles(self, mock_shuffle):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='tom jobim')
        for title in ['Aquarela', 'Wave', 'Zingaro']:
            song = Song.objects.create(
                name=title,
                version=1,
                artist_text='tom jobim',
                file=f'brasileiro-songs/{title}.pdf',
                storage_key=f'brasileiro-songs/{title}.pdf',
            )
            song.artist.add(artist)

        def reverse_songs(songs):
            songs.reverse()

        mock_shuffle.side_effect = reverse_songs

        response = self.client.get(
            '/songs/getAllSongs',
            {'random': 'true', 'page_size': 2},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['pagination']['total'], 3)
        self.assertEqual(
            [song['title'] for song in response.data['data']],
            ['Zingaro', 'Wave'],
        )
        mock_shuffle.assert_called_once()

    def test_get_all_songs_can_paginate_artist_results(self):
        self.client.force_authenticate(user=self.user)
        antonio = Artist.objects.create(name='Antonio Carlos Jobim')
        chico = Artist.objects.create(name='Chico Buarque')
        song = Song.objects.create(
            name='Olha Maria',
            version=1,
            artist_text='Antonio Carlos Jobim, Chico Buarque',
            file='brasileiro-songs/olha-maria.pdf',
            storage_key='brasileiro-songs/olha-maria.pdf',
        )
        song.artist.add(antonio, chico)

        response = self.client.get('/songs/getAllSongs', {'mode': 'artist', 'page_size': 1})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']), 1)
        self.assertEqual(response.data['pagination']['total'], 2)
        self.assertEqual(response.data['data'][0]['artists'], ['Chico Buarque'])

    def test_get_all_songs_only_serializes_the_requested_artist_page(self):
        self.client.force_authenticate(user=self.user)
        for index in range(10):
            artist = Artist.objects.create(name=f'Artist {index:02d}')
            song = Song.objects.create(
                name=f'Song {index:02d}',
                version=1,
                artist_text=artist.name,
                file=f'song-{index}.pdf',
            )
            song.artist.add(artist)

        with patch(
            'songAPI.songs.views.serialize_song_group',
            wraps=serialize_song_group,
        ) as serializer:
            response = self.client.get(
                '/songs/getAllSongs',
                {'mode': 'artist', 'page': 2, 'page_size': 3},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']), 3)
        self.assertEqual(serializer.call_count, 3)

    def test_get_all_songs_artist_mode_sections_by_last_name(self):
        self.client.force_authenticate(user=self.user)
        tom = Artist.objects.create(name='Tom Jobim')
        chico = Artist.objects.create(name='Chico Buarque')
        for artist in [tom, chico]:
            song = Song.objects.create(
                name=f'{artist.name} song',
                version=1,
                artist_text=artist.name,
                file=f'brasileiro-songs/{artist.id}.pdf',
                storage_key=f'brasileiro-songs/{artist.id}.pdf',
            )
            song.artist.add(artist)

        response = self.client.get(
            '/songs/getAllSongs',
            {'mode': 'artist', 'section': 'J', 'page_size': 10},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['pagination']['sections'], ['B', 'J'])
        self.assertEqual(response.data['pagination']['total'], 1)
        self.assertEqual(response.data['data'][0]['artists'], ['Tom Jobim'])

    def test_get_all_songs_search_limits_typeahead_results(self):
        self.client.force_authenticate(user=self.user)
        jobim = Artist.objects.create(name='Tom Jobim')
        caetano = Artist.objects.create(name='Caetano Veloso')
        wave = Song.objects.create(
            name='Wave',
            version=1,
            artist_text='Tom Jobim',
            file='brasileiro-songs/wave.pdf',
            storage_key='brasileiro-songs/wave.pdf',
        )
        alegria = Song.objects.create(
            name='Alegria Alegria',
            version=1,
            artist_text='Caetano Veloso',
            file='brasileiro-songs/alegria.pdf',
            storage_key='brasileiro-songs/alegria.pdf',
        )
        wave.artist.add(jobim)
        alegria.artist.add(caetano)

        response = self.client.get('/songs/getAllSongs', {'search': 'jobim', 'page_size': 5})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['pagination']['total'], 1)
        self.assertEqual(response.data['data'][0]['title'], 'Wave')

    def test_get_all_songs_search_ignores_diacritics(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Antônio Carlos Jobim')
        song = Song.objects.create(
            name='Água De Beber',
            version=1,
            artist_text='Antônio Carlos Jobim',
            file='brasileiro-songs/agua-de-beber.pdf',
            storage_key='brasileiro-songs/agua-de-beber.pdf',
        )
        song.artist.add(artist)

        response = self.client.get('/songs/getAllSongs', {'search': 'Agua de', 'page_size': 5})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['pagination']['total'], 1)
        self.assertEqual(response.data['data'][0]['title'], 'Água De Beber')

    def test_title_scoped_search_does_not_match_artist_only(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Antônio Carlos Jobim')
        song = Song.objects.create(
            name='Wave',
            version=1,
            artist_text='Antônio Carlos Jobim',
            file='wave.pdf',
        )
        song.artist.add(artist)

        response = self.client.get(
            '/songs/getAllSongs',
            {'search': 'Jobim', 'search_scope': 'title', 'page_size': 10},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data'], [])
        self.assertEqual(response.data['pagination']['total'], 0)

    def test_get_all_songs_search_orders_prefix_matches_before_contains_matches(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Brasileiro')
        casinha = Song.objects.create(
            name='Casinha feliz',
            version=1,
            artist_text='Brasileiro',
            file='brasileiro-songs/casinha-feliz.pdf',
            storage_key='brasileiro-songs/casinha-feliz.pdf',
        )
        feliz = Song.objects.create(
            name='Feliz por um triz',
            version=1,
            artist_text='Brasileiro',
            file='brasileiro-songs/feliz-por-um-triz.pdf',
            storage_key='brasileiro-songs/feliz-por-um-triz.pdf',
        )
        casinha.artist.add(artist)
        feliz.artist.add(artist)

        response = self.client.get('/songs/getAllSongs', {'search': 'Feliz', 'page_size': 5})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [song['title'] for song in response.data['data']],
            ['Feliz por um triz', 'Casinha feliz'],
        )

    def test_get_all_songs_search_only_serializes_requested_groups(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Tom Jobim')
        for index in range(20):
            song = Song.objects.create(
                name=f'Unrelated Song {index}',
                version=1,
                artist_text='Tom Jobim',
                file=f'brasileiro-songs/unrelated-{index}.pdf',
                storage_key=f'brasileiro-songs/unrelated-{index}.pdf',
            )
            song.artist.add(artist)
        target = Song.objects.create(
            name='Instant Search Target',
            version=1,
            artist_text='Tom Jobim',
            file='brasileiro-songs/instant-search-target.pdf',
            storage_key='brasileiro-songs/instant-search-target.pdf',
        )
        target.artist.add(artist)

        with patch(
            'songAPI.songs.views.serialize_song_group',
            wraps=serialize_song_group,
        ) as serializer:
            response = self.client.get(
                '/songs/getAllSongs',
                {'search': 'instant target', 'page_size': 8},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['pagination']['total'], 1)
        self.assertEqual(response.data['data'][0]['title'], 'Instant Search Target')
        self.assertEqual(serializer.call_count, 1)
        self.assertFalse(serializer.call_args.kwargs['include_book_cover'])

    def test_search_document_tracks_song_and_book_changes(self):
        artist = Artist.objects.create(name='Antônio Carlos Jobim')
        book = Book.objects.create(title='Canções Brasileiras')
        song = Song.objects.create(
            name='Água De Beber',
            version=1,
            artist_text='Antônio Carlos Jobim',
            file='brasileiro-songs/agua-de-beber.pdf',
            storage_key='brasileiro-songs/agua-de-beber.pdf',
            book=book,
        )
        song.artist.add(artist)

        self.assertEqual(
            song.search_text,
            'agua de beber antonio carlos jobim cancoes brasileiras',
        )

        book.title = 'Bossa Nova Essencial'
        book.save(update_fields=['title'])
        song.refresh_from_db()

        self.assertIn('bossa nova essencial', song.search_text)
        self.assertNotIn('cancoes brasileiras', song.search_text)

    def test_get_all_songs_can_fetch_single_song_group_by_legacy_key(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Tom Jobim')
        song = Song.objects.create(
            name='Wave',
            version=1,
            artist_text='Tom Jobim',
            file='brasileiro-songs/wave.pdf',
            storage_key='brasileiro-songs/wave.pdf',
        )
        song.artist.add(artist)

        response = self.client.get('/songs/getAllSongs', {'key': 'brasileiro-songs/wave.pdf'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']), 1)
        self.assertEqual(response.data['data'][0]['id'], song.id)

    def test_update_song_metadata_updates_group_database_and_manifest(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Tom Jobim')
        songs = []
        for version in [1, 2]:
            song = Song.objects.create(
                name='Wave',
                version=version,
                artist_text='Tom Jobim',
                file=f'brasileiro-songs/wave__tom-jobim__v{version:02d}.pdf',
                storage_key=f'brasileiro-songs/wave__tom-jobim__v{version:02d}.pdf',
            )
            song.artist.add(artist)
            songs.append(song)

        manifest = (
            'index,source_file,final_file,title,artist,version,song_key,title_slug,artist_slug\n'
            '0,wave-a.pdf,wave__tom-jobim__v01.pdf,Wave,Tom Jobim,1,wave__tom-jobim,wave,tom-jobim\n'
            '1,wave-b.pdf,wave__tom-jobim__v02.pdf,Wave,Tom Jobim,2,wave__tom-jobim,wave,tom-jobim\n'
        )
        mock_client = MagicMock()
        mock_client.get_object.side_effect = [
            {'Body': BytesIO(manifest.encode('utf-8'))},
            {'Body': BytesIO(b'{"version": 1, "overrides": []}')},
        ]

        with patch('songAPI.songs.views.boto3.client', return_value=mock_client):
            response = self.client.patch(
                f'/songs/{songs[0].id}/metadata',
                {'title': 'Vou Te Contar', 'artist': 'Antônio Carlos Jobim'},
                format='json',
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['manifest_rows_updated'], 2)
        self.assertEqual(
            set(Song.objects.values_list('name', flat=True)),
            {'Vou Te Contar'},
        )
        self.assertEqual(
            set(Song.objects.values_list('artist_text', flat=True)),
            {'Antônio Carlos Jobim'},
        )
        self.assertEqual(Artist.objects.filter(name='Antônio Carlos Jobim').count(), 1)
        self.assertFalse(Artist.objects.filter(name='Tom Jobim').exists())

        put_calls = {
            call.kwargs['Key']: call.kwargs
            for call in mock_client.put_object.call_args_list
        }
        put_kwargs = put_calls['brasileiro-songs/manifest.csv']
        self.assertEqual(put_kwargs['Key'], 'brasileiro-songs/manifest.csv')
        written_manifest = put_kwargs['Body'].decode('utf-8')
        self.assertIn('Vou Te Contar,Antônio Carlos Jobim', written_manifest)
        self.assertNotIn('Wave,Tom Jobim', written_manifest)
        written_overrides = json.loads(
            put_calls['brasileiro-songs/manual-metadata-overrides.json']['Body']
        )
        self.assertEqual(len(written_overrides['overrides']), 2)
        self.assertEqual(written_overrides['overrides'][0]['title'], 'Vou Te Contar')
        self.assertEqual(SongMetadataOverride.objects.count(), 2)

    def test_update_song_metadata_merges_into_existing_song_group_as_new_version(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Tom Jobim')
        existing_song = Song.objects.create(
            name='Triste',
            version=1,
            artist_text='Tom Jobim',
            file='brasileiro-songs/triste__tom-jobim__v01.pdf',
            storage_key='brasileiro-songs/triste__tom-jobim__v01.pdf',
        )
        source_song = Song.objects.create(
            name='Triste, Triste',
            version=1,
            artist_text='Tom Jobim',
            file='brasileiro-songs/triste-triste__tom-jobim__v01.pdf',
            storage_key='brasileiro-songs/triste-triste__tom-jobim__v01.pdf',
        )
        existing_song.artist.add(artist)
        source_song.artist.add(artist)

        manifest = (
            'index,source_file,final_file,title,artist,version,song_key,title_slug,artist_slug\n'
            '0,triste.pdf,triste__tom-jobim__v01.pdf,Triste,Tom Jobim,1,triste__tom-jobim,triste,tom-jobim\n'
            '1,triste-triste.pdf,triste-triste__tom-jobim__v01.pdf,"Triste, Triste",Tom Jobim,1,triste-triste__tom-jobim,triste-triste,tom-jobim\n'
        )
        mock_client = MagicMock()
        mock_client.get_object.side_effect = [
            {'Body': BytesIO(manifest.encode('utf-8'))},
            {'Body': BytesIO(b'{"version": 1, "overrides": []}')},
        ]

        with patch('songAPI.songs.views.boto3.client', return_value=mock_client):
            response = self.client.patch(
                f'/songs/{source_song.id}/metadata',
                {'title': 'Triste'},
                format='json',
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['title'], 'Triste')
        self.assertEqual(
            list(Song.objects.filter(name='Triste').order_by('version').values_list('id', 'version')),
            [(existing_song.id, 1), (source_song.id, 2)],
        )

        manifest_put = next(
            call.kwargs
            for call in mock_client.put_object.call_args_list
            if call.kwargs['Key'] == 'brasileiro-songs/manifest.csv'
        )
        written_manifest = manifest_put['Body'].decode('utf-8')
        self.assertIn(
            'triste-triste__tom-jobim__v01.pdf,Triste,Antônio Carlos Jobim,2',
            written_manifest,
        )
        self.assertIn(
            'triste__tom-jobim__v01.pdf,Triste,Antônio Carlos Jobim,1',
            written_manifest,
        )

    def test_update_song_metadata_canonicalizes_alias_and_merges_versions(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.user)
        canonical_artists = [
            Artist.objects.create(name='Antônio Carlos Jobim'),
            Artist.objects.create(name='Newton Mendonça'),
        ]
        tom = Artist.objects.create(name='Tom Jobim')
        canonical_song = Song.objects.create(
            name='Samba de Uma Nota Só',
            version=1,
            artist_text='Antônio Carlos Jobim, Newton Mendonça',
            file='samba-uma-nota-so-1.pdf',
            storage_key='samba-uma-nota-so-1.pdf',
        )
        alias_song = Song.objects.create(
            name='Samba de Uma Nota Só',
            version=1,
            artist_text='Newton Mendonça, Tom Jobim',
            file='samba-uma-nota-so-2.pdf',
            storage_key='samba-uma-nota-so-2.pdf',
        )
        canonical_song.artist.set(canonical_artists)
        alias_song.artist.set([canonical_artists[1], tom])
        manifest = (
            'index,source_file,final_file,title,artist,version\n'
            '0,a.pdf,samba-uma-nota-so-1.pdf,Samba de Uma Nota Só,'
            '"Antônio Carlos Jobim, Newton Mendonça",1\n'
            '1,b.pdf,samba-uma-nota-so-2.pdf,Samba de Uma Nota Só,'
            '"Newton Mendonça, Tom Jobim",1\n'
        )
        mock_client = MagicMock()
        mock_client.get_object.side_effect = [
            {'Body': BytesIO(manifest.encode('utf-8'))},
            {'Body': BytesIO(b'{"version": 1, "overrides": []}')},
        ]

        with patch('songAPI.songs.views.boto3.client', return_value=mock_client):
            response = self.client.patch(
                f'/songs/{alias_song.id}/metadata',
                {
                    'title': 'Samba de Uma Nota Só',
                    'artist': 'Newton Mendonça, Tom Jobim',
                },
                format='json',
            )

        self.assertEqual(response.status_code, 200)
        merged_songs = list(
            Song.objects
            .filter(
                name='Samba de Uma Nota Só',
                artist_text='Antônio Carlos Jobim, Newton Mendonça',
            )
            .order_by('version')
        )
        self.assertEqual(
            [(song.id, song.version) for song in merged_songs],
            [(canonical_song.id, 1), (alias_song.id, 2)],
        )
        self.assertFalse(Artist.objects.filter(name='Tom Jobim').exists())
        manifest_put = next(
            call.kwargs
            for call in mock_client.put_object.call_args_list
            if call.kwargs['Key'] == 'brasileiro-songs/manifest.csv'
        )
        written_manifest = manifest_put['Body'].decode('utf-8')
        self.assertEqual(written_manifest.count('Antônio Carlos Jobim, Newton Mendonça'), 2)
        self.assertNotIn('Tom Jobim', written_manifest)

    def test_update_song_metadata_preserves_artist_name_containing_e(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.user)
        old_artist = Artist.objects.create(name='Barros')
        song = Song.objects.create(
            name='Maria do Maranhão',
            version=1,
            artist_text='Barros',
            file='brasileiro-songs/maria-do-maranhao.pdf',
            storage_key='brasileiro-songs/maria-do-maranhao.pdf',
        )
        song.artist.add(old_artist)
        manifest = (
            'index,source_file,final_file,title,artist,version\n'
            '0,maria.pdf,maria-do-maranhao.pdf,Maria do Maranhão,Barros,1\n'
        )
        mock_client = MagicMock()
        mock_client.get_object.side_effect = [
            {'Body': BytesIO(manifest.encode('utf-8'))},
            {'Body': BytesIO(b'{"version": 1, "overrides": []}')},
        ]

        with patch('songAPI.songs.views.boto3.client', return_value=mock_client):
            response = self.client.patch(
                f'/songs/{song.id}/metadata',
                {
                    'artist': 'Carlos Lyra, Nelson Lins e Barros',
                },
                format='json',
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(song.artist.model.objects.order_by('name').values_list('name', flat=True)),
            ['Carlos Lyra', 'Nelson Lins e Barros'],
        )

    def test_manual_metadata_override_survives_regenerated_manifest_and_filename(self):
        manifest = (
            'index,source_file,final_file,title,artist,book_title,book_song_index,version,song_key,title_slug,artist_slug\n'
            '0,assentamento.pdf,regenerated-assentamento.pdf,Assentamento,Drn/C,Chico Buarque II,9,1,assentamento,assentamento,drn-c\n'
        )
        overrides = {
            'version': 1,
            'overrides': [
                {
                    'storage_key': 'brasileiro-songs/old-assentamento.pdf',
                    'book_title': 'Chico Buarque II',
                    'book_song_index': 9,
                    'title': 'Assentamento',
                    'artist': 'Chico Buarque',
                    'version': 1,
                }
            ],
        }

        with NamedTemporaryFile(mode='w+', suffix='.csv') as manifest_file:
            with NamedTemporaryFile(mode='w+', suffix='.json') as override_file:
                manifest_file.write(manifest)
                manifest_file.flush()
                json.dump(overrides, override_file)
                override_file.flush()
                call_command(
                    'import_b2_manifest',
                    manifest=manifest_file.name,
                    metadata_overrides=override_file.name,
                )

        song = Song.objects.get()
        self.assertEqual(song.name, 'Assentamento')
        self.assertEqual(song.artist_text, 'Chico Buarque')
        self.assertEqual(list(song.artist.values_list('name', flat=True)), ['Chico Buarque'])
        stored_override = SongMetadataOverride.objects.get()
        self.assertEqual(stored_override.song, song)
        self.assertEqual(stored_override.book_title, 'Chico Buarque II')

    def test_update_song_metadata_rejects_blank_title(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.user)
        song = Song.objects.create(
            name='Wave',
            version=1,
            artist_text='Tom Jobim',
            file='brasileiro-songs/wave.pdf',
            storage_key='brasileiro-songs/wave.pdf',
        )

        response = self.client.patch(
            f'/songs/{song.id}/metadata',
            {'title': '  '},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_update_song_metadata_requires_staff(self):
        self.client.force_authenticate(user=self.user)
        song = Song.objects.create(
            name='Wave',
            version=1,
            artist_text='Tom Jobim',
            file='brasileiro-songs/wave.pdf',
            storage_key='brasileiro-songs/wave.pdf',
        )

        response = self.client.patch(
            f'/songs/{song.id}/metadata',
            {'title': 'Vou Te Contar'},
            format='json',
        )

        self.assertEqual(response.status_code, 403)

    def test_import_b2_manifest_imports_book_metadata(self):
        manifest = (
            'index,source_file,final_file,title,artist,book_title,book_song_index,version,song_key,title_slug,artist_slug\n'
            '0,wave.pdf,wave__tom-jobim__v01.pdf,Wave,Tom Jobim,Bossa Nova I,1,1,wave__tom-jobim,wave,tom-jobim\n'
        )

        with NamedTemporaryFile(mode='w+', suffix='.csv') as manifest_file:
            manifest_file.write(manifest)
            manifest_file.flush()
            call_command('import_b2_manifest', manifest=manifest_file.name)

        song = Song.objects.select_related('book').get()
        self.assertEqual(song.book.title, 'Bossa Nova I')
        self.assertEqual(song.book_song_index, 1)

    def test_import_b2_manifest_accepts_legacy_manifest_without_book_metadata(self):
        manifest = (
            'index,source_file,final_file,title,artist,version,song_key,title_slug,artist_slug\n'
            '0,wave.pdf,wave__tom-jobim__v01.pdf,Wave,Tom Jobim,1,wave__tom-jobim,wave,tom-jobim\n'
        )

        with NamedTemporaryFile(mode='w+', suffix='.csv') as manifest_file:
            manifest_file.write(manifest)
            manifest_file.flush()
            call_command('import_b2_manifest', manifest=manifest_file.name)

        song = Song.objects.get()
        self.assertIsNone(song.book)
        self.assertIsNone(song.book_song_index)

    def test_import_b2_manifest_preserves_existing_normalized_catalog_metadata(self):
        canonical_artist = Artist.objects.create(name='Antônio Carlos Jobim')
        song = Song.objects.create(
            name='Vou Te Contar',
            version=3,
            artist_text='Antônio Carlos Jobim',
            file='brasileiro-songs/wave__tom-jobim__v01.pdf',
            storage_key='brasileiro-songs/wave__tom-jobim__v01.pdf',
        )
        song.artist.add(canonical_artist)
        manifest = (
            'index,source_file,final_file,title,artist,book_title,book_song_index,version,song_key,title_slug,artist_slug\n'
            '0,wave.pdf,wave__tom-jobim__v01.pdf,Wave,Tom Jobim,Bossa Nova I,4,1,wave__tom-jobim,wave,tom-jobim\n'
        )

        with NamedTemporaryFile(mode='w+', suffix='.csv') as manifest_file:
            manifest_file.write(manifest)
            manifest_file.flush()
            call_command('import_b2_manifest', manifest=manifest_file.name)

        song.refresh_from_db()
        self.assertEqual(song.name, 'Vou Te Contar')
        self.assertEqual(song.artist_text, 'Antônio Carlos Jobim')
        self.assertEqual(song.version, 3)
        self.assertEqual(song.book.title, 'Bossa Nova I')
        self.assertEqual(song.book_song_index, 4)
        self.assertEqual(list(song.artist.values_list('name', flat=True)), ['Antônio Carlos Jobim'])

    def test_import_b2_manifest_can_overwrite_catalog_metadata_when_requested(self):
        canonical_artist = Artist.objects.create(name='Antônio Carlos Jobim')
        song = Song.objects.create(
            name='Vou Te Contar',
            version=3,
            artist_text='Antônio Carlos Jobim',
            file='brasileiro-songs/wave__tom-jobim__v01.pdf',
            storage_key='brasileiro-songs/wave__tom-jobim__v01.pdf',
        )
        song.artist.add(canonical_artist)
        manifest = (
            'index,source_file,final_file,title,artist,book_title,book_song_index,version,song_key,title_slug,artist_slug\n'
            '0,wave.pdf,wave__tom-jobim__v01.pdf,Wave,Tom Jobim,Bossa Nova I,4,1,wave__tom-jobim,wave,tom-jobim\n'
        )

        with NamedTemporaryFile(mode='w+', suffix='.csv') as manifest_file:
            manifest_file.write(manifest)
            manifest_file.flush()
            call_command(
                'import_b2_manifest',
                manifest=manifest_file.name,
                overwrite_catalog_metadata=True,
            )

        song.refresh_from_db()
        self.assertEqual(song.name, 'Wave')
        self.assertEqual(song.artist_text, 'Antônio Carlos Jobim')
        self.assertEqual(song.version, 1)
        self.assertEqual(
            list(song.artist.values_list('name', flat=True)),
            ['Antônio Carlos Jobim'],
        )

    def test_import_b2_manifest_repairs_version_conflicts_against_existing_catalog_metadata(self):
        artist = Artist.objects.create(name='Composer One')
        existing_song = Song.objects.create(
            name='Shared Song',
            artist_text='Composer One, Composer Two',
            version=1,
            file='brasileiro-songs/shared-song__legacy-composer-one-composer-two__v01.pdf',
            storage_key='brasileiro-songs/shared-song__legacy-composer-one-composer-two__v01.pdf',
        )
        existing_song.artist.add(artist)
        manifest = (
            'index,source_file,final_file,title,artist,book_title,book_song_index,version,song_key,title_slug,artist_slug\n'
            '0,remote.pdf,shared-song__legacy-composer-one-composer-two__v01.pdf,Shared Song,Legacy Composer and Second Composer,Book One,16,1,shared-song__legacy-composer-one-composer-two,shared-song,legacy-composer-one-composer-two\n'
            '1,local.pdf,shared-song__composer-one-composer-two__v01.pdf,Shared Song,"Composer One, Composer Two",Book Two,25,1,shared-song__composer-one-composer-two,shared-song,composer-one-composer-two\n'
        )

        with NamedTemporaryFile(mode='w+', suffix='.csv') as manifest_file:
            manifest_file.write(manifest)
            manifest_file.flush()
            call_command('import_b2_manifest', manifest=manifest_file.name)

        imported_song = Song.objects.get(
            storage_key='brasileiro-songs/shared-song__composer-one-composer-two__v01.pdf'
        )
        self.assertEqual(imported_song.version, 2)
        self.assertEqual(imported_song.book.title, 'Book Two')
        self.assertEqual(imported_song.book_song_index, 25)

    def test_import_b2_manifest_accepts_long_b2_storage_keys(self):
        long_final_file = (
            'very-long-song-title__'
            'first-composer-second-composer-third-composer-fourth-composer'
            '-fifth-composer-sixth-composer__v01.pdf'
        )
        self.assertGreater(len(f'brasileiro-songs/{long_final_file}'), 100)
        manifest = (
            'index,source_file,final_file,title,artist,book_title,book_song_index,version,song_key,title_slug,artist_slug\n'
            f'0,long.pdf,{long_final_file},Long Song,Composer One,Book One,1,1,very-long-song-title__first-composer,very-long-song-title,first-composer\n'
        )

        with NamedTemporaryFile(mode='w+', suffix='.csv') as manifest_file:
            manifest_file.write(manifest)
            manifest_file.flush()
            call_command('import_b2_manifest', manifest=manifest_file.name)

        song = Song.objects.get()
        self.assertEqual(song.file.name, f'brasileiro-songs/{long_final_file}')
        self.assertEqual(song.storage_key, f'brasileiro-songs/{long_final_file}')

    def test_get_book_songs_returns_songs_in_book_order(self):
        self.client.force_authenticate(user=self.user)
        artist = Artist.objects.create(name='Antônio Carlos Jobim')
        book = Book.objects.create(title='Bossa Nova I')
        rows = [
            ('Triste', 2),
            ('Wave', 1),
        ]
        for title, book_song_index in rows:
            song = Song.objects.create(
                name=title,
                version=1,
                artist_text='Antônio Carlos Jobim',
                file=f'brasileiro-songs/{title}.pdf',
                storage_key=f'brasileiro-songs/{title}.pdf',
                book=book,
                book_song_index=book_song_index,
            )
            song.artist.add(artist)

        response = self.client.get(f'/songs/books/{book.id}/songs')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['book']['title'], 'Bossa Nova I')
        self.assertEqual(
            [song['title'] for song in response.data['data']],
            ['Wave', 'Triste'],
        )
        self.assertEqual(
            [song['book_song_index'] for song in response.data['data']],
            [1, 2],
        )

    def test_normalize_song_catalog_merges_alias_artists_and_reassigns_versions(self):
        antonio = Artist.objects.create(name='Antonio Carlos Jobim')
        tom = Artist.objects.create(name='Tom Jobim')
        chico = Artist.objects.create(name='Chico Buarque')
        vinicius = Artist.objects.create(name='Vinicius de Moraes')

        first_song = Song.objects.create(
            name='Olha Maria',
            version=1,
            artist_text='Antonio Carlos Jobim, Chico Buarque, Vinicius de Moraes',
            file='brasileiro-songs/olha-maria-1.pdf',
            storage_key='brasileiro-songs/olha-maria-1.pdf',
        )
        first_song.artist.add(antonio, chico, vinicius)

        second_song = Song.objects.create(
            name='Olha Maria',
            version=1,
            artist_text='Tom Jobim, Vinicius de Moraes, Chico Buarque',
            file='brasileiro-songs/olha-maria-2.pdf',
            storage_key='brasileiro-songs/olha-maria-2.pdf',
        )
        second_song.artist.add(tom, vinicius, chico)

        with NamedTemporaryFile(mode="w+", suffix=".json") as alias_file:
            json.dump({"Tom Jobim": "Antônio Carlos Jobim", "Antonio Carlos Jobim": "Antônio Carlos Jobim"}, alias_file)
            alias_file.flush()
            call_command('normalize_song_catalog', artist_alias_json=alias_file.name)

        normalized_songs = list(
            Song.objects.prefetch_related('artist').order_by('version', 'id')
        )

        self.assertEqual([song.version for song in normalized_songs], [1, 2])
        self.assertEqual(
            {song.artist_text for song in normalized_songs},
            {'Antônio Carlos Jobim, Chico Buarque, Vinícius de Moraes'},
        )
        self.assertFalse(Artist.objects.filter(name='Tom Jobim').exists())
        self.assertTrue(Artist.objects.filter(name='Antônio Carlos Jobim').exists())

    def test_normalize_song_catalog_uses_default_artist_aliases(self):
        tom = Artist.objects.create(name='Tom Jobim')
        song = Song.objects.create(
            name='Wave',
            version=1,
            artist_text='Tom Jobim',
            file='brasileiro-songs/wave.pdf',
            storage_key='brasileiro-songs/wave.pdf',
        )
        song.artist.add(tom)

        call_command('normalize_song_catalog')

        song.refresh_from_db()
        self.assertEqual(song.artist_text, 'Antônio Carlos Jobim')
        self.assertEqual(
            list(song.artist.values_list('name', flat=True)),
            ['Antônio Carlos Jobim'],
        )
        self.assertFalse(Artist.objects.filter(name='Tom Jobim').exists())

    def test_normalize_song_catalog_preserves_manual_metadata_override(self):
        wrong_artist = Artist.objects.create(name='Drn/C')
        song = Song.objects.create(
            name='Assentamento',
            version=1,
            artist_text='Drn/C',
            file='brasileiro-songs/assentamento.pdf',
            storage_key='brasileiro-songs/assentamento.pdf',
        )
        song.artist.add(wrong_artist)
        SongMetadataOverride.objects.create(
            song=song,
            storage_key=song.storage_key,
            book_title='Chico Buarque II',
            book_song_index=9,
            title='Assentamento',
            artist_text='Chico Buarque',
            version=1,
        )

        call_command('normalize_song_catalog')

        song.refresh_from_db()
        self.assertEqual(song.name, 'Assentamento')
        self.assertEqual(song.artist_text, 'Chico Buarque')
        self.assertEqual(list(song.artist.values_list('name', flat=True)), ['Chico Buarque'])

    @patch('songAPI.songs.management.commands.normalize_song_catalog.build_title_alias_map_with_llm')
    @patch('songAPI.songs.management.commands.normalize_song_catalog.build_artist_alias_map_with_llm')
    def test_normalize_song_catalog_merges_title_variants_with_llm(
        self,
        mock_build_artist_alias_map,
        mock_build_title_alias_map,
    ):
        jobim = Artist.objects.create(name='Antônio Carlos Jobim')
        vinicius = Artist.objects.create(name='Vinicius de Moraes')

        first_song = Song.objects.create(
            name='Amor em paz',
            version=1,
            artist_text='Antônio Carlos Jobim, Vinicius de Moraes',
            file='brasileiro-songs/amor-em-paz-1.pdf',
            storage_key='brasileiro-songs/amor-em-paz-1.pdf',
        )
        first_song.artist.add(jobim, vinicius)

        second_song = Song.objects.create(
            name='Amor em Paz',
            version=1,
            artist_text='Vinicius de Moraes, Antônio Carlos Jobim',
            file='brasileiro-songs/amor-em-paz-2.pdf',
            storage_key='brasileiro-songs/amor-em-paz-2.pdf',
        )
        second_song.artist.add(vinicius, jobim)

        mock_build_artist_alias_map.return_value = {
            'Antônio Carlos Jobim': 'Antônio Carlos Jobim',
            'Vinicius de Moraes': 'Vinicius de Moraes',
        }
        mock_build_title_alias_map.return_value = {
            ('Amor em paz', 'Antônio Carlos Jobim, Vinicius de Moraes'): 'Amor em Paz',
            ('Amor em Paz', 'Antônio Carlos Jobim, Vinicius de Moraes'): 'Amor em Paz',
        }

        with patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'}):
            call_command('normalize_song_catalog', with_llm=True)

        normalized_songs = list(
            Song.objects.prefetch_related('artist').order_by('version', 'id')
        )

        self.assertEqual([song.version for song in normalized_songs], [1, 2])
        self.assertEqual({song.name for song in normalized_songs}, {'Amor em Paz'})
        self.assertEqual(
            {song.artist_text for song in normalized_songs},
            {'Antônio Carlos Jobim, Vinicius de Moraes'},
        )
