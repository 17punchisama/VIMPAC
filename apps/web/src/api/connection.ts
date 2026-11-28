import { ApiError, type ApiClient } from './client';

/**
 * Offline is derived by the client: the device never reports it (see DeviceStatus in openapi.yaml).
 * A failed network request marks the device unreachable; any success clears it.
 */
export interface ConnectionState {
  offline: boolean;
  lastOkAt: number | null;
}

let state: ConnectionState = { offline: false, lastOkAt: null };
const listeners = new Set<() => void>();
const unauthorizedListeners = new Set<() => void>();

function set(next: ConnectionState) {
  state = next;
  listeners.forEach((l) => l());
}

export const connection = {
  subscribe(l: () => void) {
    listeners.add(l);
    return () => listeners.delete(l);
  },
  getSnapshot: (): ConnectionState => state,
  reportOk(at = Date.now()) {
    if (state.offline || state.lastOkAt === null || at - state.lastOkAt > 500) set({ offline: false, lastOkAt: at });
  },
  reportFailure() {
    if (!state.offline) set({ ...state, offline: true });
  },
  reset() {
    set({ offline: false, lastOkAt: null });
  },
  onUnauthorized(l: () => void) {
    unauthorizedListeners.add(l);
    return () => unauthorizedListeners.delete(l);
  },
};

/** Wrap every client method so results feed the connection state and 401 notifies the auth layer. */
export function tracked(inner: ApiClient): ApiClient {
  const out = {} as Record<string, unknown>;
  for (const key of Object.keys(inner) as (keyof ApiClient)[]) {
    const fn = inner[key] as (...a: unknown[]) => Promise<unknown>;
    out[key] = async (...args: unknown[]) => {
      try {
        const r = await fn(...args);
        connection.reportOk();
        return r;
      } catch (e) {
        if (e instanceof ApiError) {
          if (e.kind === 'network') connection.reportFailure();
          else {
            connection.reportOk();
            // /auth/login answers 401 for wrong credentials: not a session expiry.
            if (e.status === 401 && key !== 'login') unauthorizedListeners.forEach((l) => l());
          }
        }
        throw e;
      }
    };
  }
  return out as unknown as ApiClient;
}
