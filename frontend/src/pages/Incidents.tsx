import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { query } from "../api";
import { useAuth } from "../auth";
import { CheckTable } from "../components/CheckTable";
import { IncidentTable } from "../components/IncidentTable";
import { Badge, Empty, ErrorText, Loading, Stat } from "../components/ui";
import { between, dateTime } from "../format";
import { useApi, usePaged } from "../hooks";
import type { Incident, IncidentDetail } from "../types";

export function IncidentList() {
  const { organizationId } = useAuth();
  const [status, setStatus] = useState("");
  const incidents = usePaged<Incident>(
    `/incidents${query({ organization_id: organizationId, status })}`,
    10_000,
  );

  return (
    <>
      <h1>Incidents</h1>
      <div className="filters">
        <select aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All incidents</option>
          <option value="open">Open</option>
          <option value="resolved">Resolved</option>
          <option value="closed">Closed (paused or deleted)</option>
        </select>
      </div>
      <ErrorText message={incidents.error} />
      {incidents.loading && <Loading />}
      {incidents.data && incidents.items.length === 0 && <Empty>No incidents found.</Empty>}
      {incidents.items.length > 0 && <IncidentTable incidents={incidents.items} />}
      {incidents.hasMore && (
        <button type="button" className="secondary" onClick={incidents.loadMore}>
          Load more
        </button>
      )}
    </>
  );
}

export function IncidentPage() {
  const { id } = useParams();
  const { data, error, loading } = useApi<IncidentDetail>(`/incidents/${id}`, 10_000);

  if (loading) return <Loading />;
  if (!data) return <ErrorText message={error} />;

  // The timeline: what happened, in order.
  const timeline = [
    { time: data.started_at, text: "First failed check" },
    ...data.alerts
      .filter((a) => a.sent_at)
      .map((a) => ({ time: a.sent_at!, text: `${a.event_type} email sent to ${a.destination}` })),
    ...(data.resolved_at
      ? [{ time: data.resolved_at, text: data.status === "resolved" ? "Recovered" : "Closed" }]
      : []),
  ].sort((a, b) => a.time.localeCompare(b.time));

  return (
    <>
      <div className="title-row">
        <h1>
          Incident: <Link to={`/monitors/${data.monitor_id}`}>{data.monitor_name}</Link>
        </h1>
        <Badge status={data.status} />
      </div>
      <div className="stats">
        <Stat label="Started" value={dateTime(data.started_at)} />
        <Stat label="Ended" value={dateTime(data.resolved_at)} />
        <Stat label="Duration" value={between(data.started_at, data.resolved_at)} />
        <Stat label="Failed checks" value={data.failure_count} />
      </div>

      <h2>Timeline</h2>
      <ol className="timeline card">
        {timeline.map((entry, index) => (
          <li key={index}>
            <time>{dateTime(entry.time)}</time> {entry.text}
          </li>
        ))}
      </ol>

      <h2>Alert emails</h2>
      {data.alerts.length === 0 ? (
        <Empty>No alerts. Add a verified alert email in Settings.</Empty>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Type</th>
                <th>To</th>
                <th>Delivery</th>
                <th>Attempts</th>
              </tr>
            </thead>
            <tbody>
              {data.alerts.map((a) => (
                <tr key={`${a.event_type}-${a.destination}`}>
                  <td>{a.event_type}</td>
                  <td>{a.destination}</td>
                  <td>{a.delivery_status}</td>
                  <td>{a.attempt_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Checks during the incident</h2>
      <CheckTable checks={data.checks} />
    </>
  );
}
