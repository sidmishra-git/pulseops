// The shapes the API returns. They mirror the Pydantic schemas in the backend.
// If you change a schema there, change it here and TypeScript will show what breaks.

export type Role = "owner" | "admin" | "viewer";
export type MonitorState = "healthy" | "degraded" | "down" | "recovering";
export type IncidentStatus = "open" | "resolved" | "closed";
export type TimeWindow = "24h" | "7d" | "30d";

export interface Me {
  id: string;
  email: string;
  name: string;
  is_verified: boolean;
  session_expires_at: string;
  memberships: { organization_id: string; organization_name: string; role: Role }[];
}

export interface Monitor {
  id: string;
  organization_id: string;
  name: string;
  url: string;
  method: "GET" | "HEAD";
  interval_sec: number;
  timeout_sec: number;
  expected_status: number;
  enabled: boolean;
  state: MonitorState;
  last_checked_at: string | null;
  last_latency_ms: number | null;
}

export type MonitorInput = Pick<
  Monitor,
  "name" | "url" | "method" | "interval_sec" | "timeout_sec" | "expected_status"
>;

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface Check {
  id: number;
  checked_at: string;
  status: "success" | "failure";
  status_code: number | null;
  latency_ms: number | null;
  error_type: string | null;
  is_manual: boolean;
}

export interface Incident {
  id: string;
  monitor_id: string;
  monitor_name: string;
  status: IncidentStatus;
  started_at: string;
  resolved_at: string | null;
  failure_count: number;
  recovery_count: number;
}

export interface IncidentDetail extends Incident {
  alerts: {
    event_type: "outage" | "recovery";
    destination: string;
    delivery_status: "pending" | "sending" | "sent" | "failed";
    attempt_count: number;
    sent_at: string | null;
  }[];
  checks: Check[];
}

export interface SeriesPoint {
  time: string;
  checks: number;
  uptime_pct: number;
  avg_latency_ms: number | null;
}

export interface Stats {
  window: TimeWindow;
  total_checks: number;
  uptime_pct: number | null;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  resolved_incidents: number;
  mttr_seconds: number | null;
  series: SeriesPoint[];
}

export interface Overview extends Stats {
  monitors: Record<MonitorState | "paused" | "total", number>;
  open_incidents: number;
}

export interface Member {
  user_id: string;
  email: string;
  name: string;
  role: Role;
}

export interface Channel {
  id: string;
  destination: string;
  verified: boolean;
}

export interface AuditEntry {
  id: string;
  action: string;
  actor_name: string | null;
  created_at: string;
}
