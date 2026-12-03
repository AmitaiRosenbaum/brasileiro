import { lazy, Suspense, useEffect, useState } from "react";
import type { AxiosError } from "axios";
import {
  fetchCurrentUser,
  logoutUser,
  type AuthenticatedUser,
} from "./api/auth";
import Layout from "./Layout";
import LoadingPage from "./pages/loading";
import { navigateTo, navigationEvent } from "./utils/navigation";

const AcknowledgmentsPage = lazy(() => import("./pages/acknowledgments"));
const AllSongsPage = lazy(() => import("./pages/all-songs"));
const ArtistDetailPage = lazy(() => import("./pages/artist-detail"));
const BookDetailPage = lazy(() => import("./pages/book-detail"));
const BooksPage = lazy(() => import("./pages/books"));
const LoginPage = lazy(() => import("./pages/login"));
const MainPage = lazy(() => import("./pages/main"));
const PlaylistDetailPage = lazy(() => import("./pages/playlist-detail"));
const SettingsPage = lazy(() => import("./pages/settings"));
const SongDetailPage = lazy(() => import("./pages/song-detail"));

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
    const syncLocation = () =>
      setLocationState({
        pathname: window.location.pathname,
        search: window.location.search,
      });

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
      try {
        const user = await fetchCurrentUser();

        if (cancelled) {
          return;
        }

        setCurrentUser(user);
        setAuthStatus("authenticated");
      } catch (error) {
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

  const handleLogin = (user: AuthenticatedUser) => {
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
