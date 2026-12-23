// Small building blocks used by many pages.

import type { ReactNode } from "react";

import type { IncidentStatus, MonitorState, TimeWindow } from "../types";

// Colour is never the only signal: every badge also has a symbol and a word.
const BADGES: Record<string, { symbol: string; label: string; tone: string }> = {
  healthy: { symbol: "●", label: "Healthy", tone: "good" },
  degraded: { symbol: "▲", label: "Degraded", tone: "warning" },
  down: { symbol: "✕", label: "Down", tone: "critical" },
  recovering: { symbol: "↻", label: "Recovering", tone: "serious" },
  paused: { symbol: "❚❚", label: "Paused", tone: "muted" },
  open: { symbol: "✕", label: "Open", tone: "critical" },
  resolved: { symbol: "●", label: "Resolved", tone: "good" },
  closed: { symbol: "❚❚", label: "Closed", tone: "muted" },
  success: { symbol: "●", label: "Success", tone: "good" },
  failure: { symbol: "✕", label: "Failure", tone: "critical" },
};

export function Badge({
  status,
}: {
  status: MonitorState | "paused" | IncidentStatus | "success" | "failure";
}) {
  const badge = BADGES[status];
  return (
    <span className="badge">
      <span className={`dot ${badge.tone}`} aria-hidden="true">
        {badge.symbol}
      </span>
      {badge.label}
    </span>
  );
}

export const Loading = () => <p className="muted">Loading…</p>;

export const ErrorText = ({ message }: { message?: string }) =>
  message ? (
    <p className="error" role="alert">
      {message}
    </p>
  ) : null;

export const Empty = ({ children }: { children: ReactNode }) => (
  <p className="empty">{children}</p>
);

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

export function WindowPicker({
  value,
  onChange,
}: {
  value: TimeWindow;
  onChange: (value: TimeWindow) => void;
}) {
  const labels: Record<TimeWindow, string> = {
    "24h": "Last 24 hours",
    "7d": "Last 7 days",
    "30d": "Last 30 days",
  };
  return (
    <div className="segmented" role="group" aria-label="Time window">
      {(Object.keys(labels) as TimeWindow[]).map((key) => (
        <button
          key={key}
          type="button"
          aria-pressed={value === key}
          onClick={() => onChange(key)}
        >
          {labels[key]}
        </button>
      ))}
    </div>
  );
}
