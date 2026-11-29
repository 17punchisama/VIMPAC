import { useState } from 'react';
import type { Event, EventFilters, Machine } from '../api/types';
import { LineChart } from '../components/LineChart';
import { useApiClient } from '../context';
import { errorMessage, useApi } from '../hooks';
import { formatDateTime, formatNumber, SENSITIVITY_LABEL } from '../lib/format';
import { eventLabel, scoreTicks } from './Overview';

type FilterKey = 'all' | 'false_alarm' | 'has_raw';
const FILTER_LABEL: Record<FilterKey, string> = { all: 'ทั้งหมด', false_alarm: 'เตือนผิด', has_raw: 'มีข้อมูล raw' };
const FILTER_QUERY: Record<FilterKey, EventFilters> = { all: {}, false_alarm: { false_alarm: true }, has_raw: { has_raw: true } };

function saveCsv(csv: string, filename: string) {
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function History({ machine }: { machine: Machine }) {
  const api = useApiClient();
  const [filter, setFilter] = useState<FilterKey>('all');
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const scores = useApi(() => api.anomalyScores(machine.id), [api, machine.id]);
  const events = useApi(() => api.events(machine.id, FILTER_QUERY[filter]), [api, machine.id, filter]);
  const rawEvents = useApi(() => api.events(machine.id, { has_raw: true }), [api, machine.id]);
  const selected: Event | undefined = events.data?.find((e) => e.id === selectedId);

  const markFalse = async (e: Event) => {
    setMsg(null);
    try {
      await api.markFalseAlarm(machine.id, e.id);
      events.reload();
    } catch (err) {
      setMsg(errorMessage(err));
    }
  };
  const download = async (e: Event) => {
    setMsg(null);
    try {
      const raw = await api.downloadRaw(machine.id, e.id);
      if (!raw.timeSynced) setMsg('ข้อมูลชุดนี้บันทึกตอนเวลาของอุปกรณ์ยังไม่ sync เวลาอาจคลาดเคลื่อน');
      saveCsv(raw.csv, raw.filename);
    } catch (err) {
      setMsg(errorMessage(err));
    }
  };

  return (
    <>
      <h1>ประวัติ · {machine.name}</h1>

      <section className="card">
        <h2>คะแนนความผิดปกติตามเวลา</h2>
        {scores.data && scores.data.length > 0 ? (
          <LineChart
            series={[{ id: 'score', label: 'คะแนนความผิดปกติ', values: scores.data.map((s) => s.score) }]}
            xMin={0}
            xMax={scores.data.length - 1}
            yMin={0}
            xLabel="เวลา"
            yLabel="คะแนน"
            xTicks={scoreTicks(scores.data.map((s) => s.time))}
            threshold={{ value: scores.data[scores.data.length - 1].threshold, label: 'เกณฑ์เตือน' }}
            ariaLabel="กราฟคะแนนความผิดปกติตามเวลาเทียบกับเกณฑ์เตือน"
          />
        ) : (
          <p>{scores.loading ? 'กำลังโหลด…' : 'ยังไม่มีคะแนน'}</p>
        )}
      </section>

      <section className="card">
        <h2>เหตุการณ์</h2>
        <div className="filters" role="group" aria-label="ตัวกรองเหตุการณ์">
          {(Object.keys(FILTER_LABEL) as FilterKey[]).map((f) => (
            <button key={f} type="button" className="btn btn--chip" aria-pressed={filter === f} onClick={() => { setFilter(f); setSelectedId(null); }}>
              {FILTER_LABEL[f]}
            </button>
          ))}
        </div>
        {events.data && events.data.length === 0 && <p className="empty">ไม่มีเหตุการณ์ตามตัวกรองนี้</p>}
        <ul className="list list--select">
          {(events.data ?? []).map((e) => (
            <li key={e.id}>
              <button type="button" className="btn btn--row" aria-pressed={selectedId === e.id} onClick={() => setSelectedId(e.id)}>
                <strong>{eventLabel(e)}</strong> · {formatDateTime(e.started_at)}
                {e.false_alarm && ' · เตือนผิด'}
                {e.has_raw && ' · มี raw'}
                {!e.time_synced && ' · เวลาอาจคลาดเคลื่อน'}
              </button>
            </li>
          ))}
        </ul>
        {selected && (
          <div className="card card--inner" aria-label="รายละเอียดเหตุการณ์">
            <h3>รายละเอียดเหตุการณ์ #{selected.id}</h3>
            <dl className="kv">
              <dt>ประเภท</dt>
              <dd>{eventLabel(selected)}</dd>
              <dt>เริ่ม</dt>
              <dd>
                {formatDateTime(selected.started_at)}
                {!selected.time_synced && ' (เวลายังไม่ sync อาจคลาดเคลื่อน)'}
              </dd>
              <dt>จบ</dt>
              <dd>{selected.ended_at ? formatDateTime(selected.ended_at) : 'ยังไม่จบ'}</dd>
              <dt>คะแนนสูงสุด</dt>
              <dd>{formatNumber(selected.peak_score)}</dd>
              <dt>ตัวตรวจจับ</dt>
              <dd>
                {selected.detector === 'ml' ? 'ML' : 'Statistical'} · ความไว {SENSITIVITY_LABEL[selected.sensitivity]}
              </dd>
              <dt>เตือนผิด</dt>
              <dd>{selected.false_alarm ? 'ทำเครื่องหมายแล้ว' : 'ยังไม่ได้ทำเครื่องหมาย'}</dd>
            </dl>
            <div className="actions">
              <button type="button" className="btn" disabled={selected.false_alarm} onClick={() => void markFalse(selected)}>
                {selected.false_alarm ? 'ทำเครื่องหมายเตือนผิดแล้ว' : 'ทำเครื่องหมาย “เตือนผิด”'}
              </button>
              <button type="button" className="btn" disabled={!selected.has_raw} onClick={() => void download(selected)}>
                ดาวน์โหลด raw (CSV)
              </button>
            </div>
            {!selected.has_raw && <p className="hint">เหตุการณ์นี้ไม่มีข้อมูล raw ที่บันทึกไว้</p>}
          </div>
        )}
        {msg && (
          <p className="form-error" role="alert">
            {msg}
          </p>
        )}
      </section>

      <section className="card">
        <h2>ช่วงที่บันทึก raw ไว้</h2>
        {rawEvents.data && rawEvents.data.length > 0 ? (
          <ul className="list">
            {rawEvents.data.map((e) => (
              <li key={e.id}>
                {formatDateTime(e.started_at)} ถึง {e.ended_at ? formatDateTime(e.ended_at) : 'ยังไม่จบ'}
                {!e.time_synced && ' · เวลาอาจคลาดเคลื่อน'}{' '}
                <button type="button" className="btn" onClick={() => void download(e)}>
                  ดาวน์โหลด raw (CSV)
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p>ยังไม่มีช่วงที่บันทึก raw ไว้</p>
        )}
      </section>
    </>
  );
}
