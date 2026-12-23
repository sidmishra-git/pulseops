// Trend charts for one time window: latency and success rate.
// Each chart has one series and its own scale, so no legend is needed.

import { useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { dateTime, milliseconds, percent, plural } from "../format";
import type { Stats, TimeWindow } from "../types";
import { Empty, Stat } from "./ui";

const SERIES = "#257de0";
const GRID = "#e7e7e7";
const AXIS = { stroke: "#c2c2c2", tick: { fill: "#666666", fontSize: 12 } };

function axisLabel(window: TimeWindow) {
  return (value: number) =>
    new Date(value).toLocaleString(
      undefined,
      window === "24h" ? { hour: "2-digit", minute: "2-digit" } : { month: "short", day: "numeric" },
    );
}

export function StatRow({ stats }: { stats: Stats }) {
  return (
    <div className="stats">
      <Stat
        label="Uptime (check-based)"
        value={percent(stats.uptime_pct)}
        hint={plural(stats.total_checks, "scheduled check")}
      />
      <Stat label="Average latency" value={milliseconds(stats.avg_latency_ms)} />
      <Stat
        label="p95 latency"
        value={milliseconds(stats.p95_latency_ms)}
        hint="95% of successful checks were faster"
      />
      <Stat
        label="Mean time to recovery"
        value={
          stats.mttr_seconds === null ? "-" : `${(stats.mttr_seconds / 60).toFixed(1)} min`
        }
        hint={plural(stats.resolved_incidents, "resolved incident")}
      />
    </div>
  );
}

export function TrendCharts({ stats }: { stats: Stats }) {
  const [asTable, setAsTable] = useState(false);
  const data = stats.series.map((p) => ({ ...p, t: new Date(p.time).getTime() }));
  if (data.length === 0) {
    return <Empty>No scheduled checks in this window yet. Results appear after the first run.</Empty>;
  }

  if (asTable) {
    return (
      <div className="card">
        <button type="button" className="link" onClick={() => setAsTable(false)}>
          Show charts
        </button>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Checks</th>
                <th>Uptime</th>
                <th>Average latency</th>
              </tr>
            </thead>
            <tbody>
              {data.map((p) => (
                <tr key={p.t}>
                  <td>{dateTime(p.time)}</td>
                  <td>{p.checks}</td>
                  <td>{percent(p.uptime_pct)}</td>
                  <td>{milliseconds(p.avg_latency_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  const xAxis = (
    <XAxis
      dataKey="t"
      type="number"
      scale="time"
      domain={["dataMin", "dataMax"]}
      tickFormatter={axisLabel(stats.window)}
      padding={{ left: 8, right: 8 }}
      minTickGap={40}
      {...AXIS}
    />
  );
  // Show dots while there are few points; a single point would otherwise be invisible.
  const dot = data.length < 30 ? { r: 4, fill: SERIES, stroke: "#fff" } : false;
  const tooltip = (unit: string, name: string) => (
    <Tooltip
      labelFormatter={(value) => dateTime(new Date(Number(value)).toISOString())}
      formatter={(value) => [`${value}${unit}`, name]}
    />
  );

  return (
    <>
      <div className="charts">
        <figure className="card">
          <figcaption>Average latency of successful checks (ms)</figcaption>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={data}>
              <CartesianGrid stroke={GRID} vertical={false} />
              {xAxis}
              <YAxis width={48} domain={[0, (max: number) => Math.ceil(max * 1.2)]} {...AXIS} />
              {tooltip(" ms", "Latency")}
              <Line
                dataKey="avg_latency_ms"
                stroke={SERIES}
                strokeWidth={2}
                dot={dot}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </figure>
        <figure className="card">
          <figcaption>Successful checks (%)</figcaption>
          <ResponsiveContainer width="100%" height={220}>
            <AreaChart data={data}>
              <CartesianGrid stroke={GRID} vertical={false} />
              {xAxis}
              <YAxis width={40} domain={[0, 100]} {...AXIS} />
              {tooltip("%", "Uptime")}
              <Area
                dataKey="uptime_pct"
                stroke={SERIES}
                strokeWidth={2}
                fill={SERIES}
                fillOpacity={0.1}
                dot={dot}
                isAnimationActive={false}
              />
            </AreaChart>
          </ResponsiveContainer>
        </figure>
      </div>
      <button type="button" className="link" onClick={() => setAsTable(true)}>
        Show as table
      </button>
    </>
  );
}
