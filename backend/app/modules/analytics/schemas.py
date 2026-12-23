from datetime import datetime

from pydantic import BaseModel


class SeriesPoint(BaseModel):
    time: datetime
    checks: int
    uptime_pct: float
    avg_latency_ms: float | None


class Stats(BaseModel):
    window: str
    total_checks: int
    uptime_pct: float | None  # check-based; None when there are no checks yet
    avg_latency_ms: float | None
    p95_latency_ms: float | None
    resolved_incidents: int
    mttr_seconds: float | None
    series: list[SeriesPoint]


class MonitorCounts(BaseModel):
    total: int = 0
    healthy: int = 0
    degraded: int = 0
    down: int = 0
    recovering: int = 0
    paused: int = 0


class Overview(Stats):
    monitors: MonitorCounts
    open_incidents: int
