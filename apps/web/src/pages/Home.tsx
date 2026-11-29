import { useState, type FormEvent } from 'react';
import type { Machine, MachineState } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';
import { useApiClient } from '../context';
import { errorMessage } from '../hooks';
import { formatDateTime, STATE_LABEL, STATE_ORDER } from '../lib/format';
import { machineHref } from '../lib/router';
import { useShellData } from '../shell';

type Filter = 'all' | MachineState;
const FILTERS: Filter[] = ['all', 'normal', 'watch', 'anomaly', 'no_data'];
const SUMMARY_ORDER: MachineState[] = ['normal', 'watch', 'anomaly', 'no_data'];

export function sortMachines(ms: Machine[]): Machine[] {
  return [...ms].sort((a, b) => STATE_ORDER[a.state] - STATE_ORDER[b.state] || a.id - b.id);
}

export function updatedText(m: Machine): string {
  if (m.state === 'no_data') {
    return m.last_update ? `ไม่มีข้อมูลตั้งแต่ ${formatDateTime(m.last_update)}` : 'ยังไม่เคยมีข้อมูล';
  }
  return `อัปเดตล่าสุด ${formatDateTime(m.last_update)}`;
}

export function Home() {
  const api = useApiClient();
  const { machines, summary } = useShellData();
  const [filter, setFilter] = useState<Filter>('all');
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState('');
  const [created, setCreated] = useState<Machine | null>(null);
  const [confirm, setConfirm] = useState<Machine | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const list = sortMachines(machines.data ?? []);
  const shown = filter === 'all' ? list : list.filter((m) => m.state === filter);
  const count = (s: MachineState) => summary.data?.[s] ?? list.filter((m) => m.state === s).length;

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      machines.reload();
      summary.reload();
    } catch (e) {
      setMsg(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const n = name.trim();
    if (!n) return;
    void run(async () => {
      setCreated(await api.createMachine(n));
      setName('');
      setAdding(false);
    });
  };

  const activate = (m: Machine) =>
    run(async () => {
      await api.activateMachine(m.id);
      setConfirm(null);
      setCreated(null);
    });

  return (
    <>
      <h1>เครื่องจักรทั้งหมดของอุปกรณ์นี้</h1>
      {machines.error && !machines.data && <p className="notice">โหลดรายการเครื่องจักรไม่ได้: {machines.error.message}</p>}

      <section aria-label="สรุปจำนวนเครื่องจักร" className="summary">
        {SUMMARY_ORDER.map((s) => (
          <div key={s} className={`summary__item summary__item--${s}`}>
            <span className="summary__count">{count(s)}</span>
            <StatusBadge state={s} />
          </div>
        ))}
      </section>

      <div className="toolbar">
        <div className="filters" role="group" aria-label="กรองตามสถานะ">
          {FILTERS.map((f) => (
            <button key={f} type="button" className="btn btn--chip" aria-pressed={filter === f} onClick={() => setFilter(f)}>
              {f === 'all' ? 'ทั้งหมด' : STATE_LABEL[f]}
            </button>
          ))}
        </div>
        <button type="button" className="btn btn--primary" onClick={() => { setAdding(true); setCreated(null); }}>
          เพิ่มเครื่องจักร
        </button>
      </div>

      {adding && (
        <form className="card form" onSubmit={submit}>
          <h2>เพิ่มเครื่องจักร</h2>
          <label className="field">
            ชื่อเครื่องจักร
            <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} />
          </label>
          <div className="actions">
            <button type="submit" className="btn btn--primary" disabled={busy}>
              บันทึก
            </button>
            <button type="button" className="btn" onClick={() => setAdding(false)}>
              ยกเลิก
            </button>
          </div>
        </form>
      )}

      {created && (
        <div className="card notice" role="status">
          <p>
            เพิ่มเครื่อง <strong>{created.name}</strong> แล้ว ตอนนี้ยังไม่ได้ติดเซ็นเซอร์
          </p>
          <button type="button" className="btn btn--primary" onClick={() => setConfirm(created)}>
            ติดเซ็นเซอร์ที่เครื่องนี้
          </button>
        </div>
      )}

      {confirm && (
        <div className="card notice notice--warn" role="alertdialog" aria-label="ยืนยันการย้ายเซ็นเซอร์">
          <p>
            ย้ายเซ็นเซอร์มาติดที่ <strong>{confirm.name}</strong> ใช่หรือไม่? เซ็นเซอร์ติดได้ทีละเครื่อง เครื่องที่ติดอยู่ตอนนี้จะเปลี่ยนเป็น “ไม่มีข้อมูลล่าสุด”
            และต้องเก็บ baseline ใหม่เมื่อเปลี่ยนตำแหน่งติดตั้ง
          </p>
          <div className="actions">
            <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void activate(confirm)}>
              ยืนยันย้ายเซ็นเซอร์
            </button>
            <button type="button" className="btn" onClick={() => setConfirm(null)}>
              ยกเลิก
            </button>
          </div>
        </div>
      )}

      {msg && (
        <p className="form-error" role="alert">
          {msg}
        </p>
      )}

      {machines.loading && !machines.data ? (
        <p>กำลังโหลด…</p>
      ) : shown.length === 0 ? (
        <p className="empty">ไม่มีอุปกรณ์ในสถานะนี้</p>
      ) : (
        <ul className="grid">
          {shown.map((m) => (
            <li key={m.id} className={`card machine machine--${m.state}`}>
              <a className="machine__link" href={machineHref(m.id)}>
                <span className="machine__name">{m.name}</span>
                <StatusBadge state={m.state} />
                <span className="machine__meta">{updatedText(m)}</span>
              </a>
              <div className="machine__foot">
                {m.active ? (
                  <span className="tag">เซ็นเซอร์ติดอยู่ที่เครื่องนี้</span>
                ) : (
                  <button type="button" className="btn" onClick={() => setConfirm(m)}>
                    ติดเซ็นเซอร์ที่เครื่องนี้
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
