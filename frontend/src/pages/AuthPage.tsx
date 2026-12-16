import { useState, type FormEvent } from "react";
import {
  api,
  getErrorMessage,
  type AuthResponse,
} from "../api/client";
import { ErrorBanner, Spinner } from "../components/Feedback";
import { IconChart, IconCheck, IconTarget, LogoMark } from "../components/Icons";

interface AuthPageProps {
  onAuthenticated: (auth: AuthResponse) => void;
}

type AuthMode = "login" | "register";

const DEMO = {
  employee: { email: "aarav.sharma@example.com", password: "Employee@123" },
  manager: { email: "engineering.manager@example.com", password: "Manager@123" },
  hr: { email: "hr.manager@example.com", password: "HRManager@123" },
};

export default function AuthPage({ onAuthenticated }: AuthPageProps) {
  const [mode, setMode] = useState<AuthMode>("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function switchMode(next: AuthMode) {
    setMode(next);
    setError("");
  }

  function fillDemo(kind: "employee" | "manager" | "hr") {
    setMode("login");
    setError("");
    setEmail(DEMO[kind].email);
    setPassword(DEMO[kind].password);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const auth =
        mode === "login"
          ? await api.login({ email: email.trim(), password })
          : await api.register({ name: name.trim(), email: email.trim(), password });
      onAuthenticated(auth);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-shell">
        <aside className="auth-intro">
          <div className="auth-brand">
            <LogoMark size={38} />
            <span>SkillLens</span>
          </div>
          <h1>
            From resume to role-ready.
            <br />
            Close the gap with the right course.
          </h1>
          <p className="auth-lede">Resume parsing, role-calibrated readiness, and trend-aware course matches.</p>
          <ul className="auth-points">
            <li>
              <IconTarget />
              Role-calibrated readiness
            </li>
            <li>
              <IconChart />
              Trend-aware course matches
            </li>
            <li>
              <IconCheck />
              Ranked learning path
            </li>
          </ul>
        </aside>

        <section className="auth-card card" aria-label="Account access">
          <div className="auth-tabs" role="tablist" aria-label="Account access mode">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "login"}
              className={mode === "login" ? "active" : ""}
              onClick={() => switchMode("login")}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              className={mode === "register" ? "active" : ""}
              onClick={() => switchMode("register")}
            >
              Create account
            </button>
          </div>

          <ErrorBanner message={error} onDismiss={() => setError("")} />

          <form className="form-stack" onSubmit={handleSubmit}>
            {mode === "register" && (
              <label className="field">
                <span>Full name</span>
                <input
                  type="text"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="Your name"
                  autoComplete="name"
                  minLength={2}
                  maxLength={100}
                  required
                />
              </label>
            )}

            <label className="field">
              <span>Email</span>
              <input
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@company.com"
                autoComplete="email"
                required
              />
            </label>

            <label className="field">
              <span>Password</span>
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder={mode === "register" ? "At least 8 characters" : "Your password"}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                minLength={mode === "register" ? 8 : 1}
                maxLength={72}
                required
              />
            </label>

            {mode === "register" && (
              <p className="demo-hint auth-register-note">Employee sign-up only. HR accounts are provisioned by your administrator.</p>
            )}

            <button className="btn btn-primary btn-block" type="submit" disabled={busy}>
              {busy ? (
                <>
                  <Spinner size={16} />
                  {mode === "login" ? "Signing in…" : "Creating account…"}
                </>
              ) : mode === "login" ? (
                "Sign in"
              ) : (
                "Create account"
              )}
            </button>
          </form>

          <div className="demo-box">
            <div className="demo-head">
              <span>Demo accounts</span>
              <small>Quick fill</small>
            </div>
            <div className="demo-buttons">
              <button
                type="button"
                className="btn btn-ghost btn-small"
                onClick={() => fillDemo("employee")}
              >
                <span className="demo-dot dot-emerald" />
                Employee
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-small"
                onClick={() => fillDemo("manager")}
              >
                <span className="demo-dot dot-amber" />
                Manager
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-small"
                onClick={() => fillDemo("hr")}
              >
                <span className="demo-dot dot-terracotta" />
                HR Manager
              </button>
            </div>
            <p className="demo-hint">Fills the demo email and password.</p>
          </div>
        </section>
      </div>
    </div>
  );
}
