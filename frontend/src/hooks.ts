import { useCallback, useEffect, useState } from "react";

import { api } from "./api";
import type { Page } from "./types";

/**
 * Load data from the API and keep track of loading and errors.
 * `refreshMs` reloads quietly on a timer so the dashboard stays current.
 * Pass `null` as the path to load nothing.
 */
export function useApi<T>(path: string | null, refreshMs?: number) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>({
    path,
  });
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    if (!path) return;
    let cancelled = false; // ignore answers that arrive after the page changed
    const load = () =>
      api
        .get<T>(path)
        .then((data) => !cancelled && setState({ path, data }))
        .catch(
          (e: Error) =>
            !cancelled &&
            setState((old) => ({
              path,
              data: old.path === path ? old.data : undefined,
              error: e.message,
            })),
        );
    load();
    const timer = refreshMs ? window.setInterval(load, refreshMs) : undefined;
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [path, refreshMs, version]);

  // Never show data that belongs to a previous path.
  const current = state.path === path ? state : { data: undefined, error: undefined };
  return {
    data: current.data,
    error: current.error,
    loading: !!path && current.data === undefined && current.error === undefined,
    reload,
  };
}

/** Cursor pagination with a "Load more" button. */
export function usePaged<T>(path: string, refreshMs?: number) {
  const first = useApi<Page<T>>(path, refreshMs);
  const [more, setMore] = useState<{ path: string; items: T[]; cursor: string | null }>();
  const [busy, setBusy] = useState(false);
  const extra = more?.path === path ? more : undefined;
  const cursor = extra ? extra.cursor : first.data?.next_cursor;

  const loadMore = async () => {
    if (!cursor) return;
    setBusy(true);
    try {
      const separator = path.includes("?") ? "&" : "?";
      const page = await api.get<Page<T>>(
        `${path}${separator}cursor=${encodeURIComponent(cursor)}`,
      );
      setMore({ path, items: [...(extra?.items ?? []), ...page.items], cursor: page.next_cursor });
    } finally {
      setBusy(false);
    }
  };

  // Rows can move between pages when new ones arrive, so drop repeats.
  const all = [...(first.data?.items ?? []), ...(extra?.items ?? [])];
  const items = [...new Map(all.map((item) => [(item as { id: unknown }).id, item])).values()];

  const reload = () => {
    setMore(undefined);
    first.reload();
  };

  return { ...first, items, reload, loadMore, hasMore: !!cursor, loadingMore: busy };
}
