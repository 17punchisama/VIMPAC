import { createContext, useContext, useSyncExternalStore, type ReactNode } from 'react';
import { api as defaultApi, liveSource as defaultLive, mock as defaultMock } from './api';
import type { ApiClient, LiveSource } from './api/client';
import { connection } from './api/connection';
import type { MockHandle } from './api/mock';

export interface ApiBundle {
  api: ApiClient;
  live: LiveSource;
  mock: MockHandle | null;
}

const Ctx = createContext<ApiBundle>({ api: defaultApi, live: defaultLive, mock: defaultMock });

export function ApiProvider({ value, children }: { value: ApiBundle; children: ReactNode }) {
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useApiBundle = () => useContext(Ctx);
export const useApiClient = () => useContext(Ctx).api;

export function useConnection() {
  return useSyncExternalStore(connection.subscribe, connection.getSnapshot);
}
