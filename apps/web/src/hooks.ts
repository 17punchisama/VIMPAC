import { useCallback, useEffect, useRef, useState, type DependencyList } from 'react';
import { ApiError } from './api/client';

export interface ApiState<T> {
  data: T | undefined;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

/**
 * Fetch (and optionally poll). The last good data is kept when a refresh fails so the UI can keep
 * showing it under the offline banner.
 */
export function useApi<T>(
  fn: () => Promise<T>,
  deps: DependencyList,
  opts: { pollMs?: number; enabled?: boolean } = {},
): ApiState<T> {
  const { pollMs, enabled = true } = opts;
  const [data, setData] = useState<T>();
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(enabled);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const run = async () => {
      try {
        const r = await fnRef.current();
        if (!alive) return;
        setData(r);
        setError(null);
      } catch (e) {
        if (!alive) return;
        setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
      } finally {
        if (alive) {
          setLoading(false);
          if (pollMs) timer = setTimeout(run, pollMs);
        }
      }
    };
    setLoading(true);
    void run();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, pollMs, enabled, tick]);

  return { data, error, loading, reload };
}

export function errorMessage(e: unknown): string {
  return e instanceof ApiError ? e.message : 'Something went wrong. Please try again.';
}
