import { useEffect, useState, type ReactNode } from 'react';
import { useAuth } from '../auth';
import { useApi } from '../hooks';
import type { Route } from '../lib/router';
import { ApiError } from '../api/client';
import { NOT_AVAILABLE_CODE } from './api';
import { useMeasure } from './context';

type Icon = 'grid' | 'pulse' | 'clock' | 'wifi' | 'gear' | 'flask' | 'scan' | 'menu' | 'close' | 'collapse' | 'expand' | 'logout' | 'axes' | 'sliders';

const PATHS: Record<Icon, ReactNode> = {
  grid: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </>
  ),
  pulse: <polyline points="2,12 6,12 9,4 14,20 17,10 19,12 22,12" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <polyline points="12,7 12,12 15,14" />
    </>
  ),
  wifi: <path d="M5 12.5a10 10 0 0114 0M8.5 16a5 5 0 017 0M12 19.5h.01M2 9a15 15 0 0120 0" />,
  gear: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M19.1 4.9L17 7M7 17l-2.1 2.1" />
    </>
  ),
  flask: <path d="M9 3h6M10 3v6l-5 9a2 2 0 002 3h10a2 2 0 002-3l-5-9V3" />,
  scan: (
    <>
      <path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  menu: <path d="M4 6h16M4 12h16M4 18h16" />,
  close: <path d="M6 6l12 12M18 6L6 18" />,
  collapse: <path d="M11 6l-6 6 6 6M19 6l-6 6 6 6" />,
  expand: <path d="M13 6l6 6-6 6M5 6l6 6-6 6" />,
  logout: <path d="M15 4h3a2 2 0 012 2v12a2 2 0 01-2 2h-3M10 16l-4-4 4-4M6 12h10" />,
  sliders: <path d="M4 7h9M17 7h3M4 17h3M11 17h9M13 4v6M7 14v6" />,
  axes: <path d="M12 13V3M12 13l-8 5M12 13l8 5M10 5l2-2 2 2M5 15.5L4 18l2.6.4M18 15.5l2 2.5-2.6.4" />,
};

export function Icon({ name, size = 20 }: { name: Icon; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {PATHS[name]}
    </svg>
  );
}

function NavLink({ href, icon, current, children }: { href: string; icon: Icon; current: boolean; children: string }) {
  return (
    <a className="vz-nav__item" href={href} aria-current={current ? 'page' : undefined} title={children}>
      <Icon name={icon} />
      <span>{children}</span>
    </a>
  );
}

export function Shell({ route, children }: { route: Route; children: ReactNode }) {
  const measure = useMeasure();
  const { logout } = useAuth();
  const profile = useApi(() => measure.profile(), [measure]);
  const card = useApi(() => measure.deviceCard(), [measure], { pollMs: 10000 });
  const admin = profile.data?.role === 'super_admin';
  const name = route.name;
  // desktop: the menu folds into an icon rail (remembered); phone: it slides in over the page
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSED_KEY) === '1');
  const [open, setOpen] = useState(false);

  useEffect(() => setOpen(false), [name]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);
  const toggleCollapsed = () =>
    setCollapsed((c) => {
      localStorage.setItem(COLLAPSED_KEY, c ? '0' : '1');
      return !c;
    });

  return (
    <div className={`vz${collapsed ? ' vz--collapsed' : ''}${open ? ' vz--nav-open' : ''}`}>
      <div className="vz-frame">
        <header className="vz-topbar">
          <button type="button" className="vz-icon-btn" aria-label="Open menu" aria-expanded={open} aria-controls="vz-side" onClick={() => setOpen(true)}>
            <Icon name="menu" />
          </button>
          <Brand />
        </header>
        <div className="vz-backdrop" aria-hidden="true" onClick={() => setOpen(false)} />
        <aside className="vz-side" id="vz-side" aria-label="Menu">
          <div className="vz-side__top">
            <Brand />
            <button
              type="button"
              className="vz-icon-btn vz-side__fold"
              aria-label={collapsed ? 'Expand menu' : 'Collapse menu'}
              aria-expanded={!collapsed}
              aria-controls="vz-side"
              title={collapsed ? 'Expand menu' : 'Collapse menu'}
              onClick={toggleCollapsed}
            >
              <Icon name={collapsed ? 'expand' : 'collapse'} />
            </button>
            <button type="button" className="vz-icon-btn vz-side__close" aria-label="Close menu" onClick={() => setOpen(false)}>
              <Icon name="close" />
            </button>
          </div>

          <div className="vz-user">
            <span className="vz-avatar" aria-hidden="true">{profile.data?.initials ?? '··'}</span>
            <div className="vz-user__who">
              <strong>{profile.data?.displayName ?? 'Loading…'}</strong>
              <small>{admin ? 'Super admin' : 'User'}</small>
            </div>
            <button type="button" className="vz-link vz-user__out" onClick={() => void logout()} title="Sign out">
              <Icon name="logout" size={18} />
              <span>Sign out</span>
            </button>
          </div>

          <div>
            <p className="vz-nav__title">Main</p>
            <nav className="vz-nav" aria-label="Main">
              <NavLink href="#/" icon="grid" current={name === 'home'}>Dashboard</NavLink>
              <NavLink href="#/measure" icon="pulse" current={name === 'measure'}>Measure &amp; ISO</NavLink>
              <NavLink href="#/diagnosis" icon="scan" current={name === 'diagnosis'}>Fault diagnosis</NavLink>
              <NavLink href="#/history" icon="clock" current={name === 'history'}>Measurement history</NavLink>
              {admin && (
                <NavLink href="#/collect" icon="flask" current={name === 'collect'}>Data collection</NavLink>
              )}
              {admin && (
                <NavLink href="#/motion" icon="axes" current={name === 'motion'}>6-axis motion</NavLink>
              )}
              {admin && (
                <NavLink href="#/calibration" icon="sliders" current={name === 'calibration'}>Calibration</NavLink>
              )}
            </nav>
          </div>
          <div>
            <p className="vz-nav__title">System</p>
            <nav className="vz-nav" aria-label="System">
              <NavLink href="#/network" icon="wifi" current={name === 'network'}>Network</NavLink>
              <NavLink href="#/settings" icon="gear" current={name === 'settings'}>Settings</NavLink>
            </nav>
          </div>

          <div className="vz-device" role="status" title={card.data ? card.data.sensorText : undefined}>
            <strong>{card.data?.name ?? 'VIMPAC'}</strong>
            {card.data ? (
              <>
                <span className="vz-device__row">
                  <i className={`vz-dot ${card.data.sensorOk ? 'vz-dot--ok' : 'vz-dot--bad'}`} aria-hidden="true" />
                  {card.data.sensorText}
                </span>
                <small>Wi-Fi {card.data.wifi} · {card.data.ip}</small>
              </>
            ) : (
              <small>{card.error ? 'Cannot reach the device' : 'Loading…'}</small>
            )}
          </div>
        </aside>
        <main className="vz-main">{children}</main>
      </div>
    </div>
  );
}

const COLLAPSED_KEY = 'vz.menuCollapsed';

function Brand() {
  return (
    <a className="vz-brand" href="#/">
      <svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true">
        <rect width="36" height="36" rx="9" fill="#1F5BFF" />
        <path d="M7 18c2.5-7 5-7 7.5 0s5 7 7.5 0" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" />
        <circle cx="28" cy="11" r="3" fill="#C9A227" />
      </svg>
      <span>
        <strong>VIMPAC</strong>
        <small>Vibration Monitoring</small>
      </span>
    </a>
  );
}

/** Shows why a request failed; a missing API is reported as such, not as a generic error. */
export function ErrorNote({ error, retry }: { error: ApiError; retry?: () => void }) {
  const missing = error.code === NOT_AVAILABLE_CODE;
  return (
    <div className={`vz-note ${missing ? 'vz-note--info' : 'vz-note--bad'}`} role={missing ? 'status' : 'alert'}>
      <span>
        {missing
          ? 'The device has no data for this section yet (the API does not support it). It will appear once the API is ready.'
          : error.kind === 'network'
            ? 'Cannot reach the device'
            : error.message}
      </span>
      {retry && !missing && (
        <button type="button" className="vz-btn" onClick={retry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function PageHeader({ title, subtitle, children }: { title: string; subtitle: string; children?: ReactNode }) {
  return (
    <header className="vz-head">
      <div>
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      {children && <div className="vz-head__actions">{children}</div>}
    </header>
  );
}
