import type { Event, Machine } from '../api/types';
import { NotActive } from '../components/NotActive';
import { AXIS_DASH, LineChart } from '../components/LineChart';
import { StatusBadge } from '../components/StatusBadge';
import { useApiClient } from '../context';
import { useApi } from '../hooks';
import { formatDateTime, formatNumber } from '../lib/format';
import { machineHref } from '../lib/router';


export function eventLabel(e: Event): string {
  return e.kind === 'anomaly' ? 'ความผิดปกติ' : 'ข้อผิดพลาดของระบบ';
}

export function scoreTicks(times: (string | null)[]) {
  if (times.length === 0) return undefined;
  return [0, 0.5, 1].map((f) => ({ at: f, label: formatDateTime(times[Math.round(f * (times.length - 1))]) }));
}

export function Overview({ machine }: { machine: Machine }) {
  const api = useApiClient();
  const ov = useApi(() => api.machineOverview(machine.id), [api, machine.id, machine.active], { pollMs: 5000 });
  const scores = useApi(() => api.anomalyScores(machine.id), [api, machine.id, machine.active], { pollMs: 15000 });
  const o = ov.data;

  return (
    <>
      <h1>ภาพรวม · {machine.name}</h1>
      <section className="card">
        <h2>สถานะเครื่อง</h2>
        <p className="big">
          <StatusBadge state={machine.state} />
        </p>
        {machine.state === 'no_data' && (
          <p>{machine.last_update ? `ไม่มีข้อมูลตั้งแต่ ${formatDateTime(machine.last_update)}` : 'ยังไม่เคยมีข้อมูลของเครื่องนี้'}</p>
        )}
      </section>

      {!machine.active ? (
        <NotActive machine={machine} what="ข้อมูลสดของเครื่องนี้" />
      ) : (
        <>
          <section className="card">
            <h2>คะแนนความผิดปกติ</h2>
            {o?.score ? (
              <p>
                ตอนนี้ <strong>{formatNumber(o.score.score)}</strong> · เกณฑ์เตือน <strong>{formatNumber(o.score.threshold)}</strong>{' '}
                ({o.score.score >= o.score.threshold ? 'เกินเกณฑ์เตือน' : 'ต่ำกว่าเกณฑ์เตือน'})
              </p>
            ) : (
              <p>ยังไม่มีคะแนน</p>
            )}
            {scores.data && scores.data.length > 0 && (
              <LineChart
                series={[{ id: 'score', label: 'คะแนนความผิดปกติ', values: scores.data.map((s) => s.score) }]}
                xMin={0}
                xMax={scores.data.length - 1}
                yMin={0}
                xLabel="เวลา"
                yLabel="คะแนน"
                xTicks={scoreTicks(scores.data.map((s) => s.time))}
                threshold={{ value: scores.data[scores.data.length - 1].threshold, label: 'เกณฑ์เตือน' }}
                ariaLabel="กราฟคะแนนความผิดปกติเทียบกับเกณฑ์เตือน"
              />
            )}
          </section>

          <section aria-label="ค่าสถิติ" className="stats">
            {[
              ['RMS', formatNumber(o?.stats?.rms), 'g'],
              ['ความถี่เด่น', formatNumber(o?.stats?.dominant_frequency, 0), 'Hz'],
              ['Crest factor', formatNumber(o?.stats?.crest_factor), ''],
              ['Kurtosis', formatNumber(o?.stats?.kurtosis), ''],
            ].map(([label, value, unit]) => (
              <div key={label} className="card stat">
                <span className="stat__label">{label}</span>
                <span className="stat__value">
                  {value} {unit}
                </span>
              </div>
            ))}
          </section>

          <section className="card">
            <h2>สัญญาณล่าสุด</h2>
            {o?.latest_signal ? (
              <LineChart
                series={(['x', 'y', 'z'] as const).map((a) => ({
                  id: a,
                  label: `แกน ${a.toUpperCase()}`,
                  values: o.latest_signal!.axes.waveform[a],
                  dash: AXIS_DASH[a],
                }))}
                xMin={0}
                xMax={((o.latest_signal.axes.waveform.x.length - 1) / o.latest_signal.sample_rate_hz) * 1000}
                xLabel="เวลา (มิลลิวินาที)"
                yLabel="ความเร่ง (g)"
                ariaLabel="กราฟสัญญาณการสั่นล่าสุดทั้งสามแกน"
              />
            ) : (
              <p>ยังไม่มีสัญญาณ</p>
            )}
          </section>
        </>
      )}

      <section className="card">
        <h2>เหตุการณ์ล่าสุด</h2>
        {o && o.latest_events.length > 0 ? (
          <ul className="list">
            {o.latest_events.map((e) => (
              <li key={e.id}>
                <strong>{eventLabel(e)}</strong> · {formatDateTime(e.started_at)}
                {!e.time_synced && ' · เวลาอาจคลาดเคลื่อน'}
                {e.false_alarm && ' · เตือนผิด'}
              </li>
            ))}
          </ul>
        ) : (
          <p>ยังไม่มีเหตุการณ์</p>
        )}
        <a className="btn" href={machineHref(machine.id, 'history')}>
          ดูประวัติทั้งหมด
        </a>
      </section>

      <section className="card">
        <h2>ข้อมูลอุปกรณ์</h2>
        <dl className="kv">
          <dt>รหัสอุปกรณ์</dt>
          <dd>{o?.device.device_id ?? '-'}</dd>
          <dt>Sensor</dt>
          <dd>{o?.device.sensor_model ?? '-'}</dd>
          <dt>อัปเดตล่าสุด</dt>
          <dd>{formatDateTime(machine.last_update)}</dd>
        </dl>
      </section>
    </>
  );
}
