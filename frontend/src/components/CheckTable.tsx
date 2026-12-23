import { dateTime, milliseconds } from "../format";
import type { Check } from "../types";
import { Badge } from "./ui";

export function CheckTable({ checks }: { checks: Check[] }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Checked at</th>
            <th>Result</th>
            <th>Status code</th>
            <th>Latency</th>
            <th>Reason</th>
          </tr>
        </thead>
        <tbody>
          {checks.map((c) => (
            <tr key={c.id}>
              <td>
                {dateTime(c.checked_at)}
                {c.is_manual && <span className="muted"> (manual)</span>}
              </td>
              <td>
                <Badge status={c.status} />
              </td>
              <td>{c.status_code ?? "-"}</td>
              <td>{milliseconds(c.latency_ms)}</td>
              <td>{c.error_type?.replaceAll("_", " ") ?? "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
