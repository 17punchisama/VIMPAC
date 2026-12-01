import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { AXIS_COLOR, SpectrumChart, WaveformChart, ZoneBar, ZonePill, type AxisKey } from './charts';
import { useMeasure } from './context';
import { download, mmss } from './format';
import { BASE_LABEL, classText, isoLimits, zoneOf, zoneRows, ZONES, type Base } from './iso';
import { ErrorNote, PageHeader } from './Shell';
import { CLASS_NAMES, type LiveFrame, type LiveHandle, type MachineSetup, type Prediction, type Session } from './types';

interface Form {
  pre: string;
  name: string;
  id: string;
  kw: string;
  base: Base;
  rpm: string;
  hz: string;
  custom: string;
}
const EMPTY: Form = { pre: '', name: '', id: '', kw: '', base: 'rigid', rpm: '', hz: '', custom: '' };

const posNum = (s: string): number | null => {
  const n = parseFloat(s);
  return Number.isFinite(n) && n > 0 ? n : null;
};

export function toSetup(f: Form): MachineSetup | null {
  const kw = posNum(f.kw);
  if (!f.name.trim() || !f.id.trim() || kw === null) return null;
  return { name: f.name.trim(), id: f.id.trim(), kw, base: f.base, rpm: posNum(f.rpm), supplyHz: posNum(f.hz), customLimit: posNum(f.custom) };
}

type Phase = { name: 'setup' } | { name: 'live'; setup: MachineSetup } | { name: 'saved'; setup: MachineSetup; session: Session };

export function Measure() {
  const measure = useMeasure();
  const [phase, setPhase] = useState<Phase>({ name: 'setup' });

  return (
    <>
      <nav className="vz-crumb" aria-label="เส้นทาง">
        <a href="#/">แดชบอร์ด</a>
        <span aria-hidden="true">/</span>
        <span aria-current="page">วัดสัญญาณ</span>
      </nav>
      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          โหมดสาธิต: สัญญาณและผลทำนายเป็นข้อมูลจำลอง ไม่ได้อ่านจากเซนเซอร์
        </p>
      )}
      {phase.name === 'setup' && <Setup onStart={(setup) => setPhase({ name: 'live', setup })} />}
      {phase.name === 'live' && <Live setup={phase.setup} onSaved={(session) => setPhase({ name: 'saved', setup: phase.setup, session })} onBack={() => setPhase({ name: 'setup' })} />}
      {phase.name === 'saved' && <Saved setup={phase.setup} session={phase.session} onAgain={() => setPhase({ name: 'setup' })} />}
    </>
  );
}

function Setup({ onStart }: { onStart: (s: MachineSetup) => void }) {
  const measure = useMeasure();
  const hist = useApi(() => measure.history(), [measure]);
  const [f, setF] = useState<Form>(EMPTY);
  const [err, setErr] = useState(false);
  const set = (k: keyof Form) => (e: { target: { value: string } }) => {
    setF((p) => ({ ...p, [k]: e.target.value }));
    setErr(false);
  };
  const kw = posNum(f.kw);
  const custom = posNum(f.custom);
  const limits = isoLimits(kw ?? 0, f.base);

  return (
    <>
      <PageHeader title="เริ่มการวัดใหม่" subtitle="กรอกข้อมูลเครื่องจักรก่อนวัด ใช้เลือกเกณฑ์ ISO และวาดเส้นความถี่ของมอเตอร์" />
      <section className="vz-split">
        <form
          className="vz-card vz-grow vz-form"
          onSubmit={(e) => {
            e.preventDefault();
            const setup = toSetup(f);
            if (!setup) return setErr(true);
            onStart(setup);
          }}
          noValidate
        >
          <div className="vz-field">
            <span>เครื่องที่เคยวัด (กดเพื่อดึงข้อมูลเดิม)</span>
            {hist.error && <ErrorNote error={hist.error} retry={hist.reload} />}
            <div className="vz-chips">
              {(hist.data ?? []).map(({ machine: m }) => (
                <button
                  type="button"
                  key={m.id}
                  className="vz-chip"
                  aria-pressed={f.pre === m.id}
                  onClick={() => {
                    setF({ pre: m.id, name: m.name, id: m.id, kw: String(m.kw), base: m.base, rpm: m.rpm ? String(m.rpm) : '', hz: m.supplyHz ? String(m.supplyHz) : '', custom: m.customLimit ? String(m.customLimit) : '' });
                    setErr(false);
                  }}
                >
                  {m.name} · {m.id}
                </button>
              ))}
              <button type="button" className="vz-chip" aria-pressed={f.pre === 'new'} onClick={() => setF({ ...EMPTY, pre: 'new' })}>
                + เครื่องใหม่
              </button>
            </div>
          </div>

          <fieldset className="vz-fieldset">
            <legend>1. ข้อมูลเครื่องจักร</legend>
            <label>
              ชื่อเครื่องจักร *<input value={f.name} onChange={set('name')} placeholder="เช่น มอเตอร์ปั๊มน้ำ 1" />
            </label>
            <label>
              รหัสเครื่องจักร *<input value={f.id} onChange={set('id')} placeholder="เช่น MTR-C" />
            </label>
          </fieldset>

          <fieldset className="vz-fieldset">
            <legend>2. ข้อมูลมอเตอร์</legend>
            <label>
              กำลังมอเตอร์ (kW) *<input type="number" inputMode="decimal" min="0" step="any" value={f.kw} onChange={set('kw')} placeholder="เช่น 7.5" />
            </label>
            <div className="vz-field">
              <span id="vz-base">ประเภทฐาน *</span>
              <div className="vz-seg" role="group" aria-labelledby="vz-base">
                {(['rigid', 'flex'] as Base[]).map((b) => (
                  <button type="button" key={b} aria-pressed={f.base === b} onClick={() => setF((p) => ({ ...p, base: b }))}>
                    {b === 'rigid' ? 'ฐานแข็ง (rigid)' : 'ฐานยืดหยุ่น (flexible)'}
                  </button>
                ))}
              </div>
            </div>
            <label>
              รอบหมุน (rpm)<input type="number" inputMode="decimal" min="0" step="any" value={f.rpm} onChange={set('rpm')} placeholder="เช่น 895" />
            </label>
            <label>
              ความถี่ไฟ / อินเวอร์เตอร์ (Hz)<input type="number" inputMode="decimal" min="0" step="any" value={f.hz} onChange={set('hz')} placeholder="เช่น 50" />
            </label>
            <label>
              เกณฑ์กำหนดเอง (mm/s)<input type="number" inputMode="decimal" min="0" step="any" value={f.custom} onChange={set('custom')} placeholder="ไม่ใส่ = ใช้ ISO" />
            </label>
            <p className="vz-hint">rpm ใช้วาดเส้น 1× และ 2× · ความถี่ไฟใช้วาดเส้น 2× supply · ไม่ใส่ก็วัดได้</p>
          </fieldset>

          {err && (
            <p className="vz-note vz-note--bad" role="alert">
              กรอกชื่อ รหัสเครื่อง และกำลังมอเตอร์ให้ครบก่อนเริ่มวัด
            </p>
          )}
          <div className="vz-row">
            <button type="submit" className="vz-btn vz-btn--primary">
              เริ่มวัด
            </button>
            <span className="vz-hint">วางเซ็นเซอร์นิ่ง 3 วินาทีแรกเพื่อปรับแกนตามแรงโน้มถ่วง</span>
          </div>
        </form>

        <aside className="vz-card vz-side-card" aria-label="เกณฑ์ที่จะใช้">
          <h2>เกณฑ์ที่จะใช้</h2>
          <p>{classText(kw, f.base, custom)}</p>
          <ul className="vz-zones">
            {zoneRows(limits, custom).map((z) => (
              <li key={z.z}>
                {z.zone ? <ZonePill zone={z.zone} text={z.z} /> : <span className="vz-pill vz-pill--plain">{z.z}</span>}
                <span>{z.desc}</span>
                <b>{z.range}</b>
              </li>
            ))}
          </ul>
          <p className="vz-hint">MPU-6050 วัดได้ราว 10–200 Hz ผลโซนเป็นค่าเทียบอ้างอิง ไม่ใช่การรับรองตาม ISO 20816</p>
        </aside>
      </section>
    </>
  );
}

function PredCard({ title, pred, at }: { title: string; pred: Prediction | null; at: string }) {
  if (!pred) {
    return (
      <div className="vz-card vz-pred">
        <div className="vz-card__head">
          <h3>{title}</h3>
        </div>
        <p className="vz-hint">ยังไม่มีผลทำนาย: อุปกรณ์ไม่มีไฟล์โมเดล หรือสัญญาณยังสั้นเกินไป (ค่า RMS และโซน ISO ยังใช้ได้ตามปกติ)</p>
      </div>
    );
  }
  return (
    <div className="vz-card vz-pred">
      <div className="vz-card__head">
        <h3>{title}</h3>
        <small>{at}</small>
      </div>
      <p className="vz-pred__top">
        <strong>{pred.label}</strong> <span>{Math.round(pred.confidence * 100)}% มั่นใจ</span>
      </p>
      <ul>
        {[...CLASS_NAMES].sort((a, b) => pred.probs[b] - pred.probs[a]).map((c) => (
          <li key={c}>
            <span>{c}</span>
            <span className="vz-bar" aria-hidden="true">
              <i style={{ width: `${Math.round(pred.probs[c] * 100)}%` }} />
            </span>
            <b>{Math.round(pred.probs[c] * 100)}%</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Live({ setup, onSaved, onBack }: { setup: MachineSetup; onSaved: (s: Session) => void; onBack: () => void }) {
  const measure = useMeasure();
  const [frame, setFrame] = useState<LiveFrame | null>(null);
  const [shown, setShown] = useState<Record<AxisKey, boolean>>({ x: true, y: true, z: true });
  const [paused, setPaused] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [saving, setSaving] = useState(false);
  const pausedRef = useRef(false);
  const handle = useRef<LiveHandle | null>(null);
  const chartRef = useRef<HTMLDivElement>(null);
  const lastFrame = useRef<LiveFrame | null>(null);
  pausedRef.current = paused;

  useEffect(() => {
    try {
      handle.current = measure.startLive(
        setup,
        (f) => {
          lastFrame.current = f;
          if (!pausedRef.current) setFrame(f);
        },
        (e) => setError(e),
      );
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
    }
    return () => handle.current?.cancel();
  }, [measure, setup]);

  if (error) {
    return (
      <>
        <ErrorNote error={error} />
        <div className="vz-row">
          <button type="button" className="vz-btn" onClick={onBack}>
            กลับไปกรอกข้อมูล
          </button>
        </div>
      </>
    );
  }
  if (!frame) return <p role="status">กำลังปรับแกนตามแรงโน้มถ่วง วางเซ็นเซอร์ให้นิ่ง…</p>;

  const limits = isoLimits(setup.kw, setup.base);
  const custom = setup.customLimit;
  const zone = zoneOf(frame.level, limits);
  const over = custom !== null && frame.level >= custom;
  const zoneInfo = ZONES[zone];

  const finish = async () => {
    if (!handle.current) return;
    setSaving(true);
    const s = handle.current.finish();
    try {
      await measure.registerMachine(setup);
      await measure.saveSession(s);
      onSaved(s);
    } catch (e) {
      setSaving(false);
      setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
    }
  };

  const savePicture = () => {
    const svg = chartRef.current?.querySelector('svg');
    if (svg) download(`${setup.id}-${Date.now()}.svg`, new XMLSerializer().serializeToString(svg), 'image/svg+xml;charset=utf-8');
  };

  const stats: [string, string, string][] = [
    ['X RMS', frame.rms.x.toFixed(2), 'mm/s'],
    ['Y RMS', frame.rms.y.toFixed(2), 'mm/s'],
    ['Z RMS', frame.rms.z.toFixed(2), 'mm/s'],
    ['ต่ำสุด 20 วิ', frame.min20.toFixed(2), 'mm/s'],
    ['เฉลี่ย 20 วิ', frame.mean20.toFixed(2), 'mm/s'],
    ['สูงสุด 20 วิ', frame.max20.toFixed(2), 'mm/s'],
    ['ความเร่งสูงสุด', frame.peakAccel.toFixed(1), 'm/s²'],
    ['อ่านเซ็นเซอร์พลาด', frame.readErrorPct.toFixed(1), '%'],
  ];
  const axes = (['x', 'y', 'z'] as AxisKey[]).map((k) => ({ k, n: k.toUpperCase() }));
  const strongest = (['x', 'y', 'z'] as AxisKey[]).reduce((a, b) => (frame.rms[a] >= frame.rms[b] ? a : b)).toUpperCase();
  const cnnTime = new Date(frame.at).toLocaleTimeString('th-TH', { hour12: false, timeZone: 'Asia/Bangkok' });

  return (
    <>
      <header className="vz-head vz-head--live">
        <div>
          <h1>
            {setup.name} {custom !== null ? <span className={`vz-pill ${over ? 'vz-pill--bad' : 'vz-pill--ok'}`}>{over ? 'เกินเกณฑ์' : 'ผ่าน'}</span> : <ZonePill zone={zone} />}{' '}
            <span className="vz-live">
              <i className="vz-dot vz-dot--live" aria-hidden="true" /> {paused ? 'หยุดภาพ' : 'กำลังวัดสด'} · {mmss(frame.elapsedSec)}
            </span>
          </h1>
          <p>
            {setup.id} · {setup.kw} kW · {BASE_LABEL[setup.base]} · {setup.rpm ?? '—'} rpm · ไฟ {setup.supplyHz ?? '—'} Hz
          </p>
        </div>
        <div className="vz-head__actions">
          <button type="button" className="vz-btn" onClick={() => setPaused((p) => !p)} aria-pressed={paused}>
            {paused ? 'แสดงภาพต่อ' : 'หยุดภาพ'}
          </button>
          <button type="button" className="vz-btn" onClick={savePicture}>
            บันทึกภาพ
          </button>
          <button type="button" className="vz-btn vz-btn--primary" onClick={() => void finish()} disabled={saving}>
            จบและบันทึกผล
          </button>
        </div>
      </header>

      <section className="vz-split vz-split--3">
        <div className="vz-card vz-grow">
          <h2>ระดับการสั่นอ้างอิง (แกนที่แรงสุด: {strongest})</h2>
          <div className="vz-level">
            <div>
              <strong style={{ color: custom !== null ? undefined : zoneInfo.ink }}>{custom !== null ? (over ? 'เกินเกณฑ์' : 'ผ่านเกณฑ์') : `Zone ${zone}`}</strong>
              <span>{custom !== null ? `เกณฑ์กำหนดเอง ${custom} mm/s` : zoneInfo.hint}</span>
            </div>
            <div>
              <b>{frame.level.toFixed(2)}</b> <small>mm/s RMS</small>
            </div>
          </div>
          <ZoneBar value={frame.level} limits={limits} />
          <p className="vz-hint">
            RMS 1 วิ ช่วง 10–200 Hz · เครื่อง {setup.kw > 15 ? '15–300 kW' : '≤15 kW'} {BASE_LABEL[setup.base]} ({limits.join(' / ')} mm/s) · ค่าเทียบอ้างอิง ไม่ใช่ผลรับรองตาม ISO
          </p>
        </div>
        <PredCard title="ผลทำนาย · 1D-CNN" pred={frame.cnn} at={cnnTime} />
        <PredCard title="ผลทำนาย · XGBoost" pred={frame.xgb} at={cnnTime} />
      </section>

      <p className={`vz-note ${frame.clipping || frame.readErrorPct > 2 ? 'vz-note--bad' : 'vz-note--info'}`} role="status">
        {frame.clipping ? 'สัญญาณชนขีดจำกัด (clipping ±2 g)' : frame.readErrorPct > 2 ? 'อ่านเซ็นเซอร์พลาดบ่อย ตรวจสายและการเชื่อมต่อ' : `เซ็นเซอร์ปกติ (0x68) · อ่านพลาด ${frame.readErrorPct.toFixed(1)}% · ไม่มี clipping (±2 g)`}
      </p>

      <section className="vz-grid vz-grid--stats" aria-label="ค่าสถิติ">
        {stats.map(([l, v, u]) => (
          <div className="vz-card vz-stat" key={l}>
            <span>{l}</span>
            <strong>
              {v} <small>{u}</small>
            </strong>
          </div>
        ))}
      </section>

      <section className="vz-card" ref={chartRef}>
        <div className="vz-card__head">
          <div>
            <h2>ความเร็วการสั่น (mm/s)</h2>
            <p>3 วินาทีล่าสุด · แกนปรับตามแรงโน้มถ่วงแล้ว</p>
          </div>
          <div className="vz-seg vz-seg--axes" role="group" aria-label="เลือกแกนที่แสดง">
            {axes.map(({ k, n }) => (
              <button type="button" key={k} aria-pressed={shown[k]} onClick={() => setShown((p) => ({ ...p, [k]: !p[k] }))}>
                <i style={{ background: AXIS_COLOR[k] }} aria-hidden="true" /> แกน {n}
              </button>
            ))}
          </div>
        </div>
        {paused && <p className="vz-hint">หยุดภาพไว้ เซ็นเซอร์ยังวัดต่อเบื้องหลัง</p>}
        <WaveformChart frame={frame} shown={shown} />
      </section>

      <section className="vz-split">
        <div className="vz-card vz-grow">
          <div className="vz-card__head">
            <div>
              <h2>สเปกตรัม (mm/s)</h2>
              <p>เส้นประคือความถี่ของมอเตอร์ที่กรอกไว้</p>
            </div>
          </div>
          <SpectrumChart frame={frame} shown={shown} peaks={frame.peaks} />
        </div>
        <div className="vz-card vz-side-card">
          <h2>การสั่นที่ความถี่มอเตอร์</h2>
          <table className="vz-table vz-table--compact">
            <thead>
              <tr>
                <th scope="col">ความถี่</th>
                <th scope="col">Hz</th>
                <th scope="col">X</th>
                <th scope="col">Y</th>
                <th scope="col">Z</th>
              </tr>
            </thead>
            <tbody>
              {frame.peaks.map((p) => (
                <tr key={p.label}>
                  <th scope="row">{p.label}</th>
                  <td>{p.hz.toFixed(1)}</td>
                  <td>{p.x.toFixed(2)}</td>
                  <td>{p.y.toFixed(2)}</td>
                  <td>{p.z.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="vz-hint">
            {frame.cnn?.label === 'Unbalance'
              ? 'ยอดเด่นที่ 1× และโตขึ้นเมื่อเพิ่มน้ำหนัก มักเป็นอาการ unbalance · ยอดที่ 2× supply คือการสั่นทางไฟฟ้าตามปกติของมอเตอร์'
              : 'เทียบยอดที่ 1×, 2× และ 2× supply กับค่าปกติของเครื่องนี้เพื่อดูว่ามีความถี่ใดโตผิดปกติ'}
          </p>
        </div>
      </section>
    </>
  );
}

function Saved({ setup, session, onAgain }: { setup: MachineSetup; session: Session; onAgain: () => void }) {
  const zone = zoneOf(session.rms, isoLimits(setup.kw, setup.base));
  return (
    <section className="vz-card vz-saved" role="status">
      <h1>บันทึกผลการวัดแล้ว</h1>
      <p>
        {setup.name} ({setup.id}) · Zone {zone} · {session.rms.toFixed(2)} mm/s{session.cnn ? ` · ผลทำนาย ${session.cnn.label} ${Math.round(session.cnn.confidence * 100)}%` : ''} · วัดนาน {mmss(session.durationSec)}
      </p>
      <div className="vz-row">
        <a className="vz-btn vz-btn--primary" href="#/history">
          ดูประวัติของเครื่องนี้
        </a>
        <button type="button" className="vz-btn" onClick={onAgain}>
          วัดเครื่องอื่น
        </button>
      </div>
    </section>
  );
}
