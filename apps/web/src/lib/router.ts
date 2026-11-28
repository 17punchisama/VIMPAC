import { useEffect, useState } from 'react';

/**
 * Hash routing: the API serves a static bundle and needs no history-fallback rule.
 *   #/            home (machine list)
 *   #/m/<id>/<tab>  overview | live | baseline | history | settings
 */
export const TABS = ['overview', 'live', 'baseline', 'history', 'settings'] as const;
export type Tab = (typeof TABS)[number];
export const TAB_LABEL: Record<Tab, string> = {
  overview: 'ภาพรวม',
  live: 'Live',
  baseline: 'Baseline',
  history: 'ประวัติ',
  settings: 'ตั้งค่า',
};

export type Route = { name: 'home' } | { name: 'machine'; id: number; tab: Tab };

export function parseHash(hash: string): Route {
  const m = /^#\/m\/(\d+)(?:\/([a-z]+))?\/?$/.exec(hash);
  if (m) {
    const tab = (TABS as readonly string[]).includes(m[2]) ? (m[2] as Tab) : 'overview';
    return { name: 'machine', id: Number(m[1]), tab };
  }
  return { name: 'home' };
}

export const machineHref = (id: number, tab: Tab = 'overview') => `#/m/${id}/${tab}`;

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const on = () => setRoute(parseHash(window.location.hash));
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return route;
}
