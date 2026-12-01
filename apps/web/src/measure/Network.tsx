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
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : 'เชื่อมต่อไม่สำเร็จ' });
    } finally {
      setBusy(false);
    }
  };

  const n = net.data;
  return (
    <>
      <PageHeader title="เครือข่าย" subtitle="เชื่อม Pi กับ Wi-Fi ของโรงงาน หรือเปิด hotspot สำรอง" />
      {net.error && <ErrorNote error={net.error} retry={net.reload} />}
      {!n && !net.error && <p role="status">กำลังโหลด…</p>}
      {n && (
        <>
          <section className="vz-grid vz-grid--3" aria-label="สถานะเครือข่าย">
            <div className="vz-card vz-kpi">
              <span>เชื่อมต่ออยู่กับ</span>
              <strong>{n.ssid ?? 'ไม่ได้เชื่อมต่อ'}</strong>
              <small className="vz-tone vz-tone--info">Wi-Fi · {n.signal}</small>
            </div>
            <div className="vz-card vz-kpi">
              <span>ที่อยู่ในวงแลน</span>
              <strong>{n.ip}</strong>
              <small className="vz-tone vz-tone--muted">{n.host}</small>
            </div>
            <div className="vz-card vz-kpi">
              <span>เข้าจากภายนอก</span>
              <strong>{n.remote.connected ? 'เชื่อมต่อแล้ว' : 'ไม่เชื่อมต่อ'}</strong>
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
                void run(() => measure.connectWifi(s, p), `ส่งคำสั่งเชื่อม ${s} แล้ว`);
              }}
            >
              <div>
                <h2>เชื่อม Wi-Fi ใหม่</h2>
                <p className="vz-hint">ระบบจำเครือข่ายไว้ใช้ครั้งต่อไป</p>
              </div>
              <div className="vz-fieldset vz-fieldset--row">
                <label>
                  ชื่อ Wi-Fi (SSID)
                  <input value={ssid} onChange={(e) => setSsid(e.target.value)} placeholder="กรอกชื่อเครือข่าย" autoComplete="off" />
                </label>
                <label>
                  รหัสผ่าน
                  <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="กรอกรหัสผ่าน" autoComplete="off" />
                </label>
              </div>
              <div className="vz-row">
                <button type="submit" className="vz-btn vz-btn--primary" disabled={busy || !ssid.trim() || !password}>
                  เชื่อมต่อ
                </button>
              </div>
              {msg && (
                <p className={`vz-note ${msg.ok ? 'vz-note--info' : 'vz-note--bad'}`} role={msg.ok ? 'status' : 'alert'}>
                  {msg.text}
                </p>
              )}
              <p className="vz-note vz-note--warn">
                หน้านี้อาจหลุดชั่วคราวขณะสลับเครือข่าย ถ้าเชื่อมไม่ได้ Pi จะเปิด hotspot “{n.hotspot.ssid}” ให้เข้ามาแก้ไข
              </p>
            </form>

            <div className="vz-card vz-side-card">
              <h2>Hotspot ของ Pi</h2>
              <p>
                <b className="vz-mono">{n.hotspot.ssid}</b> · {n.hotspot.on ? 'เปิดอยู่' : 'ปิดอยู่'}
              </p>
              <p className="vz-hint">
                ใช้เมื่ออยู่ในพื้นที่ไม่มี Wi-Fi หลังเปิดแล้วให้มือถือเชื่อม {n.hotspot.ssid} แล้วเข้า {n.hotspot.ip}
              </p>
              <button type="button" className="vz-btn" disabled={busy} onClick={() => void run(() => measure.setHotspot(!n.hotspot.on), n.hotspot.on ? 'ปิด hotspot แล้ว' : 'เปิด hotspot แล้ว')}>
                {n.hotspot.on ? 'ปิด hotspot' : 'เปิด hotspot'}
              </button>
            </div>
          </section>

          <section className="vz-card" aria-labelledby="vz-saved">
            <h2 id="vz-saved">เครือข่ายที่บันทึกไว้</h2>
            {n.saved.length === 0 && <p className="vz-empty">ยังไม่มีเครือข่ายที่บันทึกไว้</p>}
            <ul className="vz-saved-list">
              {n.saved.map((s) => (
                <li key={s.ssid}>
                  <span className="vz-mono">{s.ssid}</span>
                  <span>{s.active ? 'ใช้งานอยู่' : s.lastUsed ? `ใช้ล่าสุด ${s.lastUsed}` : ''}</span>
                  {s.active ? (
                    <b className="vz-tone vz-tone--info">เชื่อมต่อแล้ว</b>
                  ) : (
                    <button type="button" className="vz-btn" disabled={busy} onClick={() => void run(() => measure.connectSaved(s.ssid), `ส่งคำสั่งเชื่อม ${s.ssid} แล้ว`)}>
                      เชื่อมต่อ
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
