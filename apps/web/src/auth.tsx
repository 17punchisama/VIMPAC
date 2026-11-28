import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError } from './api/client';
import { connection } from './api/connection';
import type { User } from './api/types';
import { useApiClient } from './context';

/**
 * The session lives in an httpOnly cookie managed by the browser/API (ADR 0004 undecided, but a token
 * is never put in localStorage or sessionStorage). This layer only knows "who am I" from /auth/me.
 */
export type AuthStatus = 'loading' | 'anon' | 'authed' | 'unreachable';

interface AuthValue {
  status: AuthStatus;
  user: User | null;
  login(username: string, password: string): Promise<void>;
  logout(): Promise<void>;
  retry(): void;
}

const AuthCtx = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const api = useApiClient();
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [user, setUser] = useState<User | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let alive = true;
    setStatus('loading');
    api
      .me()
      .then((u) => {
        if (!alive) return;
        setUser(u);
        setStatus('authed');
      })
      .catch((e) => {
        if (!alive) return;
        setUser(null);
        setStatus(e instanceof ApiError && e.kind === 'network' ? 'unreachable' : 'anon');
      });
    return () => {
      alive = false;
    };
  }, [api, attempt]);

  // Any later 401 (expired session) sends the user back to the login screen.
  useEffect(() => {
    const off = connection.onUnauthorized(() => {
      setUser(null);
      setStatus('anon');
    });
    return () => {
      off();
    };
  }, []);

  const login = useCallback(
    async (username: string, password: string) => {
      await api.login(username, password);
      setUser(await api.me());
      setStatus('authed');
    },
    [api],
  );

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setUser(null);
      setStatus('anon');
      window.location.hash = '#/';
    }
  }, [api]);

  const retry = useCallback(() => setAttempt((a) => a + 1), []);
  const value = useMemo(() => ({ status, user, login, logout, retry }), [status, user, login, logout, retry]);
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

export function useAuth(): AuthValue {
  const v = useContext(AuthCtx);
  if (!v) throw new Error('useAuth outside AuthProvider');
  return v;
}
