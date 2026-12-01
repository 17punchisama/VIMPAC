import { useState, type FormEvent } from 'react';
import { useAuth } from '../auth';
import { Banners } from '../components/Banners';
import { useApiBundle, useConnection } from '../context';
import { loginErrorMessage } from '../lib/errors';

export function Login() {
  const { login } = useAuth();
  const { mock } = useApiBundle();
  const conn = useConnection();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username, password);
    } catch (err) {
      setError(loginErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Banners offline={conn.offline} lastOkAt={conn.lastOkAt} timeSynced={undefined} />
      <main className="login">
        <form className="card login__card" onSubmit={submit}>
          <h1 className="login__logo">VIMPAC</h1>
          <p>Sign in to monitor machine vibration</p>
          <label className="field">
            Username
            <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
          </label>
          <label className="field">
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          </label>
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
          {mock && (
            <p className="hint">
              Demo mode: user <code>{mock.demo.username}</code>, password <code>{mock.demo.password}</code>
            </p>
          )}
        </form>
      </main>
    </>
  );
}
