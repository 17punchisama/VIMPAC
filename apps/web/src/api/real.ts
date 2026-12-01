import { ApiError, type ApiClient, type LiveSource } from './client';
import { FORBIDDEN_ORIGIN_TEXT } from '../lib/errors';
import type { LiveFrame, Machine, MachineOverview, LatestSignal, ModelInfo } from './types';

const BASE = '/api/v1';

/** Retry-After as delta-seconds (the API sends seconds, not an HTTP date); anything else is ignored. */
function retryAfterOf(res: Response): number | undefined {
  const raw = res.headers.get('Retry-After')?.trim();
  return raw !== undefined && /^\d+$/.test(raw) ? Number(raw) : undefined;
}

/**
 * Real client. Authentication is the httpOnly session cookie set by the API
 * (ADR 0004 is still undecided: no token is ever read or stored by this code).
 */
export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(BASE + path, {
      method,
      credentials: 'same-origin',
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError('network', 0, 'Cannot reach the device');
  }
  if (!res.ok) {
    let code: string | undefined;
    let message = `Request failed (${res.status})`;
    try {
      const j = (await res.json()) as { code?: string; message?: string };
      code = j.code;
      if (j.message) message = j.message;
    } catch {
      /* body is not JSON */
    }
    if (res.status === 403 && code === 'forbidden_origin') message = FORBIDDEN_ORIGIN_TEXT;
    throw new ApiError('http', res.status, message, code, retryAfterOf(res));
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

const q = (params: Record<string, string | number | boolean | undefined>): string => {
  const e = Object.entries(params).filter(([, v]) => v !== undefined);
  return e.length ? '?' + e.map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&') : '';
};

export const realApi: ApiClient = {
  login: (username, password) => request('POST', '/auth/login', { username, password }),
  logout: () => request('POST', '/auth/logout'),
  me: () => request('GET', '/auth/me'),
  listUsers: () => request('GET', '/users'),
  createUser: (username, password) => request('POST', '/users', { username, password }),
  deleteUser: (id) => request('DELETE', `/users/${id}`),
  listMachines: () => request<Machine[]>('GET', '/machines'),
  machineSummary: () => request('GET', '/machines/summary'),
  createMachine: (name) => request<Machine>('POST', '/machines', { name }),
  activateMachine: (id) => request('POST', `/machines/${id}/activate`),
  machineOverview: (id) => request<MachineOverview>('GET', `/machines/${id}/overview`),
  device: () => request('GET', '/device'),
  deviceStatus: () => request('GET', '/device/status'),
  getSensorConfig: () => request('GET', '/sensors/config'),
  putSensorConfig: (cfg) => request('PUT', '/sensors/config', cfg),
  latestSignal: () => request<LatestSignal>('GET', '/sensors/latest'),
  anomalyScores: (id) => request('GET', `/machines/${id}/anomaly/scores`),
  events: (id, f = {}) => request('GET', `/machines/${id}/anomaly/events${q({ ...f })}`),
  markFalseAlarm: (id, eventId) => request('POST', `/machines/${id}/anomaly/events/${eventId}/mark-false-alarm`),
  async downloadRaw(id, eventId) {
    let res: Response;
    try {
      res = await fetch(`${BASE}/machines/${id}/anomaly/events/${eventId}/raw`, { credentials: 'same-origin' });
    } catch {
      throw new ApiError('network', 0, 'Cannot reach the device');
    }
    if (!res.ok) {
      const msg =
        res.status === 403
          ? FORBIDDEN_ORIGIN_TEXT
          : res.status === 404
            ? 'This event has no raw data'
            : `Download failed (${res.status})`;
      throw new ApiError('http', res.status, msg);
    }
    return {
      csv: await res.text(),
      filename: `event-${eventId}-raw.csv`,
      timeSynced: res.headers.get('X-Time-Synced') === 'true',
    };
  },
  baselineStatus: (id) => request('GET', `/machines/${id}/baseline/status`),
  baselineStart: (id) => request('POST', `/machines/${id}/baseline/start`),
  baselineStop: (id, cancel) => request('POST', `/machines/${id}/baseline/stop`, { cancel }),
  getDetector: (id) => request('GET', `/machines/${id}/detector/settings`),
  putDetector: (id, s) => request('PUT', `/machines/${id}/detector/settings`, s),
  async activeModel() {
    try {
      return await request<ModelInfo>('GET', '/models/active');
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  },
  networkStatus: () => request('GET', '/network/status'),
};

/** WebSocket /live; the session cookie is sent by the browser on upgrade. */
export const realLive: LiveSource = {
  connect(onFrame, onClose) {
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${location.host}${BASE}/live`);
    ws.onmessage = (ev) => {
      try {
        onFrame(JSON.parse(String(ev.data)) as LiveFrame);
      } catch {
        /* ignore malformed frame */
      }
    };
    ws.onclose = () => onClose();
    ws.onerror = () => ws.close();
    return { close: () => ws.close() };
  },
};
