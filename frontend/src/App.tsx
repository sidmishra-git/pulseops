// Decides what to show: public pages, or the app once you are logged in.

import { useCallback, useEffect, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes } from "react-router-dom";

import { api, ApiError } from "./api";
import { AuthContext, type AuthValue } from "./auth";
import { ErrorText, Loading } from "./components/ui";
import {
  ForgotPasswordPage,
  LoginPage,
  RegisterPage,
  ResetPasswordPage,
  VerifyPage,
} from "./pages/AuthPages";
import Dashboard from "./pages/Dashboard";
import { IncidentList, IncidentPage } from "./pages/Incidents";
import MonitorDetail from "./pages/MonitorDetail";
import Monitors from "./pages/Monitors";
import Settings, { NewWorkspace } from "./pages/Settings";
import type { Me } from "./types";

const ORG_KEY = "pulseops.organization"; // remembers your last workspace (not a secret)
const HALF_WEEK_MS = 3.5 * 24 * 3600 * 1000;

export default function App() {
  // undefined = still finding out, null = not logged in
  const [me, setMe] = useState<Me | null>();
  const [problem, setProblem] = useState<string>();
  const [selected, setSelected] = useState(() => localStorage.getItem(ORG_KEY));

  const reloadMe = useCallback(async () => {
    try {
      const user = await api.get<Me>("/users/me");
      // Refresh the session when it is past the half way point.
      if (new Date(user.session_expires_at).getTime() - Date.now() < HALF_WEEK_MS) {
        await api.post("/auth/refresh").catch(() => undefined);
      }
      setMe(user);
      setProblem(undefined);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null);
      else setProblem((e as Error).message);
    }
  }, []);

  useEffect(() => {
    reloadMe();
  }, [reloadMe]);

  const selectOrganization = useCallback((id: string) => {
    localStorage.setItem(ORG_KEY, id);
    setSelected(id);
  }, []);

  return (
    <Routes>
      {/* These work whether or not you are logged in */}
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/verify-email" element={<VerifyPage endpoint="/auth/verify-email" />} />
      <Route
        path="/verify-channel"
        element={<VerifyPage endpoint="/notification-channels/verify" />}
      />
      <Route path="*" element={content()} />
    </Routes>
  );

  function content() {
    if (problem) return <ErrorText message={problem} />;
    if (me === undefined) return <Loading />;
    if (me === null) {
      return (
        <Routes>
          <Route path="/login" element={<LoginPage onLogin={reloadMe} />} />
          <Route path="/register" element={<RegisterPage onLogin={reloadMe} />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      );
    }
    return (
      <SignedIn
        me={me}
        selected={selected}
        onSelect={selectOrganization}
        reloadMe={reloadMe}
        onLogout={() => setMe(null)}
      />
    );
  }
}

// Declared outside App: a component defined inside another one is recreated on every
// render, which would throw away the state of every page below it.
function SignedIn(props: {
  me: Me;
  selected: string | null;
  onSelect: (id: string) => void;
  reloadMe: () => Promise<void>;
  onLogout: () => void;
}) {
  const { me } = props;
  const membership =
    me.memberships.find((m) => m.organization_id === props.selected) ?? me.memberships[0];
  const value: AuthValue = {
    me,
    organizationId: membership?.organization_id ?? null,
    role: membership?.role ?? null,
    canManage: membership?.role === "owner" || membership?.role === "admin",
    selectOrganization: props.onSelect,
    reloadMe: props.reloadMe,
    logout: async () => {
      await api.post("/auth/logout").catch(() => undefined);
      props.onLogout();
    },
  };
  return (
    <AuthContext.Provider value={value}>
      <Layout value={value} />
    </AuthContext.Provider>
  );
}

function Layout({ value }: { value: AuthValue }) {
  const { me, organizationId } = value;
  const [sent, setSent] = useState<string>();

  const resend = () =>
    api
      .post<{ message: string }>("/auth/resend-verification")
      .then((r) => setSent(r.message))
      .catch((e: Error) => setSent(e.message));

  return (
    <>
      <header>
        <Link to="/" className="brand">
          PulseOps
        </Link>
        {organizationId && (
          <>
            <nav>
              <NavLink to="/" end>
                Dashboard
              </NavLink>
              <NavLink to="/monitors">Monitors</NavLink>
              <NavLink to="/incidents">Incidents</NavLink>
              <NavLink to="/settings">Settings</NavLink>
            </nav>
            <select
              aria-label="Workspace"
              value={organizationId}
              onChange={(e) => value.selectOrganization(e.target.value)}
            >
              {me.memberships.map((m) => (
                <option key={m.organization_id} value={m.organization_id}>
                  {m.organization_name} ({m.role})
                </option>
              ))}
            </select>
          </>
        )}
        <button type="button" className="secondary" onClick={value.logout}>
          Log out
        </button>
      </header>
      {!me.is_verified && (
        <div className="banner">
          {sent ?? (
            <>
              Please verify your email to receive alerts.{" "}
              <button type="button" className="link" onClick={resend}>
                Send the email again
              </button>
              <button type="button" className="link" onClick={value.reloadMe}>
                I have verified it
              </button>
            </>
          )}
        </div>
      )}
      <main>
        {organizationId ? (
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/monitors" element={<Monitors />} />
            <Route path="/monitors/:id" element={<MonitorDetail />} />
            <Route path="/incidents" element={<IncidentList />} />
            <Route path="/incidents/:id" element={<IncidentPage />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        ) : (
          <>
            <h1>Create your first workspace</h1>
            <p>A workspace holds your monitors. You can invite teammates to it later.</p>
            <NewWorkspace />
          </>
        )}
      </main>
    </>
  );
}
