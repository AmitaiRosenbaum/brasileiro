import type { SongType, SongVersionType } from "../../types/songs";
import { fetchCsrfToken } from "../auth";
import { axiosFetch, axiosPatch, axiosPost } from "../../utils/axios";
import useSWR, { mutate, type SWRConfiguration } from "swr";
import type {
  AllSongsType,
  ArtistSongsType,
  ArtistType,
  BookSongsType,
  BookType,
  SongURLType,
  SongURLsType,
} from "../../types/songs";
import useDebouncedValue from "../../hooks/useDebouncedValue";

const endpoints = {
  songUrl: "songs/getSongUrl",
  allSongs: "songs/getAllSongs",
  artists: "songs/artist/",
  books: "songs/books/",
  recent: "songs/recent/",
};

export type AllSongsParams = {
  id?: number;
  include_urls?: boolean;
  key?: string;
  mode?: "title" | "artist";
  page?: number;
  page_size?: number;
  random?: boolean;
  search?: string;
  search_scope?: "title";
  section?: string;
};

async function fetchSongUrls(songIds: number[]) {
  const response = await axiosFetch<SongURLsType>(endpoints.songUrl, {
    ids: songIds.join(","),
  });
  return response?.urls ?? {};
}

export async function preloadSong(songId: number) {
  const songParams = { id: songId, include_urls: true };
  const songKey = [endpoints.allSongs, songParams] as const;
  const songRequest = axiosFetch<AllSongsType>(endpoints.allSongs, songParams);
  await mutate(songKey, songRequest, { revalidate: false });

  const songResponse = await songRequest;
  const songIds = songResponse?.data[0]?.versions.map((version) => version.id);
  if (!songIds?.length) {
    return;
  }

  if (songResponse?.urls) {
    await mutate([endpoints.songUrl, songIds], songResponse.urls, {
      revalidate: false,
    });
    return;
  }

  await mutate(
    [endpoints.songUrl, songIds],
    fetchSongUrls(songIds),
    { revalidate: false },
  );
}

export function useSongUrl(song: SongType | SongVersionType | null) {
  const params = { id: song?.id };
  const { data, ...other } = useSWR(
    song == null ? null : [endpoints.songUrl, params],
    ([endpoint, params]) => axiosFetch<SongURLType>(endpoint, params),
    {
      revalidateOnFocus: false,
      revalidateIfStale: false,
      revalidateOnReconnect: false,
    },
  );

  return { data: data && (data.url as string), ...other };
}

export function useSongUrls(
  songs: SongVersionType[],
  initialUrls?: Record<number, string>,
) {
  const songIds = songs.map((song) => song.id);
  const { data, ...other } = useSWR(
    songIds.length && !initialUrls ? [endpoints.songUrl, songIds] : null,
    ([_endpoint, songIds]) => fetchSongUrls(songIds),
    {
      revalidateOnFocus: false,
      revalidateIfStale: false,
      revalidateOnReconnect: false,
    },
  );

  return {
    data: initialUrls ?? data ?? {},
    hasLoaded: initialUrls !== undefined || data !== undefined,
    ...other,
  };
}

export function useAllSongs(
  params?: AllSongsParams,
  enabled = true,
  config?: SWRConfiguration,
) {
  const { data, ...other } = useSWR(
    enabled ? [endpoints.allSongs, params ?? {}] : null,
    ([endpoint, params]) => axiosFetch<AllSongsType>(endpoint, params),
    { keepPreviousData: true, ...config },
  );

  return { data: data && data.data, pagination: data?.pagination, ...other };
}

export function useSong(songId: number | null, songKey?: string | null) {
  const params = songId
    ? { id: songId, include_urls: true }
    : songKey
      ? { key: songKey, include_urls: true }
      : null;
  const { data, ...other } = useSWR(
    params ? [endpoints.allSongs, params] : null,
    ([endpoint, params]) => axiosFetch<AllSongsType>(endpoint, params),
    {
      revalidateIfStale: false,
      revalidateOnFocus: false,
      revalidateOnReconnect: false,
    },
  );

  return { data: data && data.data, urls: data?.urls, ...other };
}

export function useSongSearch(search: string, limit = 8) {
  const trimmedSearch = search.trim();
  const debouncedSearch = useDebouncedValue(trimmedSearch, 120);
  const isDebouncing = trimmedSearch !== debouncedSearch;
  const { data, ...other } = useSWR(
    debouncedSearch
      ? [endpoints.allSongs, { search: debouncedSearch, page_size: limit }]
      : null,
    ([endpoint, params]) => axiosFetch<AllSongsType>(endpoint, params),
    { keepPreviousData: true },
  );

  return {
    data: data?.data ?? [],
    ...other,
    isPending: isDebouncing || other.isLoading,
  };
}

export function useArtists(enabled = true) {
  const { data, ...other } = useSWR(
    enabled ? endpoints.artists : null,
    (endpoint) => axiosFetch<ArtistType[]>(endpoint, {}),
  );

  return { data: data ?? [], ...other };
}

export function useArtistSongs(artistName: string | null) {
  const { data, ...other } = useSWR(
    artistName ? ["songs/artists/by-name/songs", { name: artistName }] : null,
    ([endpoint, params]) => axiosFetch<ArtistSongsType>(endpoint, params),
  );

  return { data: data?.data ?? [], artist: data?.artist, ...other };
}

export function useBooks(enabled = true) {
  const { data, ...other } = useSWR(
    enabled ? endpoints.books : null,
    (endpoint) => axiosFetch<BookType[]>(endpoint, {}),
  );

  return { data: data ?? [], ...other };
}

export function useBookSongs(bookId: number | null) {
  const { data, ...other } = useSWR(
    bookId ? [`songs/books/${bookId}/songs`, {}] : null,
    ([endpoint, params]) => axiosFetch<BookSongsType>(endpoint, params),
  );

  return { data: data?.data ?? [], book: data?.book, ...other };
}

export function useRecentlyOpenedSongs() {
  const { data, ...other } = useSWR(
    [endpoints.recent, {}],
    ([endpoint, params]) => axiosFetch<AllSongsType>(endpoint, params),
  );

  const distinctSongs = Array.from(
    new Map((data?.data ?? []).map((song) => [song.id, song])).values(),
  );

  return { data: distinctSongs, ...other };
}

export async function recordSongOpened(songId: number) {
  await fetchCsrfToken();
  await axiosPost<void, Record<string, never>>(`songs/${songId}/opened`, {});
  await mutate((key) => Array.isArray(key) && key[0] === endpoints.recent);
}

export type UpdateSongMetadataPayload = {
  title?: string;
  artist?: string;
};

export async function updateSongMetadata(
  songId: number,
  payload: UpdateSongMetadataPayload,
) {
  await fetchCsrfToken();
  const response = await axiosPatch<unknown, UpdateSongMetadataPayload>(
    `songs/${songId}/metadata`,
    payload,
  );
  await mutate((key) => Array.isArray(key) && key[0] === endpoints.allSongs);
  return response;
}
