import { useEffect, useState, type FormEvent } from 'react';
import type { SensorConfig } from '../api/types';
import { useApiClient } from '../context';
import { errorMessage, useApi } from '../hooks';
import { formatDateTime } from '../lib/format';

type SubTab = 'sensor' | 'users' | 'network';
const SUB_LABEL: Record<SubTab, string> = { sensor: 'Sensor', users: 'ผู้ใช้', network: 'เครือข่าย' };
// Allowed values are TBD until confirmed on the Pi (docs/requests.md); the UI offers a conservative list.
const SAMPLE_RATES = [100, 200, 500, 1000];
const RANGES = [2, 4, 8, 16];

function SensorTab() {
  const api = useApiClient();
  const cfg = useApi(() => api.getSensorConfig(), [api]);
  const [draft, setDraft] = useState<SensorConfig | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    if (cfg.data) setDraft(cfg.data);
  }, [cfg.data]);
  if (!draft) return <p>{cfg.error ? cfg.error.message : 'กำลังโหลด…'}</p>;
  const save = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api.putSensorConfig(draft);
      setMsg({ ok: true, text: 'บันทึกแล้ว (เริ่มรอบบันทึกข้อมูลใหม่)' });
    } catch (err) {
      setMsg({ ok: false, text: errorMessage(err) });
    }
  };
  return (
    <form className="card form" onSubmit={save}>
      <label className="field">
        ความถี่สุ่มตัวอย่าง (sample rate)
        <select value={draft.sample_rate_hz} onChange={(e) => setDraft({ ...draft, sample_rate_hz: Number(e.target.value) })}>
          {SAMPLE_RATES.map((r) => (
            <option key={r} value={r}>
              {r} Hz
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        ช่วงวัด
        <select value={draft.range_g} onChange={(e) => setDraft({ ...draft, range_g: Number(e.target.value) as SensorConfig['range_g'] })}>
          {RANGES.map((r) => (
            <option key={r} value={r}>
              ±{r} g
            </option>
          ))}
        </select>
      </label>
      <p className="notice notice--warn">
        ค่าเหล่านี้กำหนดความถี่สูงสุดที่ตรวจจับได้ (ครึ่งหนึ่งของ sample rate) และ MPU6050 มีข้อจำกัดด้าน bandwidth ประมาณ 260 Hz
        การตั้ง sample rate สูงขึ้นไม่ได้ทำให้เห็นความถี่เหนือขีดจำกัดของเซ็นเซอร์ การบันทึกจะเริ่มรอบใหม่ และเปลี่ยนไม่ได้ขณะเก็บ baseline
      </p>
      <div className="actions">
        <button type="submit" className="btn btn--primary">
          บันทึก
        </button>
      </div>
      {msg && (
        <p className={msg.ok ? 'hint' : 'form-error'} role={msg.ok ? 'status' : 'alert'}>
          {msg.text}
        </p>
      )}
    </form>
  );
}

function UsersTab() {
  const api = useApiClient();
  const users = useApi(() => api.listUsers(), [api]);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>) => {
    setMsg(null);
    try {
      await fn();
      users.reload();
    } catch (e) {
      setMsg(errorMessage(e));
    }
  };
  return (
    <>
      <section className="card">
        <p className="notice">ผู้ใช้ทุกคนมีสิทธิ์เท่ากัน</p>
        <ul className="list">
          {(users.data ?? []).map((u) => (
            <li key={u.id} className="row">
              <span>
                <strong>{u.username}</strong> · สร้างเมื่อ {formatDateTime(u.created_at)}
              </span>
              <button type="button" className="btn" onClick={() => void run(() => api.deleteUser(u.id))} aria-label={`ลบผู้ใช้ ${u.username}`}>
                ลบ
              </button>
            </li>
          ))}
        </ul>
      </section>
      <form
        className="card form"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            await api.createUser(username.trim(), password);
            setUsername('');
            setPassword('');
          });
        }}
      >
        <h2>เพิ่มผู้ใช้</h2>
        <label className="field">
          ชื่อผู้ใช้
          <input value={username} onChange={(e) => setUsername(e.target.value)} required autoComplete="off" />
        </label>
        <label className="field">
          รหัสผ่าน
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="new-password" />
        </label>
        <div className="actions">
          <button type="submit" className="btn btn--primary">
            เพิ่มผู้ใช้
          </button>
        </div>
      </form>
      {msg && (
        <p className="form-error" role="alert">
          {msg}
        </p>
      )}
    </>
  );
}

function NetworkTab() {
  const api = useApiClient();
  const net = useApi(() => api.networkStatus(), [api], { pollMs: 10000 });
  const n = net.data;
  return (
    <section className="card">
      <dl className="kv">
        <dt>Wi-Fi</dt>
        <dd>{n ? (n.wifi_connected ? `เชื่อมต่อแล้ว (${n.ssid ?? 'ไม่ทราบชื่อ'})` : 'ไม่ได้เชื่อมต่อ') : '-'}</dd>
        <dt>Remote (Tunnel)</dt>
        <dd>{n ? (n.remote_connected ? 'เชื่อมต่อแล้ว' : 'ไม่เชื่อมต่อ') : '-'}</dd>
      </dl>
      <button type="button" className="btn" disabled>
        เปลี่ยน Wi-Fi (stretch goal)
      </button>
      <p className="hint">ฟังก์ชันเปลี่ยน Wi-Fi ยังไม่เปิดให้ใช้งานใน MVP</p>
    </section>
  );
}

export function Settings() {
  const [sub, setSub] = useState<SubTab>('sensor');
  return (
    <>
      <h1>ตั้งค่า</h1>
      <div className="filters" role="tablist" aria-label="หมวดตั้งค่า">
        {(Object.keys(SUB_LABEL) as SubTab[]).map((t) => (
          <button key={t} type="button" role="tab" aria-selected={sub === t} className="btn btn--chip" onClick={() => setSub(t)}>
            {SUB_LABEL[t]}
          </button>
        ))}
      </div>
      {sub === 'sensor' && <SensorTab />}
      {sub === 'users' && <UsersTab />}
      {sub === 'network' && <NetworkTab />}
    </>
  );
}
