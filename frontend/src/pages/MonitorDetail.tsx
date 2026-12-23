import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { api } from "../api";
import { useAuth } from "../auth";
import { StatRow, TrendCharts } from "../components/Charts";
import { CheckTable } from "../components/CheckTable";
import { IncidentTable } from "../components/IncidentTable";
import { MonitorForm } from "../components/MonitorForm";
import { Badge, Empty, ErrorText, Loading, WindowPicker } from "../components/ui";
import { useApi, usePaged } from "../hooks";
import type { Check, Incident, Monitor, MonitorInput, Page, Stats, TimeWindow } from "../types";

export default function MonitorDetail() {
  const { id } = useParams();
  const { me } = useAuth();
  const navigate = useNavigate();
  const [window, setWindow] = useState<TimeWindow>("24h");
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState<string>();
  const [error, setError] = useState<string>();

  const monitor = useApi<Monitor>(`/monitors/${id}`, 5_000);
  const stats = useApi<Stats>(`/monitors/${id}/analytics?window=${window}`, 15_000);
  const checks = usePaged<Check>(`/monitors/${id}/checks`, 5_000);
  const incidents = useApi<Page<Incident>>(`/incidents?monitor_id=${id}&limit=10`, 10_000);

  if (monitor.loading) return <Loading />;
  const m = monitor.data;
  if (!m) return <ErrorText message={monitor.error} />;

  // Use the role in THIS monitor's workspace, which may differ from the selected one.
  const role = me.memberships.find((x) => x.organization_id === m.organization_id)?.role;
  const canManage = role === "owner" || role === "admin";

  const run = async (action: () => Promise<unknown>, message?: string) => {
    setError(undefined);
    setNotice(undefined);
    try {
      await action();
      setNotice(message);
      monitor.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const save = async (input: MonitorInput) => {
    await api.patch(`/monitors/${m.id}`, input);
    setEditing(false);
    monitor.reload();
  };

  const remove = () => {
    if (!globalThis.confirm(`Delete "${m.name}"? It stops being checked.`)) return;
    run(async () => {
      await api.delete(`/monitors/${m.id}`);
      navigate("/monitors");
    });
  };

  return (
    <>
      <div className="title-row">
        <h1>{m.name}</h1>
        <Badge status={m.enabled ? m.state : "paused"} />
      </div>
      <p className="muted url">
        {m.method} {m.url} · every {m.interval_sec} s · timeout {m.timeout_sec} s · expects{" "}
        {m.expected_status}
      </p>

      {canManage && !editing && (
        <div className="actions">
          <button
            type="button"
            onClick={() =>
              run(() => api.post(`/monitors/${m.id}/check`), "Check queued. Watch the history below.")
            }
          >
            Check now
          </button>
          <button type="button" className="secondary" onClick={() => setEditing(true)}>
            Edit
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => run(() => api.patch(`/monitors/${m.id}`, { enabled: !m.enabled }))}
          >
            {m.enabled ? "Pause" : "Resume"}
          </button>
          <button type="button" className="danger" onClick={remove}>
            Delete
          </button>
        </div>
      )}
      {notice && <p className="notice">{notice}</p>}
      <ErrorText message={error} />
      {editing && (
        <MonitorForm
          initial={{
            name: m.name,
            url: m.url,
            method: m.method,
            interval_sec: m.interval_sec,
            timeout_sec: m.timeout_sec,
            expected_status: m.expected_status,
          }}
          submitLabel="Save changes"
          onSubmit={save}
          onCancel={() => setEditing(false)}
        />
      )}

      <div className="title-row">
        <h2>Trends</h2>
        <WindowPicker value={window} onChange={setWindow} />
      </div>
      <ErrorText message={stats.error} />
      {stats.data && (
        <>
          <StatRow stats={stats.data} />
          <TrendCharts stats={stats.data} />
        </>
      )}

      <h2>Incidents</h2>
      {incidents.data &&
        (incidents.data.items.length ? (
          <IncidentTable incidents={incidents.data.items} />
        ) : (
          <Empty>No incidents for this monitor.</Empty>
        ))}

      <h2>Check history</h2>
      <ErrorText message={checks.error} />
      {checks.items.length ? <CheckTable checks={checks.items} /> : <Empty>No checks yet.</Empty>}
      {checks.hasMore && (
        <button type="button" className="secondary" onClick={checks.loadMore}>
          Load older checks
        </button>
      )}
    </>
  );
}
