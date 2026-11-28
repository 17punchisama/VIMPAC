import { useEffect, useRef, useState } from 'react';
import type { Axis, LiveFrame, Machine } from '../api/types';
import { AXIS_DASH, LineChart, type Series } from '../components/LineChart';
import { NotActive } from '../components/NotActive';
import { useApiBundle } from '../context';

type AxisChoice = 'all' | Axis;
const CHOICES: AxisChoice[] = ['all', 'x', 'y', 'z'];

export function axisSeries(arrays: Record<Axis, number[]>, choice: AxisChoice): Series[] {
  const axes: Axis[] = choice === 'all' ? ['x', 'y', 'z'] : [choice];
  return axes.map((a) => ({ id: a, label: `แกน ${a.toUpperCase()}`, values: arrays[a], dash: AXIS_DASH[a] }));
}

export function Live({ machine }: { machine: Machine }) {
  const { live } = useApiBundle();
  const [frame, setFrame] = useState<LiveFrame | null>(null);
  const [paused, setPaused] = useState(false);
  const [choice, setChoice] = useState<AxisChoice>('all');
  const [closed, setClosed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const pausedRef = useRef(false);
  pausedRef.current = paused;

  useEffect(() => {
    if (!machine.active) return;
    setClosed(false);
    const conn = live.connect(
      (f) => {
        // Pause/resume is client-side: the stream keeps flowing, the display just stops updating.
        if (!pausedRef.current && f.machine_id === machine.id) setFrame(f);
      },
      () => setClosed(true),
    );
    return () => conn.close();
  }, [live, machine.id, machine.active, attempt]);

  if (!machine.active) {
    return (
      <>
        <h1>Live · {machine.name}</h1>
        <NotActive machine={machine} what="สัญญาณสด" />
      </>
    );
  }

  const nyquist = frame ? frame.sample_rate_hz / 2 : 0;
  return (
    <>
      <h1>Live · {machine.name}</h1>
      <div className="toolbar">
        <div className="filters" role="group" aria-label="เลือกแกน">
          {CHOICES.map((c) => (
            <button key={c} type="button" className="btn btn--chip" aria-pressed={choice === c} onClick={() => setChoice(c)}>
              {c === 'all' ? 'ทั้งหมด' : `แกน ${c.toUpperCase()}`}
            </button>
          ))}
        </div>
        <button type="button" className="btn btn--primary" onClick={() => setPaused((p) => !p)}>
          {paused ? 'เล่นต่อ' : 'หยุด'}
        </button>
      </div>
      <p role="status" className="hint">
        {closed ? (frame ? 'การเชื่อมต่อสัญญาณสดขาด' : 'เชื่อมต่อสัญญาณสดไม่ได้ (อาจเพราะ session หมดอายุ หรือที่อยู่ที่ใช้เปิดหน้าเว็บไม่อยู่ในรายการที่อนุญาต)') : paused ? 'หยุดการแสดงผลชั่วคราว (ข้อมูลยังเข้าอยู่เบื้องหลัง)' : frame ? `กำลังรับสัญญาณสด · ชุดที่ ${frame.seq} · ${frame.sample_rate_hz} Hz` : 'กำลังรอสัญญาณ…'}
        {frame && !frame.time_synced && ' · เวลาของอุปกรณ์ยังไม่ sync'}
      </p>
      {closed && (
        <button type="button" className="btn" onClick={() => setAttempt((a) => a + 1)}>
          เชื่อมต่อใหม่
        </button>
      )}
      {frame ? (
        <>
          <section className="card">
            <h2>คลื่นสัญญาณ (time domain)</h2>
            <LineChart
              series={axisSeries(frame.waveform, choice)}
              xMin={0}
              xMax={((frame.waveform.x.length - 1) / frame.sample_rate_hz) * 1000}
              xLabel="เวลา (มิลลิวินาที)"
              yLabel="ความเร่ง (g)"
              ariaLabel="กราฟคลื่นสัญญาณการสั่นตามเวลา"
            />
          </section>
          <section className="card">
            <h2>สเปกตรัม (FFT)</h2>
            <LineChart
              series={axisSeries(frame.spectrum, choice)}
              xMin={0}
              xMax={nyquist}
              yMin={0}
              xLabel={`ความถี่ (Hz) 0 ถึง ${nyquist} Hz ตาม sample rate ที่ตั้ง`}
              yLabel="ขนาด"
              ariaLabel="กราฟสเปกตรัมความถี่ของสัญญาณการสั่น"
            />
          </section>
        </>
      ) : null}
    </>
  );
}
