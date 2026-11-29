import { createContext, useContext, type ReactNode } from 'react';
import { measureApi, type MeasureApi } from './api';

const Ctx = createContext<MeasureApi>(measureApi);

export function MeasureProvider({ value, children }: { value: MeasureApi; children: ReactNode }) {
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useMeasure = () => useContext(Ctx);
