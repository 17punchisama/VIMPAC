import { useState } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { useMeasure } from './context';
import { ErrorNote, PageHeader } from './Shell';

export function Network() {
  const measure = useMeasure();
  const net = useApi(() => measure.network(), [measure], { pollMs: 10000 });
  const [ssid, setSsid] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const run = async (fn: () => Promise<void>, okText: string) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ ok: true, text: okText });
      net.reload();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : 'Could not connect' });
    } finally {
      setBusy(false);
    }
  };

  const n = net.data;
  return (
    <>
      <PageHeader title="Network" subtitle="Connect the Pi to the factory Wi-Fi, or turn on its backup hotspot" />
      {net.error && <ErrorNote error={net.error} retry={net.reload} />}
      {!n && !net.error && <p role="status">Loading…</p>}
      {n && (
        <>
          <section className="vz-grid vz-grid--3" aria-label="Network status">
            <div className="vz-card vz-kpi">
              <span>Connected to</span>
              <strong>{n.ssid ?? 'Not connected'}</strong>
              <small className="vz-tone vz-tone--info">Wi-Fi · {n.signal}</small>
            </div>
            <div className="vz-card vz-kpi">
              <span>LAN address</span>
              <strong>{n.ip}</strong>
              <small className="vz-tone vz-tone--muted">{n.host}</small>
            </div>
            <div className="vz-card vz-kpi">
              <span>Remote access</span>
              <strong>{n.remote.connected ? 'Connected' : 'Not connected'}</strong>
              <small className="vz-tone vz-tone--muted">{n.remote.via}</small>
            </div>
          </section>

          <section className="vz-split">
            <form
              className="vz-card vz-grow vz-form"
              onSubmit={(e) => {
                e.preventDefault();
                const s = ssid;
                const p = password;
                setPassword('');
                void run(() => measure.connectWifi(s, p), `Connection to ${s} requested`);
              }}
            >
              <div>
                <h2>Connect to a new Wi-Fi</h2>
                <p className="vz-hint">The Pi remembers the network for next time</p>
              </div>
              <div className="vz-fieldset vz-fieldset--row">
                <label>
                  Wi-Fi name (SSID)
                  <input value={ssid} onChange={(e) => setSsid(e.target.value)} placeholder="Network name" autoComplete="off" />
                </label>
                <label>
                  Password
                  <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password" autoComplete="off" />
                </label>
              </div>
              <div className="vz-row">
                <button type="submit" className="vz-btn vz-btn--primary" disabled={busy || !ssid.trim() || !password}>
                  Connect
                </button>
              </div>
              {msg && (
                <p className={`vz-note ${msg.ok ? 'vz-note--info' : 'vz-note--bad'}`} role={msg.ok ? 'status' : 'alert'}>
                  {msg.text}
                </p>
              )}
              <p className="vz-note vz-note--warn">
                This page may drop while the network switches. If the connection fails, the Pi turns on the “{n.hotspot.ssid}” hotspot so you can fix it.
              </p>
            </form>

            <div className="vz-card vz-side-card">
              <h2>Pi hotspot</h2>
              <p>
                <b className="vz-mono">{n.hotspot.ssid}</b> · {n.hotspot.on ? 'On' : 'Off'}
              </p>
              <p className="vz-hint">
                Use it where there is no Wi-Fi. After turning it on, join {n.hotspot.ssid} from your phone and open {n.hotspot.ip}.
              </p>
              <button type="button" className="vz-btn" disabled={busy} onClick={() => void run(() => measure.setHotspot(!n.hotspot.on), n.hotspot.on ? 'Hotspot turned off' : 'Hotspot turned on')}>
                {n.hotspot.on ? 'Turn off hotspot' : 'Turn on hotspot'}
              </button>
            </div>
          </section>

          <section className="vz-card" aria-labelledby="vz-saved">
            <h2 id="vz-saved">Saved networks</h2>
            {n.saved.length === 0 && <p className="vz-empty">No saved networks yet</p>}
            <ul className="vz-saved-list">
              {n.saved.map((s) => (
                <li key={s.ssid}>
                  <span className="vz-mono">{s.ssid}</span>
                  <span>{s.active ? 'In use' : s.lastUsed ? `Last used ${s.lastUsed}` : ''}</span>
                  {s.active ? (
                    <b className="vz-tone vz-tone--info">Connected</b>
                  ) : (
                    <button type="button" className="vz-btn" disabled={busy} onClick={() => void run(() => measure.connectSaved(s.ssid), `Connection to ${s.ssid} requested`)}>
                      Connect
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </>
  );
}
