// Workspace settings: alert addresses, members, audit history, new workspace.

import { useState, type FormEvent } from "react";

import { api } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorText } from "../components/ui";
import { dateTime } from "../format";
import { useApi } from "../hooks";
import type { AuditEntry, Channel, Member, Role } from "../types";

function useAction() {
  const [error, setError] = useState<string>();
  const run = async (action: () => Promise<unknown>) => {
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return { error, run };
}

export function NewWorkspace() {
  const { reloadMe, selectOrganization } = useAuth();
  const [name, setName] = useState("");
  const { error, run } = useAction();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    run(async () => {
      const created = await api.post<{ id: string }>("/organizations", { name });
      await reloadMe();
      selectOrganization(created.id);
      setName("");
    });
  };

  return (
    <form className="card inline" onSubmit={submit}>
      <label>
        New workspace name
        <input required value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <button type="submit">Create workspace</button>
      <ErrorText message={error} />
    </form>
  );
}

function Channels({ organizationId }: { organizationId: string }) {
  const { canManage } = useAuth();
  const channels = useApi<Channel[]>(`/notification-channels?organization_id=${organizationId}`);
  const [email, setEmail] = useState("");
  const { error, run } = useAction();

  const add = (event: FormEvent) => {
    event.preventDefault();
    run(async () => {
      await api.post("/notification-channels", {
        organization_id: organizationId,
        destination: email,
      });
      setEmail("");
      channels.reload();
    });
  };

  return (
    <section>
      <h2>Alert emails</h2>
      <ErrorText message={error ?? channels.error} />
      {channels.data?.length === 0 && <Empty>No addresses. Nobody will be told about outages.</Empty>}
      <ul className="list card">
        {channels.data?.map((c) => (
          <li key={c.id}>
            <span>{c.destination}</span>
            <span className="muted">{c.verified ? "verified" : "waiting for confirmation"}</span>
            {canManage && (
              <button
                type="button"
                className="link"
                onClick={() =>
                  run(async () => {
                    await api.delete(`/notification-channels/${c.id}`);
                    channels.reload();
                  })
                }
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {canManage && (
        <form className="inline" onSubmit={add}>
          <input
            type="email"
            required
            aria-label="Alert email"
            placeholder="team@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <button type="submit">Add address</button>
        </form>
      )}
    </section>
  );
}

function Members({ organizationId }: { organizationId: string }) {
  const { canManage, me, reloadMe } = useAuth();
  const members = useApi<Member[]>(`/organizations/${organizationId}/members`);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const { error, run } = useAction();
  const base = `/organizations/${organizationId}/members`;

  const change = (action: () => Promise<unknown>) =>
    run(async () => {
      await action();
      members.reload();
      await reloadMe();
    });

  const roleOptions = (
    <>
      <option value="viewer">viewer</option>
      <option value="admin">admin</option>
      <option value="owner">owner</option>
    </>
  );

  return (
    <section>
      <h2>Members</h2>
      <ErrorText message={error ?? members.error} />
      <ul className="list card">
        {members.data?.map((m) => (
          <li key={m.user_id}>
            <span>
              {m.name} <span className="muted">{m.email}</span>
            </span>
            {canManage ? (
              <select
                aria-label={`Role of ${m.name}`}
                value={m.role}
                onChange={(e) =>
                  change(() => api.patch(`${base}/${m.user_id}`, { role: e.target.value }))
                }
              >
                {roleOptions}
              </select>
            ) : (
              <span>{m.role}</span>
            )}
            {(canManage || m.user_id === me.id) && (
              <button
                type="button"
                className="link"
                onClick={() => change(() => api.delete(`${base}/${m.user_id}`))}
              >
                {m.user_id === me.id ? "Leave" : "Remove"}
              </button>
            )}
          </li>
        ))}
      </ul>
      {canManage && (
        <form
          className="inline"
          onSubmit={(event) => {
            event.preventDefault();
            change(async () => {
              await api.post(base, { email, role });
              setEmail("");
            });
          }}
        >
          <input
            type="email"
            required
            aria-label="Member email"
            placeholder="Email of a registered user"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {roleOptions}
          </select>
          <button type="submit">Add member</button>
        </form>
      )}
    </section>
  );
}

function AuditHistory({ organizationId }: { organizationId: string }) {
  const log = useApi<AuditEntry[]>(`/organizations/${organizationId}/audit-logs`);
  return (
    <section>
      <h2>Audit history</h2>
      <ErrorText message={log.error} />
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>When</th>
              <th>Who</th>
              <th>What</th>
            </tr>
          </thead>
          <tbody>
            {log.data?.map((entry) => (
              <tr key={entry.id}>
                <td>{dateTime(entry.created_at)}</td>
                <td>{entry.actor_name ?? "-"}</td>
                <td>{entry.action}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default function Settings() {
  const { organizationId, canManage, me } = useAuth();
  return (
    <>
      <h1>Settings</h1>
      <p className="muted">
        Signed in as {me.name} ({me.email})
      </p>
      {organizationId && (
        // key: rebuild these sections when you switch workspace
        <div key={organizationId}>
          <Channels organizationId={organizationId} />
          <Members organizationId={organizationId} />
          {canManage && <AuditHistory organizationId={organizationId} />}
        </div>
      )}
      <h2>Another workspace</h2>
      <NewWorkspace />
    </>
  );
}
