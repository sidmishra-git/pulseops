export function dateTime(value: string | null): string {
  if (!value) return "-";
  return new Date(value).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function duration(seconds: number | null): string {
  if (seconds === null) return "-";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} m ${Math.round(seconds % 60)} s`;
  return `${Math.floor(seconds / 3600)} h ${Math.floor((seconds % 3600) / 60)} m`;
}

export function between(start: string, end: string | null): string {
  const finish = end ? new Date(end).getTime() : Date.now();
  return duration(Math.max((finish - new Date(start).getTime()) / 1000, 0));
}

export const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

export const percent = (value: number | null) => (value === null ? "-" : `${value}%`);

export const milliseconds = (value: number | null) =>
  value === null ? "-" : `${Math.round(value)} ms`;
