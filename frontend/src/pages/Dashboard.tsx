import { useState } from "react";
import { Link } from "react-router-dom";

import { query } from "../api";
import { useAuth } from "../auth";
import { StatRow, TrendCharts } from "../components/Charts";
import { IncidentTable } from "../components/IncidentTable";
import { Badge, Empty, ErrorText, Loading, WindowPicker } from "../components/ui";
import { plural } from "../format";
import { useApi } from "../hooks";
import type { Incident, Overview, Page, TimeWindow } from "../types";

const STATES = ["healthy", "degraded", "down", "recovering", "paused"] as const;

export default function Dashboard() {
  const { organizationId } = useAuth();
  const [window, setWindow] = useState<TimeWindow>("24h");
  const overview = useApi<Overview>(
    `/analytics/overview${query({ window, organization_id: organizationId })}`,
    15_000,
  );
  const incidents = useApi<Page<Incident>>(
    `/incidents${query({ organization_id: organizationId, limit: 5 })}`,
    15_000,
  );
  const data = overview.data;

  return (
    <>
      <div className="title-row">
        <h1>Dashboard</h1>
        <WindowPicker value={window} onChange={setWindow} />
      </div>
      <ErrorText message={overview.error} />
      {overview.loading && <Loading />}
      {data && (
        <>
          {data.monitors.total === 0 ? (
            <Empty>
              No monitors yet. <Link to="/monitors">Add your first one</Link>.
            </Empty>
          ) : (
            <div className="summary card">
              <strong>{plural(data.monitors.total, "monitor")}</strong>
              {STATES.map((state) => (
                <span key={state}>
                  <Badge status={state} /> {data.monitors[state]}
                </span>
              ))}
              <strong>{plural(data.open_incidents, "open incident")}</strong>
            </div>
          )}
          <StatRow stats={data} />
          <TrendCharts stats={data} />
        </>
      )}

      <h2>Recent incidents</h2>
      <ErrorText message={incidents.error} />
      {incidents.data &&
        (incidents.data.items.length ? (
          <IncidentTable incidents={incidents.data.items} />
        ) : (
          <Empty>No incidents. Everything has been quiet.</Empty>
        ))}
    </>
  );
}
