import type { ApiClient, LiveSource } from './client';
import { tracked } from './connection';
import { createMockApi, type MockHandle, type Scenario, SCENARIOS } from './mock';
import { realApi, realLive } from './real';

/**
 * VITE_API_MODE=mock|real. Default: mock for `npm run dev`, real for `npm run build`
 * (the shipped static bundle talks to the API that serves it).
 */
export function resolveMode(env: { VITE_API_MODE?: string; MODE?: string }): 'mock' | 'real' {
  if (env.VITE_API_MODE === 'mock' || env.VITE_API_MODE === 'real') return env.VITE_API_MODE;
  return env.MODE === 'development' ? 'mock' : 'real';
}

export const apiMode = resolveMode(import.meta.env);

function initialScenario(): Scenario {
  const q = typeof location !== 'undefined' ? new URLSearchParams(location.search).get('scenario') : null;
  return SCENARIOS.includes(q as Scenario) ? (q as Scenario) : 'normal';
}

export const mock: MockHandle | null =
  apiMode === 'mock' ? createMockApi({ scenario: initialScenario(), latencyMs: 150 }) : null;

export const api: ApiClient = tracked(mock ? mock.api : realApi);
export const liveSource: LiveSource = mock ? mock.live : realLive;
