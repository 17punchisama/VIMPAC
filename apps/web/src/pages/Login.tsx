import { useState, type FormEvent } from 'react';
import { ApiError } from '../api/client';
import { DEMO_PASSWORD, DEMO_USER } from '../api/mock';
import { useAuth } from '../auth';
import { Banners } from '../components/Banners';
import { MockSwitcher } from '../components/MockSwitcher';
import { useApiBundle, useConnection } from '../context';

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
      setError(
        err instanceof ApiError
          ? err.kind === 'network'
            ? 'ติดต่ออุปกรณ์ไม่ได้ ตรวจสอบการเชื่อมต่อแล้วลองใหม่'
            : err.message
          : 'เข้าสู่ระบบไม่สำเร็จ',
      );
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
          <p>เข้าสู่ระบบเพื่อดูการสั่นของเครื่องจักรทุกเครื่อง</p>
          <label className="field">
            ชื่อผู้ใช้
            <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
          </label>
          <label className="field">
            รหัสผ่าน
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          </label>
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {busy ? 'กำลังเข้าสู่ระบบ…' : 'เข้าสู่ระบบ'}
          </button>
          {mock && (
            <p className="hint">
              โหมดจำลอง: ผู้ใช้ <code>{DEMO_USER}</code> รหัสผ่าน <code>{DEMO_PASSWORD}</code>
            </p>
          )}
        </form>
      </main>
      <MockSwitcher />
    </>
  );
}
