import { Link } from "react-router-dom";

import { between, dateTime } from "../format";
import type { Incident } from "../types";
import { Badge } from "./ui";

export function IncidentTable({ incidents }: { incidents: Incident[] }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Monitor</th>
            <th>Status</th>
            <th>Started</th>
            <th>Ended</th>
            <th>Duration</th>
          </tr>
        </thead>
        <tbody>
          {incidents.map((i) => (
            <tr key={i.id}>
              <td>
                <Link to={`/incidents/${i.id}`}>{i.monitor_name}</Link>
              </td>
              <td>
                <Badge status={i.status} />
              </td>
              <td>{dateTime(i.started_at)}</td>
              <td>{dateTime(i.resolved_at)}</td>
              <td>{between(i.started_at, i.resolved_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
