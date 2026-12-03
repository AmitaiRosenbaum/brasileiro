import { lazy, startTransition, Suspense, useEffect, useState } from "react";
import type { AxiosError } from "axios";
import {
  fetchCurrentUser,
  logoutUser,
  type AuthenticatedUser,
} from "./api/auth";
import Layout from "./Layout";
import LoadingPage from "./pages/loading";
import { isIPadDevice } from "./utils/device";
import { navigateTo, navigationEvent } from "./utils/navigation";

const pageLoaders = {
  acknowledgments: () => import("./pages/acknowledgments"),
  allSongs: () => import("./pages/all-songs"),
  artistDetail: () => import("./pages/artist-detail"),
  bookDetail: () => import("./pages/book-detail"),
  books: () => import("./pages/books"),
  login: () => import("./pages/login"),
  main: () => import("./pages/main"),
  playlistDetail: () => import("./pages/playlist-detail"),
  settings: () => import("./pages/settings"),
  songDetail: () => import("./pages/song-detail"),
};

const AcknowledgmentsPage = lazy(pageLoaders.acknowledgments);
const AllSongsPage = lazy(pageLoaders.allSongs);
const ArtistDetailPage = lazy(pageLoaders.artistDetail);
const BookDetailPage = lazy(pageLoaders.bookDetail);
const BooksPage = lazy(pageLoaders.books);
const LoginPage = lazy(pageLoaders.login);
const MainPage = lazy(pageLoaders.main);
const PlaylistDetailPage = lazy(pageLoaders.playlistDetail);
const SettingsPage = lazy(pageLoaders.settings);
const SongDetailPage = lazy(pageLoaders.songDetail);

function preloadPath(pathname: string) {
  if (pathname === "/songs/view") {
    return isIPadDevice()
      ? Promise.all([
          pageLoaders.songDetail(),
          import("./components/PdfViewer"),
        ])
      : pageLoaders.songDetail();
  }
  if (pathname === "/songs") return pageLoaders.allSongs();
  if (pathname === "/artists/view") return pageLoaders.artistDetail();
  if (pathname === "/books/view") return pageLoaders.bookDetail();
  if (pathname === "/books") return pageLoaders.books();
  if (pathname === "/acknowledgments") return pageLoaders.acknowledgments();
  if (pathname === "/settings") return pageLoaders.settings();
  if (pathname === "/playlists/view") return pageLoaders.playlistDetail();
  if (pathname === "/login") return pageLoaders.login();
  return pageLoaders.main();
}

type AuthStatus = "loading" | "authenticated" | "unauthenticated";

function isProtectedPath(pathname: string) {
  return (
    pathname === "/" ||
    pathname === "/acknowledgments" ||
    pathname.startsWith("/books") ||
    pathname.startsWith("/artists") ||
    pathname.startsWith("/songs") ||
    pathname === "/settings" ||
    pathname === "/playlists/view"
  );
}

function App() {
  const [locationState, setLocationState] = useState({
    pathname: window.location.pathname,
    search: window.location.search,
  });
  const [authStatus, setAuthStatus] = useState<AuthStatus>("loading");
  const [currentUser, setCurrentUser] = useState<AuthenticatedUser | null>(
    null,
  );
  const { pathname, search } = locationState;

  useEffect(() => {
    const syncLocation = () => {
      const nextLocation = {
        pathname: window.location.pathname,
        search: window.location.search,
      };
      void preloadPath(nextLocation.pathname);
      startTransition(() => setLocationState(nextLocation));
    };

    window.addEventListener("popstate", syncLocation);
    window.addEventListener(navigationEvent, syncLocation);

    return () => {
      window.removeEventListener("popstate", syncLocation);
      window.removeEventListener(navigationEvent, syncLocation);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function bootstrapSession() {
      const requestedPage = preloadPath(window.location.pathname);
      const loginPage = pageLoaders.login();

      try {
        const user = await fetchCurrentUser();
        await requestedPage;

        if (cancelled) {
          return;
        }

        setCurrentUser(user);
        setAuthStatus("authenticated");
      } catch (error) {
        await loginPage;

        if (cancelled) {
          return;
        }

        const statusCode = (error as AxiosError).response?.status;
        setCurrentUser(null);

        if (statusCode === 401 || statusCode === 403) {
          setAuthStatus("unauthenticated");
          return;
        }

        setAuthStatus("unauthenticated");
      }
    }

    bootstrapSession();

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (authStatus === "loading") {
      return;
    }

    if (authStatus === "unauthenticated" && isProtectedPath(pathname)) {
      navigateTo("/login", { replace: true });
      return;
    }

    if (authStatus === "authenticated" && pathname === "/login") {
      navigateTo("/", { replace: true });
    }
  }, [authStatus, pathname]);

  const handleLogin = async (user: AuthenticatedUser) => {
    await pageLoaders.main();
    setCurrentUser(user);
    setAuthStatus("authenticated");
    navigateTo("/", { replace: true });
  };

  const handleCurrentUserChange = (user: AuthenticatedUser) => {
    setCurrentUser(user);
  };

  const handleLogout = async () => {
    setAuthStatus("loading");

    try {
      await logoutUser();
    } catch (_error) {
      // Treat failed logout requests the same as a signed-out session.
    }

    setCurrentUser(null);
    setAuthStatus("unauthenticated");
    navigateTo("/login", { replace: true });
  };

  if (authStatus === "loading") {
    return <LoadingPage />;
  }

  if (authStatus === "unauthenticated") {
    return pathname === "/login" ? (
      <Suspense fallback={<LoadingPage />}>
        <LoginPage onLogin={handleLogin} />
      </Suspense>
    ) : (
      <LoadingPage />
    );
  }

  const page =
    pathname === "/songs/view" ? (
      <SongDetailPage
        currentUser={currentUser}
        onCurrentUserChange={handleCurrentUserChange}
        onLogout={handleLogout}
        search={search}
      />
    ) : pathname === "/songs" ? (
      <AllSongsPage currentUser={currentUser} onLogout={handleLogout} />
    ) : pathname === "/artists/view" ? (
      <ArtistDetailPage
        currentUser={currentUser}
        onLogout={handleLogout}
        search={search}
      />
    ) : pathname === "/books/view" ? (
      <BookDetailPage
        currentUser={currentUser}
        onLogout={handleLogout}
        search={search}
      />
    ) : pathname === "/books" ? (
      <BooksPage currentUser={currentUser} onLogout={handleLogout} />
    ) : pathname === "/acknowledgments" ? (
      <AcknowledgmentsPage currentUser={currentUser} onLogout={handleLogout} />
    ) : pathname === "/settings" ? (
      <SettingsPage
        currentUser={currentUser}
        onCurrentUserChange={handleCurrentUserChange}
        onLogout={handleLogout}
      />
    ) : pathname === "/playlists/view" ? (
      <PlaylistDetailPage
        currentUser={currentUser}
        onCurrentUserChange={handleCurrentUserChange}
        onLogout={handleLogout}
        search={search}
      />
    ) : (
      <MainPage
        currentUser={currentUser}
        onCurrentUserChange={handleCurrentUserChange}
        onLogout={handleLogout}
      />
    );

  return (
    <Layout>
      <Suspense fallback={<LoadingPage />}>{page}</Suspense>
    </Layout>
  );
}

export default App;
