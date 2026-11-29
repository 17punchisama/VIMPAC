import type { ApiClient, LiveSource } from './client';
import { tracked } from './connection';
import { createMockApi, type MockHandle } from './mock';
import { SCENARIOS, type Scenario } from './mock/scenarios';
import { realApi, realLive } from './real';

/**
 * VITE_API_MODE=mock|real. Default: mock for `npm run dev`, real for `vite --mode real` and for
 * `npm run build` (the shipped static bundle talks to the API that serves it).
 */
// Written so the bundler can fold it: a production build without VITE_API_MODE=mock must not contain the mock layer.
const USE_MOCK =
  import.meta.env.VITE_API_MODE === 'mock' || (import.meta.env.VITE_API_MODE !== 'real' && import.meta.env.MODE === 'development');
export const apiMode: 'mock' | 'real' = USE_MOCK ? 'mock' : 'real';

function initialScenario(): Scenario {
  const q = typeof location !== 'undefined' ? new URLSearchParams(location.search).get('scenario') : null;
  return SCENARIOS.includes(q as Scenario) ? (q as Scenario) : 'normal';
}

export const mock: MockHandle | null =
  USE_MOCK ? createMockApi({ scenario: initialScenario(), latencyMs: 150 }) : null;

export const api: ApiClient = tracked(mock ? mock.api : realApi);
export const liveSource: LiveSource = mock ? mock.live : realLive;
