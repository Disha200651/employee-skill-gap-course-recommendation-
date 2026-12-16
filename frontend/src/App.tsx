import { useEffect, useState, type ReactNode } from "react";
import {
  ApiError,
  api,
  clearSession,
  getErrorMessage,
  getRefreshToken,
  getToken,
  storeSession,
  type AuthResponse,
  type User,
} from "./api/client";
import { ErrorBanner, Spinner } from "./components/Feedback";
import {
  IconChart,
  IconGrid,
  IconLibrary,
  IconLogout,
  IconUser,
  LogoMark,
} from "./components/Icons";
import AuthPage from "./pages/AuthPage";
import CatalogPage from "./pages/CatalogPage";
import Dashboard from "./pages/Dashboard";
import HrDashboardPage from "./pages/HrDashboardPage";
import ManagerPage from "./pages/ManagerPage";
import ProfilePage from "./pages/ProfilePage";

type Tab = "dashboard" | "profile" | "catalog" | "team" | "hr";

function initialTab(user: User): Tab {
  if (user.role === "hr_manager") return "hr";
  if (user.role === "manager") return "team";
  return "dashboard";
}

function initialsOf(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const initials = parts
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
  return initials || "U";
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [tab, setTab] = useState<Tab>("dashboard");
  const [bootError, setBootError] = useState("");

  useEffect(() => {
    let cancelled = false;

    const onUnauthorized = () => {
      setUser(null);
      setTab("dashboard");
    };
    window.addEventListener("skilllens:unauthorized", onUnauthorized);

    if (getToken() || getRefreshToken()) {
      api
        .me()
        .then((current) => {
          if (!cancelled) {
            setUser(current);
            setTab(initialTab(current));
          }
        })
        .catch((err) => {
          if (cancelled) return;
          clearSession();
          setUser(null);
          setBootError(err instanceof ApiError && err.status === 401 ? "" : getErrorMessage(err));
        })
        .finally(() => {
          if (!cancelled) setChecking(false);
        });
    } else {
      setChecking(false);
    }

    return () => {
      cancelled = true;
      window.removeEventListener("skilllens:unauthorized", onUnauthorized);
    };
  }, []);

  function handleAuthenticated(auth: AuthResponse) {
    storeSession(auth);
    setBootError("");
    setUser(auth.user);
    setTab(initialTab(auth.user));
  }

  async function handleLogout() {
    try {
      await api.logout();
    } catch {
      // Local tokens are cleared even if the server session has already expired.
    }
    clearSession();
    setUser(null);
    setTab("dashboard");
  }

  if (checking) {
    return (
      <div className="app-loading">
        <Spinner size={26} />
        <span>Loading workspace…</span>
      </div>
    );
  }

  if (!user) {
    return (
      <>
        {bootError && (
          <div className="boot-banner">
            <ErrorBanner message={bootError} onDismiss={() => setBootError("")} />
          </div>
        )}
        <AuthPage onAuthenticated={handleAuthenticated} />
      </>
    );
  }

  const isHr = user.role === "hr_manager";
  const isManager = user.role === "manager";
  const tabs: { id: Tab; label: string; icon: ReactNode }[] = isHr
    ? [
        { id: "hr", label: "HR insights", icon: <IconChart /> },
        { id: "catalog", label: "Catalog", icon: <IconLibrary /> },
      ]
    : isManager
      ? [{ id: "team", label: "Team", icon: <IconUser /> }]
      : [
          { id: "dashboard", label: "Dashboard", icon: <IconGrid /> },
          { id: "profile", label: "My profile", icon: <IconUser /> },
        ];

  const roleLabel = isHr ? "HR Manager" : isManager ? "Manager" : "Employee";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <button
            type="button"
            className="brand"
            onClick={() => setTab(tabs[0]?.id ?? "dashboard")}
            aria-label="SkillLens dashboard"
          >
            <LogoMark size={36} />
            <span className="brand-text">
              <strong>SkillLens</strong>
              <small>Skill gap &amp; learning</small>
            </span>
          </button>

          <nav className="nav" aria-label="Primary">
            {tabs.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`nav-btn ${tab === item.id ? "active" : ""}`}
                aria-current={tab === item.id ? "page" : undefined}
                onClick={() => setTab(item.id)}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            ))}
          </nav>

          <div className="user-area">
            <div className="user-chip">
              <span className="avatar" aria-hidden="true">
                {initialsOf(user.name)}
              </span>
              <span className="user-meta">
                <strong>{user.name}</strong>
                <small>{roleLabel}</small>
              </span>
            </div>
            <button type="button" className="btn btn-ghost btn-small" onClick={handleLogout}>
              <IconLogout size={16} />
              <span>Sign out</span>
            </button>
          </div>
        </div>
      </header>

      <main className="main" key={user.id}>
        {tab === "dashboard" && !isHr && !isManager && <Dashboard user={user} />}
        {tab === "profile" && !isHr && !isManager && (
          <ProfilePage user={user} onAnalyze={() => setTab("dashboard")} />
        )}
        {tab === "team" && isManager && <ManagerPage />}
        {tab === "hr" && isHr && <HrDashboardPage />}
        {tab === "catalog" && isHr && <CatalogPage />}
      </main>
    </div>
  );
}
