import { useEffect, useState } from 'react';

/** Hash routing: the API serves a static bundle and needs no history-fallback rule. */
export type Route = { name: 'home' | 'history' | 'measure' | 'diagnosis' | 'collect' | 'calibration' | 'motion' | 'network' | 'settings' };

const SIMPLE: Record<string, Route['name']> = {
  '#/history': 'history',
  '#/measure': 'measure',
  '#/diagnosis': 'diagnosis',
  '#/collect': 'collect',
  '#/calibration': 'calibration',
  '#/motion': 'motion',
  '#/network': 'network',
  '#/settings': 'settings',
};

export function parseHash(hash: string): Route {
  const name = SIMPLE[hash.replace(/\/$/, '')];
  return { name: name ?? 'home' };
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const on = () => setRoute(parseHash(window.location.hash));
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return route;
}
