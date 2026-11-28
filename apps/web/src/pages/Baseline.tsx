import { useEffect, useState } from 'react';
import type { DetectorSettings, Machine } from '../api/types';
import { useApiClient } from '../context';
import { errorMessage, useApi } from '../hooks';
import { formatDateTime, SENSITIVITY_LABEL } from '../lib/format';

type Sensitivity = keyof typeof SENSITIVITY_LABEL;

export function Baseline({ machine }: { machine: Machine }) {
  const api = useApiClient();
  const detector = useApi(() => api.getDetector(machine.id), [api, machine.id]);
  const model = useApi(() => api.activeModel(), [api]);
  const [pollMs, setPollMs] = useState<number | undefined>(2000);
  const baseline = useApi(() => api.baselineStatus(machine.id), [api, machine.id], { pollMs });
  const [settings, setSettings] = useState<DetectorSettings | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (detector.data) setSettings(detector.data);
  }, [detector.data]);
  const b = baseline.data;
  useEffect(() => {
    setPollMs(b?.state === 'collecting' ? 2000 : 10000);
  }, [b?.state]);

  const save = async (next: DetectorSettings) => {
    setSettings(next);
    setMsg(null);
    try {
      await api.putDetector(machine.id, next);
    } catch (e) {
      setMsg(errorMessage(e));
    }
  };

  const act = async (fn: () => Promise<void>) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      baseline.reload();
    } catch (e) {
      setMsg(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <h1>Baseline · {machine.name}</h1>

      <section className="card">
        <h2>1. เลือกตัวตรวจจับ</h2>
        <div className="filters" role="group" aria-label="ตัวตรวจจับ">
          {(['statistical', 'ml'] as const).map((d) => (
            <button
              key={d}
              type="button"
              className="btn btn--chip"
              aria-pressed={settings?.detector === d}
              disabled={!settings}
              onClick={() => settings && void save({ ...settings, detector: d })}
            >
              {d === 'statistical' ? 'Statistical' : 'ML'}
            </button>
          ))}
        </div>
        {settings?.detector === 'ml' && (
          <p>
            {model.data
              ? `โมเดลที่ใช้งาน: ${model.data.model_name} · version ${model.data.version}`
              : model.loading
                ? 'กำลังตรวจสอบโมเดล…'
                : 'ยังไม่มีโมเดล ML ที่โหลดไว้'}
          </p>
        )}
      </section>

      <section className="card">
        <h2>2. ความไวในการเตือน</h2>
        <div className="filters" role="group" aria-label="ความไวในการเตือน">
          {(Object.keys(SENSITIVITY_LABEL) as Sensitivity[]).map((s) => (
            <button
              key={s}
              type="button"
              className="btn btn--chip"
              aria-pressed={settings?.sensitivity === s}
              disabled={!settings}
              onClick={() => settings && void save({ ...settings, sensitivity: s })}
            >
              {SENSITIVITY_LABEL[s]}
            </button>
          ))}
        </div>
      </section>

      <section className="card">
        <h2>3. เก็บ baseline ขณะเครื่องทำงานปกติ</h2>
        {!b ? (
          <p>{baseline.error ? `โหลดสถานะไม่ได้: ${baseline.error.message}` : 'กำลังโหลด…'}</p>
        ) : b.state === 'idle' ? (
          <>
            <p>
              Baseline คือรูปแบบการสั่นตอนที่เครื่องทำงานปกติ ใช้เป็นเกณฑ์เทียบเพื่อตรวจความผิดปกติ ควรเก็บเมื่อเครื่องทำงานปกติ
              และต้องเก็บใหม่เมื่อเปลี่ยนตำแหน่งติดตั้งเซ็นเซอร์
            </p>
            {!machine.active && <p className="notice notice--warn">ต้องติดเซ็นเซอร์ที่เครื่องนี้ก่อนจึงจะเก็บ baseline ได้ (ไปที่หน้ารวมอุปกรณ์แล้วกด “ติดเซ็นเซอร์ที่เครื่องนี้”)</p>}
            <button type="button" className="btn btn--primary" disabled={busy || !machine.active} onClick={() => void act(() => api.baselineStart(machine.id))}>
              เริ่มเก็บ baseline
            </button>
          </>
        ) : b.state === 'collecting' ? (
          <>
            <p className="notice notice--warn" role="status">
              <strong>กำลังเก็บ baseline</strong> · อย่าเปลี่ยนโหมดการทำงานของเครื่อง
            </p>
            <p>
              จำนวนหน้าต่างที่เก็บได้: <strong>{b.windows_collected}</strong>
            </p>
            <div className="actions">
              <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void act(() => api.baselineStop(machine.id, false))}>
                หยุดและสร้าง baseline
              </button>
              <button type="button" className="btn" disabled={busy} onClick={() => void act(() => api.baselineStop(machine.id, true))}>
                ยกเลิก
              </button>
            </div>
          </>
        ) : (
          <>
            <p role="status">
              <strong>สร้าง baseline แล้ว</strong> · จำนวนหน้าต่าง {b.window_count ?? b.windows_collected} · {formatDateTime(b.created_at)}
            </p>
            <button type="button" className="btn" disabled={busy || !machine.active} onClick={() => void act(() => api.baselineStart(machine.id))}>
              เก็บ baseline ใหม่
            </button>
            {!machine.active && <p className="hint">ต้องติดเซ็นเซอร์ที่เครื่องนี้ก่อนจึงจะเก็บใหม่ได้</p>}
          </>
        )}
        {msg && (
          <p className="form-error" role="alert">
            {msg}
          </p>
        )}
      </section>
    </>
  );
}
