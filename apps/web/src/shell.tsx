import { createContext, useContext, type ReactNode } from 'react';
import type { ApiState } from './hooks';
import { useApi } from './hooks';
import type { DeviceInfo, DeviceStatus, Machine, MachineSummary } from './api/types';
import { useAuth } from './auth';
import { Banners } from './components/Banners';
import { MockSwitcher } from './components/MockSwitcher';
import { useApiClient, useConnection } from './context';
import { machineHref, TAB_LABEL, TABS, type Route } from './lib/router';
import { StatusBadge } from './components/StatusBadge';

const POLL_MS = 5000;

interface Data {
  machines: ApiState<Machine[]>;
  summary: ApiState<MachineSummary>;
  status: ApiState<DeviceStatus>;
  device: ApiState<DeviceInfo>;
}
const DataCtx = createContext<Data | null>(null);

/** One poll for machine list, summary and device status, shared by every screen under the shell. */
export function useShellData(): Data {
  const v = useContext(DataCtx);
  if (!v) throw new Error('useShellData outside Shell');
  return v;
}

export function Shell({ route, children }: { route: Route; children: ReactNode }) {
  const api = useApiClient();
  const conn = useConnection();
  const { logout, user } = useAuth();
  const machines = useApi(() => api.listMachines(), [api], { pollMs: POLL_MS });
  const summary = useApi(() => api.machineSummary(), [api], { pollMs: POLL_MS });
  const status = useApi(() => api.deviceStatus(), [api], { pollMs: POLL_MS });
  const device = useApi(() => api.device(), [api]);
  const current = route.name === 'machine' ? machines.data?.find((m) => m.id === route.id) : undefined;
  const unknown = conn.offline;

  return (
    <DataCtx.Provider value={{ machines, summary, status, device }}>
      <header className="topbar">
        <div className="topbar__row">
          <a className="brand" href="#/">
            VIMPAC
          </a>
          <a className="btn btn--ghost" href="#/devices" aria-current={route.name === 'devices' ? 'page' : undefined}>
            อุปกรณ์ทั้งหมด
          </a>
          {current && (
            <span className="topbar__machine">
              <strong>{current.name}</strong> <StatusBadge state={current.state} />
            </span>
          )}
          <span className="topbar__spacer" />
          <span className="topbar__meta">
            โดเมน: <strong>{device.data?.domain ?? '-'}</strong>
          </span>
          <span className="chip">Sensor: {unknown || !status.data ? 'ไม่ทราบ' : status.data.sensor_ok ? 'พร้อมใช้งาน' : 'มีปัญหา'}</span>
          <span className="chip">Remote: {unknown || !status.data ? 'ไม่ทราบ' : status.data.remote_ok ? 'เชื่อมต่อแล้ว' : 'ไม่เชื่อมต่อ'}</span>
          <button type="button" className="btn btn--ghost" onClick={() => void logout()} title={user?.username}>
            ออกจากระบบ
          </button>
        </div>
        {route.name === 'machine' && (
          <nav className="tabs" aria-label="เมนูของเครื่องจักร">
            {TABS.map((t) => (
              <a key={t} className="tab" href={machineHref(route.id, t)} aria-current={route.tab === t ? 'page' : undefined}>
                {TAB_LABEL[t]}
              </a>
            ))}
          </nav>
        )}
      </header>
      <Banners offline={conn.offline} lastOkAt={conn.lastOkAt} timeSynced={status.data?.time_synced} />
      <main className="page">{children}</main>
      <MockSwitcher />
    </DataCtx.Provider>
  );
}
