import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import type { CollectProgress } from './api';
import { useMeasure } from './context';
import { clock, thaiDate, withCsv } from './format';
import { ErrorNote, PageHeader } from './Shell';
import { COLLECT_LABELS, type CollectFile, type CollectHandle, type CollectLabel } from './types';

const LABEL_STYLE: Record<CollectLabel, { bg: string; ink: string; bar: string }> = {
  NORMAL: { bg: '#E7EDFF', ink: '#1F4FD8', bar: '#1F5BFF' },
  UNBALANCE: { bg: '#0F1B33', ink: '#FFFFFF', bar: '#0F1B33' },
  LOOSENESS: { bg: '#FBF3D9', ink: '#7A5B00', bar: '#C9A227' },
  OTHERS: { bg: '#EEF1F6', ink: '#3A4358', bar: '#C3CAD6' },
};
const LOW_COUNT = 5;

type Phase = 'idle' | 'preparing' | 'ready' | 'recording' | 'done';
const STEPS = ['เตรียมเซ็นเซอร์', 'บันทึก', 'ตรวจไฟล์'];

export function Collect() {
  const measure = useMeasure();
  const profile = useApi(() => measure.profile(), [measure]);
  const mach = useApi(() => measure.collectMachines(), [measure]);
  const over = useApi(() => measure.collectOverview(), [measure]);
  const [machineId, setMachineId] = useState('');
  const [duration, setDuration] = useState('60');
  const [filename, setFilename] = useState('');
  const [noise, setNoise] = useState(false);
  const [label, setLabel] = useState<CollectLabel>('NORMAL');
  const [phase, setPhase] = useState<Phase>('idle');
  const [progress, setProgress] = useState<CollectProgress | null>(null);
  const [done, setDone] = useState<CollectFile | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const handle = useRef<CollectHandle | null>(null);

  useEffect(() => () => handle.current?.cancel(), []);

  if (profile.data && profile.data.role !== 'super_admin') {
    return (
      <>
        <PageHeader title="เก็บข้อมูลฝึกโมเดล" subtitle="บันทึกสัญญาณ X/Y/Z เป็นไฟล์ CSV พร้อมป้ายสภาพเครื่อง สำหรับฝึก 1D-CNN และ XGBoost" />
        <p className="vz-note vz-note--bad" role="alert">
          หน้านี้ใช้ได้เฉพาะ Super admin
        </p>
      </>
    );
  }

  const machines = mach.data ?? [];
  const mid = machineId || machines[0]?.id || '';
  const machineName = machines.find((m) => m.id === mid)?.name;
  const secs = Math.round(Number(duration));
  const minSecs = noise ? 20 : 5; // a noise profile needs at least 20 s
  const valid = Number.isFinite(secs) && secs >= minSecs && secs <= 600;
  const name = filename.trim() || (noise ? 'noise' : `${label.toLowerCase()}_${mid || 'machine'}`);

  const reset = () => {
    handle.current?.cancel();
    setPhase('idle');
    setProgress(null);
    setDone(null);
    setError(null);
  };

  const act = () => {
    setError(null);
    if (phase === 'done') return reset();
    if (phase === 'ready') {
      handle.current?.record().catch((e) => {
        setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
      });
      return;
    }
    if (phase !== 'idle') return;
    setPhase('preparing');
    try {
      handle.current = measure.startCollect(
        { machineId: mid, machineName, durationSec: secs, filename: name, label, noise },
        {
          onState: (s) => setPhase(s === 'waiting' ? 'ready' : s === 'calibrating' ? 'preparing' : 'recording'),
          onProgress: setProgress,
          onDone: (f) => {
            setDone(f);
            setPhase('done');
            over.reload();
          },
          onError: (e) => {
            setError(e);
            setPhase('idle');
          },
        },
      );
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
      setPhase('idle');
    }
  };

  const stepNow = phase === 'idle' || phase === 'preparing' ? 0 : phase === 'ready' ? 1 : phase === 'recording' ? 2 : 3;
  const total = over.data ? Object.values(over.data.counts).reduce((a, b) => a + b, 0) : 0;
  const maxCount = over.data ? Math.max(1, ...Object.values(over.data.counts)) : 1;
  const low = over.data ? COLLECT_LABELS.filter((l) => over.data!.counts[l] < LOW_COUNT) : [];
  const lowText = low.length ? `${low.join(', ')} มีน้อย (< ${LOW_COUNT} ไฟล์) โมเดลอาจทายคลาสนี้ได้ไม่ดี` : null;
  const hint = { idle: 'ตั้งค่าแล้วกดเริ่มเก็บ', preparing: 'กำลังเตรียมเซ็นเซอร์ · ปิดมอเตอร์และอย่าขยับเซ็นเซอร์ (ประมาณ 3 วินาที)', ready: noise ? 'เซ็นเซอร์พร้อม · ปิดมอเตอร์ไว้ แล้วกดเริ่มบันทึก' : 'เซ็นเซอร์พร้อม · เปิดมอเตอร์แล้วกดเริ่มบันทึก', recording: 'กำลังบันทึก อย่าขยับเซ็นเซอร์', done: 'เสร็จแล้ว ไฟล์พร้อมใช้ฝึกโมเดล' }[phase];
  const actLabel = { idle: 'เริ่มเก็บ', preparing: 'กำลังเตรียม…', ready: 'เริ่มบันทึก', recording: 'กำลังบันทึก…', done: 'เก็บไฟล์ใหม่' }[phase];

  return (
    <>
      <PageHeader title="เก็บข้อมูลฝึกโมเดล" subtitle="บันทึกสัญญาณ X/Y/Z เป็นไฟล์ CSV พร้อมป้ายสภาพเครื่อง สำหรับฝึก 1D-CNN และ XGBoost">
        <span className="vz-tag vz-tag--gold">เฉพาะ Super admin</span>
      </PageHeader>
      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          โหมดสาธิต: ไม่ได้เขียนไฟล์จริง ตัวเลขเวลาและขนาดเป็นการจำลอง
        </p>
      )}
      {mach.error && <ErrorNote error={mach.error} retry={mach.reload} />}
      {over.error && !mach.error && <ErrorNote error={over.error} retry={over.reload} />}

      <section className="vz-split">
        <div className="vz-card vz-grow vz-form">
          <h2>ตั้งค่าการเก็บ</h2>
          <div className="vz-fieldset vz-fieldset--row">
            <label>
              เครื่องจักร
              <select value={mid} onChange={(e) => setMachineId(e.target.value)} disabled={phase !== 'idle'}>
                {machines.length === 0 && <option value="">ไม่ระบุเครื่อง</option>}
                {machines.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              ระยะเวลา (วินาที)
              <input type="number" min="5" max="600" value={duration} onChange={(e) => setDuration(e.target.value)} disabled={phase !== 'idle'} placeholder="10" />
            </label>
            <label>
              ชื่อไฟล์
              <input value={filename} onChange={(e) => setFilename(e.target.value)} disabled={phase !== 'idle'} placeholder="vibration_data.csv" />
              <small>เติม .csv ให้อัตโนมัติ → {withCsv(name)}</small>
            </label>
          </div>
          <label className="vz-check">
            <input type="checkbox" checked={noise} onChange={(e) => setNoise(e.target.checked)} disabled={phase !== 'idle'} />
            บันทึกสัญญาณรบกวนของเซ็นเซอร์ (ปิดมอเตอร์ อย่างน้อย 20 วินาที)
            <small>ไม่สร้างไฟล์ CSV ระบบใช้ลดสัญญาณรบกวนในการเก็บข้อมูลและการวัดสดครั้งต่อไป ทำครั้งเดียวต่อเซ็นเซอร์ที่ติดตั้ง</small>
          </label>
          <div className="vz-field">
            <span id="vz-label">ป้ายสภาพเครื่อง</span>
            <div className="vz-chips" role="group" aria-labelledby="vz-label">
              {COLLECT_LABELS.map((l) => (
                <button type="button" key={l} className="vz-chip" aria-pressed={label === l} onClick={() => setLabel(l)} disabled={phase !== 'idle' || noise}>
                  {l}
                </button>
              ))}
            </div>
            <small className="vz-hint">ใช้ป้ายเดียวต่อสภาพเครื่อง เช่น ติดน้ำหนัก 100 g ที่ใบพัด = UNBALANCE</small>
          </div>

          <div className="vz-run">
            <ol className="vz-steps" aria-label="ขั้นตอน">
              {STEPS.map((s, i) => {
                const state = i < stepNow ? 'done' : i === stepNow ? 'now' : 'todo';
                return (
                  <li key={s} className={`vz-step vz-step--${state}`} aria-current={state === 'now' ? 'step' : undefined}>
                    <span aria-hidden="true">{state === 'done' ? '✓' : i + 1}</span>
                    {s}
                    <span className="vz-sr">{state === 'done' ? ' (เสร็จแล้ว)' : state === 'now' ? ' (กำลังทำ)' : ''}</span>
                  </li>
                );
              })}
            </ol>
            <div className="vz-row">
              <button type="button" className="vz-btn vz-btn--primary" onClick={act} disabled={(phase === 'idle' && !valid) || phase === 'preparing' || phase === 'recording'}>
                {actLabel}
              </button>
              {phase !== 'idle' && phase !== 'done' && (
                <button type="button" className="vz-btn" onClick={reset}>
                  หยุด
                </button>
              )}
              <span className="vz-hint" role="status">
                {phase === 'idle' && !valid ? `ตั้งระยะเวลา ${minSecs}–600 วินาที` : hint}
              </span>
            </div>
            {error && <ErrorNote error={error} />}
            {phase === 'recording' && progress && (
              <div className="vz-progress">
                <div>
                  <span>กำลังบันทึก</span>
                  <span>
                    {progress.doneSec} / {progress.totalSec} วิ · {progress.mb.toFixed(1)} MB
                  </span>
                </div>
                <progress max={progress.totalSec} value={progress.doneSec} aria-label="ความคืบหน้าการบันทึก" />
              </div>
            )}
            {phase === 'done' && !done && (
              <p className="vz-note vz-note--info" role="status">
                บันทึกโปรไฟล์สัญญาณรบกวนแล้ว ใช้อัตโนมัติกับการเก็บข้อมูลและการวัดสดครั้งต่อไป
              </p>
            )}
            {phase === 'done' && done && (
              <p className="vz-note vz-note--info" role="status">
                ตรวจไฟล์แล้ว: <b>{done.filename}</b> · {done.sizeMb} MB · {done.rows.toLocaleString('th-TH')} แถวข้อมูล
              </p>
            )}
          </div>
        </div>

        <div className="vz-col">
          <div className="vz-card">
            <h2>ข้อมูลฝึกที่มีตอนนี้</h2>
            <p className="vz-hint">จำนวนไฟล์ตามป้าย · {total} ไฟล์</p>
            {over.data && (
              <ul className="vz-counts">
                {COLLECT_LABELS.map((l) => (
                  <li key={l}>
                    <b>{l}</b>
                    <span className="vz-bar" aria-hidden="true">
                      <i style={{ width: `${(over.data!.counts[l] / maxCount) * 100}%`, background: LABEL_STYLE[l].bar }} />
                    </span>
                    <span>{over.data!.counts[l]}</span>
                  </li>
                ))}
              </ul>
            )}
            {lowText && <p className="vz-note vz-note--warn">{lowText}</p>}
          </div>
          <div className="vz-card">
            <h2>ขั้นตอน</h2>
            <ol className="vz-help">
              <li>กด “เริ่มเก็บ” ระบบเตรียมเซ็นเซอร์</li>
              <li>เปิดมอเตอร์ให้ทำงานคงที่ แล้วกด “เริ่มบันทึก”</li>
              <li>รอครบเวลา ระบบตรวจว่าไฟล์เขียนครบและอ่านได้</li>
            </ol>
          </div>
        </div>
      </section>

      <section className="vz-card vz-table-card" aria-labelledby="vz-files">
        <div className="vz-card__head">
          <h2 id="vz-files">ไฟล์ที่เก็บล่าสุด</h2>
          {measure.collectArchiveUrl ? (
            <a className="vz-btn" href={measure.collectArchiveUrl} download>
              ดาวน์โหลดทั้งหมด (.zip)
            </a>
          ) : (
            <button type="button" className="vz-btn" disabled title="โหมดสาธิตไม่มีไฟล์จริง">
              ดาวน์โหลดทั้งหมด (.zip)
            </button>
          )}
        </div>
        <div className="vz-scroll">
          <table className="vz-table">
            <thead>
              <tr>
                <th scope="col">ไฟล์</th>
                <th scope="col">ป้าย</th>
                <th scope="col">เครื่อง</th>
                <th scope="col">ระยะเวลา</th>
                <th scope="col">แถว</th>
                <th scope="col">ขนาด</th>
                <th scope="col">เวลา</th>
              </tr>
            </thead>
            <tbody>
              {(over.data?.files ?? []).map((f) => (
                <tr key={`${f.filename}-${f.at}`}>
                  <td className="vz-mono">{f.filename}</td>
                  <td>
                    <span className="vz-pill vz-pill--sm" style={{ background: LABEL_STYLE[f.label].bg, color: LABEL_STYLE[f.label].ink }}>
                      {f.label}
                    </span>
                  </td>
                  <td>{f.machineName}</td>
                  <td>{f.durationSec} วิ</td>
                  <td>{f.rows.toLocaleString('th-TH')}</td>
                  <td>{f.sizeMb} MB</td>
                  <td>
                    {thaiDate(f.at)} {clock(f.at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {over.data && over.data.files.length === 0 && <p className="vz-empty">ยังไม่มีไฟล์ที่เก็บ</p>}
        </div>
      </section>
    </>
  );
}
