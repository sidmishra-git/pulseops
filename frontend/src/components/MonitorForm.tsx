// Used both to create a monitor and to edit one.

import { useState, type FormEvent } from "react";

import type { MonitorInput } from "../types";
import { ErrorText } from "./ui";

const DEFAULTS: MonitorInput = {
  name: "",
  url: "https://",
  method: "GET",
  interval_sec: 60,
  timeout_sec: 10,
  expected_status: 200,
};

export function MonitorForm({
  initial = DEFAULTS,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial?: MonitorInput;
  submitLabel: string;
  onSubmit: (value: MonitorInput) => Promise<void>;
  onCancel: () => void;
}) {
  const [form, setForm] = useState<MonitorInput>(initial);
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof MonitorInput>(key: K, value: MonitorInput[K]) =>
    setForm((old) => ({ ...old, [key]: value }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      await onSubmit(form);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const numberField = (
    label: string,
    key: "interval_sec" | "timeout_sec" | "expected_status",
  ) => (
    <label>
      {label}
      <input
        type="number"
        required
        value={form[key]}
        onChange={(e) => set(key, Number(e.target.value))}
      />
    </label>
  );

  return (
    <form className="card form-grid" onSubmit={submit}>
      <label>
        Name
        <input required maxLength={100} value={form.name} onChange={(e) => set("name", e.target.value)} />
      </label>
      <label className="wide">
        URL to check
        <input required value={form.url} onChange={(e) => set("url", e.target.value)} />
      </label>
      <label>
        Method
        <select
          value={form.method}
          onChange={(e) => set("method", e.target.value as MonitorInput["method"])}
        >
          <option>GET</option>
          <option>HEAD</option>
        </select>
      </label>
      {numberField("Check every (seconds)", "interval_sec")}
      {numberField("Timeout (seconds)", "timeout_sec")}
      {numberField("Expected status code", "expected_status")}
      <div className="wide actions">
        <button type="submit" disabled={busy}>
          {busy ? "Saving…" : submitLabel}
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancel
        </button>
        <ErrorText message={error} />
      </div>
    </form>
  );
}
