import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, query } from "../api";
import { useAuth } from "../auth";
import { MonitorForm } from "../components/MonitorForm";
import { Badge, Empty, ErrorText, Loading } from "../components/ui";
import { dateTime, milliseconds } from "../format";
import { usePaged } from "../hooks";
import type { Monitor, MonitorInput } from "../types";

export default function Monitors() {
  const { organizationId, canManage } = useAuth();
  const [search, setSearch] = useState("");
  const [state, setState] = useState("");
  const [adding, setAdding] = useState(false);
  const navigate = useNavigate();
  const monitors = usePaged<Monitor>(
    `/monitors${query({ organization_id: organizationId, q: search, state })}`,
    10_000,
  );

  const create = async (input: MonitorInput) => {
    const created = await api.post<Monitor>("/monitors", {
      ...input,
      organization_id: organizationId,
    });
    navigate(`/monitors/${created.id}`);
  };

  return (
    <>
      <div className="title-row">
        <h1>Monitors</h1>
        {canManage && !adding && (
          <button type="button" onClick={() => setAdding(true)}>
            Add monitor
          </button>
        )}
      </div>
      {adding && (
        <MonitorForm submitLabel="Create monitor" onSubmit={create} onCancel={() => setAdding(false)} />
      )}

      <div className="filters">
        <input
          placeholder="Search by name or URL"
          aria-label="Search monitors"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select aria-label="Filter by state" value={state} onChange={(e) => setState(e.target.value)}>
          <option value="">All states</option>
          <option value="healthy">Healthy</option>
          <option value="degraded">Degraded</option>
          <option value="down">Down</option>
          <option value="recovering">Recovering</option>
          <option value="paused">Paused</option>
        </select>
      </div>

      <ErrorText message={monitors.error} />
      {monitors.loading && <Loading />}
      {monitors.data && monitors.items.length === 0 && <Empty>No monitors match.</Empty>}
      {monitors.items.length > 0 && (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>State</th>
                <th>URL</th>
                <th>Last check</th>
                <th>Latency</th>
              </tr>
            </thead>
            <tbody>
              {monitors.items.map((m) => (
                <tr key={m.id}>
                  <td>
                    <Link to={`/monitors/${m.id}`}>{m.name}</Link>
                  </td>
                  <td>
                    <Badge status={m.enabled ? m.state : "paused"} />
                  </td>
                  <td className="url">{m.url}</td>
                  <td>{dateTime(m.last_checked_at)}</td>
                  <td>{milliseconds(m.last_latency_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {monitors.hasMore && (
        <button type="button" className="secondary" onClick={monitors.loadMore}>
          Load more
        </button>
      )}
    </>
  );
}
