// Pages you can use without being logged in.

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

import { api } from "../api";
import { ErrorText } from "../components/ui";

interface Message {
  message: string;
}

// Emailed links look like /reset-password#token=abc. The part after # stays in the browser.
function useHashToken(): string {
  const { hash } = useLocation();
  return new URLSearchParams(hash.slice(1)).get("token") ?? "";
}

function Shell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="auth">
      <h1>PulseOps</h1>
      <div className="card">
        <h2>{title}</h2>
        {children}
      </div>
    </main>
  );
}

function useSubmit(action: () => Promise<void>) {
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return { submit, error, busy };
}

function Field(props: {
  label: string;
  type: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete: string;
  minLength?: number;
}) {
  return (
    <label>
      {props.label}
      <input
        type={props.type}
        required
        minLength={props.minLength}
        autoComplete={props.autoComplete}
        value={props.value}
        onChange={(e) => props.onChange(e.target.value)}
      />
    </label>
  );
}

export function LoginPage({ onLogin }: { onLogin: () => Promise<void> }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { submit, error, busy } = useSubmit(async () => {
    await api.post("/auth/login", { email, password });
    await onLogin();
  });

  return (
    <Shell title="Log in">
      <form onSubmit={submit}>
        <Field label="Email" type="email" autoComplete="email" value={email} onChange={setEmail} />
        <Field
          label="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={setPassword}
        />
        <button type="submit" disabled={busy}>
          Log in
        </button>
        <ErrorText message={error} />
      </form>
      <p>
        <Link to="/register">Create an account</Link> ·{" "}
        <Link to="/forgot-password">Forgot password?</Link>
      </p>
    </Shell>
  );
}

export function RegisterPage({ onLogin }: { onLogin: () => Promise<void> }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { submit, error, busy } = useSubmit(async () => {
    await api.post("/auth/register", { name, email, password });
    await api.post("/auth/login", { email, password });
    await onLogin();
  });

  return (
    <Shell title="Create an account">
      <form onSubmit={submit}>
        <Field label="Your name" type="text" autoComplete="name" value={name} onChange={setName} />
        <Field label="Email" type="email" autoComplete="email" value={email} onChange={setEmail} />
        <Field
          label="Password (8 characters or more)"
          type="password"
          autoComplete="new-password"
          minLength={8}
          value={password}
          onChange={setPassword}
        />
        <button type="submit" disabled={busy}>
          Sign up
        </button>
        <ErrorText message={error} />
      </form>
      <p>
        <Link to="/login">I already have an account</Link>
      </p>
    </Shell>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [done, setDone] = useState<string>();
  const { submit, error, busy } = useSubmit(async () => {
    const result = await api.post<Message>("/auth/forgot-password", { email });
    setDone(result.message);
  });

  return (
    <Shell title="Reset your password">
      {done ? (
        <p>{done}</p>
      ) : (
        <form onSubmit={submit}>
          <Field label="Email" type="email" autoComplete="email" value={email} onChange={setEmail} />
          <button type="submit" disabled={busy}>
            Send reset link
          </button>
          <ErrorText message={error} />
        </form>
      )}
      <p>
        <Link to="/login">Back to log in</Link>
      </p>
    </Shell>
  );
}

export function ResetPasswordPage() {
  const token = useHashToken();
  const [password, setPassword] = useState("");
  const [done, setDone] = useState<string>();
  const { submit, error, busy } = useSubmit(async () => {
    const result = await api.post<Message>("/auth/reset-password", { token, password });
    setDone(result.message);
  });

  return (
    <Shell title="Choose a new password">
      {done ? (
        <p>{done}</p>
      ) : (
        <form onSubmit={submit}>
          <Field
            label="New password (8 characters or more)"
            type="password"
            autoComplete="new-password"
            minLength={8}
            value={password}
            onChange={setPassword}
          />
          <button type="submit" disabled={busy || !token}>
            Save password
          </button>
          <ErrorText message={token ? error : "This link has no token. Request a new one."} />
        </form>
      )}
      <p>
        <a href="/login">Go to log in</a>
      </p>
    </Shell>
  );
}

/** /verify-email and /verify-channel: send the token from the link to the API once. */
export function VerifyPage({ endpoint }: { endpoint: string }) {
  const token = useHashToken();
  const [result, setResult] = useState<string>("Checking your link…");
  const sent = useRef(false); // React runs effects twice in development; send only once

  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    api
      .post<Message>(endpoint, { token })
      .then((r) => setResult(r.message))
      .catch((e: Error) => setResult(e.message));
  }, [endpoint, token]);

  return (
    <Shell title="Email confirmation">
      <p>{result}</p>
      <p>
        <a href="/">Continue</a>
      </p>
    </Shell>
  );
}
