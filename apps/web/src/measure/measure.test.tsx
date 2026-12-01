import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { App } from '../App';
import { ApiError } from '../api/client';
import { connection, tracked } from '../api/connection';
import { createMockApi, DEMO_PASSWORD, DEMO_USER } from '../api/mock';
import { ApiProvider } from '../context';
import { NOT_AVAILABLE_CODE, type MeasureApi } from './api';
import { MeasureProvider } from './context';
import { classText, deltaTone, formatDelta, isoLimits, zoneOf, zoneRows, ZONES } from './iso';
import { buildHistory, createMockMeasureApi, liveFrame, rng } from './mock';
import { clock, mmss, thaiDate, toCsv, withCsv } from './format';
import { toSetup } from './Measure';

function mount(hash: string, measure: MeasureApi = createMockMeasureApi({ liveIntervalMs: 20, collectSpeed: 60 })) {
  window.location.hash = hash;
  connection.reset();
  const h = createMockApi({ scenario: 'normal', liveIntervalMs: 50 });
  render(
    <ApiProvider value={{ api: tracked(h.api), live: h.live, mock: h }}>
      <MeasureProvider value={measure}>
        <App />
      </MeasureProvider>
    </ApiProvider>,
  );
  return measure;
}

async function login() {
  await userEvent.type(await screen.findByLabelText('ชื่อผู้ใช้'), DEMO_USER);
  await userEvent.type(screen.getByLabelText('รหัสผ่าน'), DEMO_PASSWORD);
  await userEvent.click(screen.getByRole('button', { name: 'เข้าสู่ระบบ' }));
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe('ISO zones', () => {
  it('picks limits by power and base', () => {
    expect(isoLimits(7.5, 'rigid')).toEqual([1.4, 2.8, 4.5]);
    expect(isoLimits(11, 'flex')).toEqual([2.3, 4.5, 7.1]);
    expect(isoLimits(22, 'rigid')).toEqual([2.3, 4.5, 7.1]);
    expect(isoLimits(22, 'flex')).toEqual([3.5, 7.1, 11]);
  });

  it('classifies on the boundary into the worse zone', () => {
    const l = isoLimits(7.5, 'rigid');
    expect([1.39, 1.4, 2.79, 2.8, 4.49, 4.5].map((v) => zoneOf(v, l))).toEqual(['A', 'B', 'B', 'C', 'C', 'D']);
  });

  it('describes the criteria rows, with a custom limit as pass/over', () => {
    expect(zoneRows([1.4, 2.8, 4.5], null).map((r) => r.range)).toEqual(['< 1.4', '1.4 – 2.8', '2.8 – 4.5', '≥ 4.5']);
    expect(zoneRows([1.4, 2.8, 4.5], 3).map((r) => r.z)).toEqual(['ผ่าน', 'เกิน']);
    expect(classText(20, 'flex', null)).toContain('15–300 kW');
    expect(classText(null, 'rigid', null)).toContain('กรอกกำลังมอเตอร์');
  });

  it('shows change as an arrow plus word, not only a colour', () => {
    expect(formatDelta(0.5)).toBe('↑ 0.5');
    expect(formatDelta(-0.5)).toBe('↓ 0.5');
    expect(formatDelta(0.01)).toBe('คงที่');
    expect([0.3, -0.3, 0.1].map(deltaTone)).toEqual(['worse', 'better', 'same']);
  });
});

describe('formatting', () => {
  it('formats Thai dates in UTC+7 and durations', () => {
    expect(thaiDate('2026-11-29T17:30:00Z')).toBe('30 พ.ย.');
    expect(clock('2026-11-29T02:40:00Z')).toBe('09:40');
    expect(mmss(134)).toBe('02:14');
    expect(withCsv('abc')).toBe('abc.csv');
    expect(withCsv('')).toBe('vibration_data.csv');
  });

  it('neutralises spreadsheet formulas and quotes commas in CSV', () => {
    expect(toCsv(['a'], [['=SUM(A1)'], ['x,y'], [-2]])).toBe("a\r\n'=SUM(A1)\r\n\"x,y\"\r\n-2");
  });
});

describe('mock data', () => {
  it('has four machines with weekly history ending in the design zones', () => {
    const h = buildHistory();
    expect(h.map((x) => x.machine.id)).toEqual(['MTR-C', 'MTR-B', 'MTR-E', 'MTR-A']);
    expect(h[0].sessions).toHaveLength(9);
    const zones = h.map((x) => zoneOf(x.sessions[8].rms, isoLimits(x.machine.kw, x.machine.base)));
    expect(zones).toEqual(['D', 'B', 'B', 'A']);
    expect(h[0].sessions[8].cnn?.label).toBe('Unbalance');
    expect(h[3].sessions[8].cnn?.label).toBe('Normal');
  });

  it('builds a live frame whose peaks follow rpm and supply frequency', () => {
    const f = liveFrame({ name: 'm', id: 'm', kw: 7.5, base: 'rigid', rpm: 900, supplyHz: 30, customLimit: null }, 5, 3, rng(1), 'Unbalance', '2026-11-30T00:00:00Z');
    expect(f.peaks.map((p) => p.hz)).toEqual([15, 30, 60]);
    expect(f.waveform.z).toHaveLength(300);
    expect(f.rms.z).toBe(5);
    expect(f.cnn?.label).toBe('Unbalance');
    const sum = Object.values(f.cnn?.probs ?? {}).reduce((a, b) => a + b, 0);
    expect(sum).toBeCloseTo(1, 6);
  });

  it('validates the setup form values', () => {
    const base = { pre: '', name: ' มอเตอร์ ', id: 'M1', kw: '7.5', base: 'rigid' as const, rpm: '', hz: '', custom: '' };
    expect(toSetup(base)).toMatchObject({ name: 'มอเตอร์', id: 'M1', kw: 7.5, rpm: null, supplyHz: null });
    expect(toSetup({ ...base, kw: '' })).toBeNull();
    expect(toSetup({ ...base, kw: '-1' })).toBeNull();
    expect(toSetup({ ...base, id: ' ' })).toBeNull();
  });
});

describe('design colours', () => {
  const css = readFileSync(resolve(process.cwd(), 'src/measure/design.css'), 'utf8');
  const v = (n: string) => new RegExp(`--${n}:\\s*(#[0-9a-fA-F]{6})`).exec(css)![1];
  const lum = (hex: string) => {
    const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  const ratio = (a: string, b: string) => {
    const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };

  it('keeps text pairs at 4.5:1 or better', () => {
    const pairs: [string, string][] = [
      [v('navy'), v('surface')],
      [v('ink-2'), v('surface')],
      [v('ink-3'), v('surface')],
      [v('ink-3'), v('panel')],
      [v('blue-ink'), v('surface')],
      [v('blue-ink'), v('blue-tint')],
      [v('gold-ink'), v('gold-tint')],
      ['#ffffff', v('blue')],
      ...(['A', 'B', 'C', 'D'] as const).map((z): [string, string] => [ZONES[z].ink, ZONES[z].bg]),
    ];
    for (const [fg, bg] of pairs) expect(ratio(fg, bg), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
  });

  it('uses a 44px tap target', () => {
    expect(css).toMatch(/--tap:\s*44px/);
    expect(css).toMatch(/\.vz-btn\s*\{[^}]*min-height:\s*var\(--tap\)/);
  });
});

describe('dashboard', () => {
  it('shows machines, text zone status, trend, insight and history after login', async () => {
    mount('#/');
    await login();
    expect(await screen.findByRole('heading', { name: 'แดชบอร์ด' })).toBeInTheDocument();
    const cards = await screen.findAllByRole('button', { pressed: undefined, name: /kW/ });
    expect(cards).toHaveLength(4);
    expect(within(cards[0]).getByText('Zone D')).toBeInTheDocument();
    expect(screen.getByText(/อยู่โซน D ตั้งแต่/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /ประวัติการวัด · มอเตอร์ C/ })).toBeInTheDocument();
    expect(screen.getAllByRole('row')).toHaveLength(1 + 9);
    expect(screen.getByText('ข้อมูลในหน้านี้เป็นข้อมูลจำลองสำหรับดูหน้าตา ไม่ได้มาจากเซนเซอร์')).toBeInTheDocument();
  });

  it('switches machine when a card is pressed', async () => {
    mount('#/');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: /มอเตอร์ A/ }));
    expect(await screen.findByRole('heading', { name: /ประวัติการวัด · มอเตอร์ A/ })).toBeInTheDocument();
    expect(screen.getByText(/ไม่พบแนวโน้มผิดปกติ/)).toBeInTheDocument();
  });

  it('says plainly when the device has no API for this yet', async () => {
    const real: MeasureApi = { ...createMockMeasureApi(), history: () => Promise.reject(new ApiError('http', 501, 'x', NOT_AVAILABLE_CODE)) };
    mount('#/', real);
    await login();
    expect(await screen.findByText(/API ยังไม่รองรับ/)).toBeInTheDocument();
  });

  it('lets the legacy anomaly screens stay reachable', async () => {
    mount('#/devices');
    await login();
    expect(await screen.findByText('เครื่องจักรทั้งหมดของอุปกรณ์นี้')).toBeInTheDocument();
  });
});

describe('measure', () => {
  it('requires name, id and power before starting', async () => {
    mount('#/measure');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: 'เริ่มวัด' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('กรอกชื่อ รหัสเครื่อง และกำลังมอเตอร์ให้ครบก่อนเริ่มวัด');
  });

  it('updates the criteria card as power and base change', async () => {
    mount('#/measure');
    await login();
    await userEvent.type(await screen.findByLabelText(/กำลังมอเตอร์/), '22');
    expect(screen.getByText(/เครื่องกลุ่ม 15–300 kW · ฐานแข็ง/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /ฐานยืดหยุ่น/ }));
    expect(screen.getByText('< 3.5')).toBeInTheDocument();
  });

  it('runs a live measurement from a preset and saves it to the history', async () => {
    const api = mount('#/measure');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: 'มอเตอร์ C · MTR-C' }));
    expect(screen.getByLabelText(/ชื่อเครื่องจักร/)).toHaveValue('มอเตอร์ C');
    await userEvent.click(screen.getByRole('button', { name: 'เริ่มวัด' }));
    expect(await screen.findByText(/กำลังวัดสด/)).toBeInTheDocument();
    expect(await screen.findByText('ผลทำนาย · 1D-CNN')).toBeInTheDocument();
    expect(screen.getByText('ผลทำนาย · XGBoost')).toBeInTheDocument();
    expect(screen.getByText('การสั่นที่ความถี่มอเตอร์')).toBeInTheDocument();
    // hiding an axis keeps the others
    await userEvent.click(screen.getByRole('button', { name: 'แกน X' }));
    expect(screen.getByRole('button', { name: 'แกน X' })).toHaveAttribute('aria-pressed', 'false');

    await userEvent.click(screen.getByRole('button', { name: 'จบและบันทึกผล' }));
    expect(await screen.findByText('บันทึกผลการวัดแล้ว')).toBeInTheDocument();
    const h = await api.history();
    expect(h.find((x) => x.machine.id === 'MTR-C')!.sessions).toHaveLength(10);
  });

  it('pauses the picture without stopping the measurement', async () => {
    mount('#/measure');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: 'มอเตอร์ A · MTR-A' }));
    await userEvent.click(screen.getByRole('button', { name: 'เริ่มวัด' }));
    await screen.findByText(/กำลังวัดสด/);
    await userEvent.click(screen.getByRole('button', { name: 'หยุดภาพ' }));
    expect(screen.getByText('หยุดภาพไว้ เซ็นเซอร์ยังวัดต่อเบื้องหลัง')).toBeInTheDocument();
  });
});

describe('collect', () => {
  it('walks prepare -> record -> check and updates the counts', async () => {
    mount('#/collect');
    await login();
    expect(await screen.findByText('เฉพาะ Super admin')).toBeInTheDocument();
    expect(await screen.findByText(/จำนวนไฟล์ตามป้าย · 32 ไฟล์/)).toBeInTheDocument();
    expect(screen.getByText(/OTHERS มีน้อย/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'UNBALANCE' }));
    await userEvent.click(screen.getByRole('button', { name: 'เริ่มเก็บ' }));
    expect(await screen.findByText(/เซ็นเซอร์พร้อม/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'เริ่มบันทึก' }));
    expect(await screen.findByText(/ตรวจไฟล์แล้ว/, undefined, { timeout: 3000 })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/จำนวนไฟล์ตามป้าย · 33 ไฟล์/)).toBeInTheDocument());
  });

  it('is blocked for people who are not Super admin', async () => {
    mount('#/collect', createMockMeasureApi({ role: 'user' }));
    await login();
    expect(await screen.findByRole('alert')).toHaveTextContent('หน้านี้ใช้ได้เฉพาะ Super admin');
    expect(screen.queryByRole('link', { name: 'เก็บข้อมูลฝึกโมเดล' })).toBeNull();
  });

  it('refuses an out-of-range duration', async () => {
    mount('#/collect');
    await login();
    const d = await screen.findByLabelText(/ระยะเวลา/);
    await userEvent.clear(d);
    await userEvent.type(d, '2');
    expect(screen.getByRole('button', { name: 'เริ่มเก็บ' })).toBeDisabled();
  });
});

describe('network', () => {
  it('shows status and keeps the connect button off until both fields are filled', async () => {
    mount('#/network');
    await login();
    expect(await screen.findByText('192.168.1.42')).toBeInTheDocument();
    const connect = screen.getAllByRole('button', { name: 'เชื่อมต่อ' }).find((b) => (b as HTMLButtonElement).type === 'submit')!;
    expect(connect).toBeDisabled();
    await userEvent.type(screen.getByLabelText('ชื่อ Wi-Fi (SSID)'), 'Plant-5G');
    await userEvent.type(screen.getByLabelText('รหัสผ่าน'), 'secret-pass');
    expect(connect).toBeEnabled();
  });

  it('clears the password after submitting and never prints it', async () => {
    mount('#/network');
    await login();
    await userEvent.type(await screen.findByLabelText('ชื่อ Wi-Fi (SSID)'), 'Plant-5G');
    await userEvent.type(screen.getByLabelText('รหัสผ่าน'), 'secret-pass');
    await userEvent.click(screen.getAllByRole('button', { name: 'เชื่อมต่อ' }).find((b) => (b as HTMLButtonElement).type === 'submit')!);
    expect(await screen.findByText('ส่งคำสั่งเชื่อม Plant-5G แล้ว')).toBeInTheDocument();
    expect(screen.getByLabelText('รหัสผ่าน')).toHaveValue('');
    expect(document.body.textContent).not.toContain('secret-pass');
  });

  it('switches to a saved network and toggles the hotspot', async () => {
    mount('#/network');
    await login();
    const saved = await screen.findByRole('heading', { name: 'เครือข่ายที่บันทึกไว้' });
    const list = saved.closest('section')!;
    await userEvent.click(within(list).getAllByRole('button', { name: 'เชื่อมต่อ' })[0]);
    expect(await screen.findByText(/ส่งคำสั่งเชื่อม Lab-KMITL แล้ว/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'เปิด hotspot' }));
    expect(await screen.findByRole('button', { name: 'ปิด hotspot' })).toBeInTheDocument();
  });
});
