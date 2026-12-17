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
import { clock, dayKey, dayLabel, mmss, shortDate, toCsv, withCsv } from './format';
import { groupByDay } from './History';
import { toSetup } from './Measure';
import { dominant, sig } from './Motion';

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
  await userEvent.type(await screen.findByLabelText('Username'), DEMO_USER);
  await userEvent.type(screen.getByLabelText('Password'), DEMO_PASSWORD);
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe('ISO zones', () => {
  it('uses one set of limits up to 15 kW, whatever the base', () => {
    expect(isoLimits(0.37, 'rigid')).toEqual([0.71, 1.8, 4.5]);
    expect(isoLimits(15, 'flex')).toEqual([0.71, 1.8, 4.5]);
  });

  it('picks ISO 10816-3 limits by group and base above 15 kW', () => {
    expect(isoLimits(22, 'rigid')).toEqual([1.4, 2.8, 4.5]);
    expect(isoLimits(300, 'flex')).toEqual([2.3, 4.5, 7.1]);
    expect(isoLimits(315, 'rigid')).toEqual([2.3, 4.5, 7.1]);
    expect(isoLimits(315, 'flex')).toEqual([3.5, 7.1, 11]);
  });

  it('classifies on the boundary into the worse zone', () => {
    const l = isoLimits(22, 'rigid');
    expect([1.39, 1.4, 2.79, 2.8, 4.49, 4.5].map((v) => zoneOf(v, l))).toEqual(['A', 'B', 'B', 'C', 'C', 'D']);
  });

  it('describes the criteria rows, with a custom limit as pass/over', () => {
    expect(zoneRows([1.4, 2.8, 4.5], null).map((r) => r.range)).toEqual(['< 1.4', '1.4 – 2.8', '2.8 – 4.5', '≥ 4.5']);
    expect(zoneRows([1.4, 2.8, 4.5], 3).map((r) => r.z)).toEqual(['Pass', 'Over']);
    expect(classText(20, 'flex', null)).toContain('ISO 10816-3 Group 2');
    expect(classText(7.5, 'flex', null)).toBe('ISO 10816-1 Class I (up to 15 kW)');
    expect(classText(null, 'rigid', null)).toContain('Enter motor power');
  });

  it('shows change as an arrow plus word, not only a colour', () => {
    expect(formatDelta(0.5)).toBe('↑ 0.5');
    expect(formatDelta(-0.5)).toBe('↓ 0.5');
    expect(formatDelta(0.01)).toBe('steady');
    expect([0.3, -0.3, 0.1].map(deltaTone)).toEqual(['worse', 'better', 'same']);
  });
});

describe('formatting', () => {
  it('formats Thai dates in UTC+7 and durations', () => {
    expect(shortDate('2026-11-29T17:30:00Z')).toBe('Nov 30');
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
    expect(zones).toEqual(['D', 'C', 'C', 'B']); // all four demo motors are Class I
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
    const base = { pre: '', name: ' Motor ', id: 'M1', kw: '7.5', base: 'rigid' as const, rpm: '', hz: '', custom: '' };
    expect(toSetup(base)).toMatchObject({ name: 'Motor', id: 'M1', kw: 7.5, rpm: null, supplyHz: null });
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

  it('keeps white text on every solid blue button, links included', () => {
    // `.vz a { color: inherit }` must not win over the primary button colour
    expect(css).toMatch(/\.vz \.vz-btn--primary,\s*\.vz \.vz-btn--primary:visited,\s*\.vz \.vz-btn--primary:hover \{[^}]*color: #fff/);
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
    expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument();
    const cards = await screen.findAllByRole('button', { pressed: undefined, name: /kW/ });
    expect(cards).toHaveLength(4);
    expect(within(cards[0]).getByText('Zone D')).toBeInTheDocument();
    expect(screen.getByText(/In zone D since/)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Measurement history/ })).not.toBeInTheDocument(); // own page now
    expect(screen.getByRole('link', { name: 'All measurements' })).toHaveAttribute('href', '#/history');
    expect(screen.getByText('The data on this page is simulated to show the layout. It does not come from the sensor.')).toBeInTheDocument();
  });

  it('switches machine when a card is pressed', async () => {
    mount('#/');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: /Motor A/ }));
    expect(await screen.findByRole('heading', { name: /Vibration trend · Motor A/ })).toBeInTheDocument();
    expect(screen.getByText(/No abnormal trend/)).toBeInTheDocument();
  });

  it('says plainly when the device has no API for this yet', async () => {
    const real: MeasureApi = { ...createMockMeasureApi(), history: () => Promise.reject(new ApiError('http', 501, 'x', NOT_AVAILABLE_CODE)) };
    mount('#/', real);
    await login();
    expect(await screen.findByText(/the API does not support it/)).toBeInTheDocument();
  });

});

describe('measurement history', () => {
  it('is its own page, grouped by day, newest first', async () => {
    mount('#/history');
    await login();
    expect(await screen.findByRole('heading', { name: 'Measurement history' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Dashboard' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Measurement history' })).toHaveAttribute('aria-current', 'page');
    expect(await screen.findByRole('heading', { name: /Measurement history · Motor C/ })).toBeInTheDocument();
    const days = screen.getAllByRole('rowgroup').filter((g) => g.getAttribute('aria-label'));
    expect(days).toHaveLength(9); // the demo has one measurement a week
    await userEvent.click(screen.getByRole('button', { name: /Motor A · MTR-A/ }));
    expect(await screen.findByRole('heading', { name: /Measurement history · Motor A/ })).toBeInTheDocument();
  });

  it('deletes one day after confirming and keeps the other days', async () => {
    const api = mount('#/history');
    await login();
    await screen.findByRole('heading', { name: /Measurement history · Motor C/ });
    const before = (await api.history()).find((h) => h.machine.id === 'MTR-C')!.sessions;
    const newestDay = dayKey(before[before.length - 1].at);
    const group = screen.getByRole('rowgroup', { name: dayLabel(newestDay) });
    await userEvent.click(within(group).getByRole('button', { name: 'Delete this day' }));
    expect(within(group).getByRole('alert')).toHaveTextContent(/This cannot be undone/);
    await userEvent.click(within(group).getByRole('button', { name: 'Cancel' }));
    expect((await api.history()).find((h) => h.machine.id === 'MTR-C')!.sessions).toHaveLength(before.length);
    await userEvent.click(within(group).getByRole('button', { name: 'Delete this day' }));
    await userEvent.click(within(group).getByRole('button', { name: 'Yes, delete this day' }));
    expect(await screen.findByText(/Deleted 1 measurement of/)).toBeInTheDocument();
    const after = (await api.history()).find((h) => h.machine.id === 'MTR-C')!.sessions;
    expect(after).toHaveLength(before.length - 1);
    expect(after.some((s) => dayKey(s.at) === newestDay)).toBe(false);
    await waitFor(() => expect(screen.queryByRole('rowgroup', { name: dayLabel(newestDay) })).not.toBeInTheDocument());
  });

  it('lets other users delete only the measurements they saved', async () => {
    const api = mount('#/history', createMockMeasureApi({ role: 'user' }));
    await login();
    await screen.findByRole('heading', { name: /Measurement history · Motor C/ });
    const before = (await api.history()).find((h) => h.machine.id === 'MTR-C')!.sessions;
    // the demo user is Engineer 1; Engineer 2 saved every third measurement, the newest among them
    expect(before.filter((s) => s.by === 'Engineer 1')).toHaveLength(6);
    expect(screen.queryByRole('button', { name: 'Delete this day' })).not.toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Delete my measurements (1)' })).toHaveLength(6);
    const newest = screen.getByRole('rowgroup', { name: dayLabel(dayKey(before[before.length - 1].at)) });
    expect(within(newest).queryByRole('button', { name: /Delete/ })).not.toBeInTheDocument(); // Engineer 2's

    const mineDay = dayKey(before.filter((s) => s.by === 'Engineer 1').at(-1)!.at);
    const group = screen.getByRole('rowgroup', { name: dayLabel(mineDay) });
    await userEvent.click(within(group).getByRole('button', { name: 'Delete my measurements (1)' }));
    expect(within(group).getByRole('alert')).toHaveTextContent(/Delete your 1 measurement of Motor C/);
    await userEvent.click(within(group).getByRole('button', { name: 'Yes, delete mine' }));
    expect(await screen.findByText(/Deleted 1 measurement of/)).toBeInTheDocument();
    const after = (await api.history()).find((h) => h.machine.id === 'MTR-C')!.sessions;
    expect(after).toHaveLength(before.length - 1);
    expect(after.filter((s) => s.by === 'Engineer 2')).toHaveLength(3); // nobody else's was touched
  });

  it('keeps measurements of other people on a day when a user deletes theirs', async () => {
    const api = createMockMeasureApi({ role: 'user' });
    const h = (await api.history()).find((x) => x.machine.id === 'MTR-C')!;
    const day = dayKey(h.sessions[0].at);
    await api.saveSession({ ...h.sessions[0], at: h.sessions[0].at, by: 'Engineer 2' });
    expect(await api.deleteHistoryDay('MTR-C', day)).toEqual({ deleted: 1, kept: 1 });
  });

  it('uses the Thai calendar day and groups sessions by it', () => {
    expect(dayKey('2026-12-07T16:59:59Z')).toBe('2026-12-07');
    expect(dayKey('2026-12-07T17:00:00.000Z')).toBe('2026-12-08'); // 00:00 in UTC+7
    expect(dayLabel('2026-12-08')).toBe('Tue 8 Dec 2026');
    const s = (at: string, rms: number) => ({ machineId: 'm', at, durationSec: 60, rms, cnn: null, by: 'a' });
    const g = groupByDay([s('2026-12-06T03:00:00Z', 1), s('2026-12-08T02:00:00Z', 2), s('2026-12-08T05:00:00Z', 3)]);
    expect(g.map((d) => d.day)).toEqual(['2026-12-08', '2026-12-06']);
    expect(g[0].rows.map((r) => [r.s.rms, r.prev])).toEqual([[3, 2], [2, 1]]);
    expect(g[1].rows[0].prev).toBeNull();
  });
});

describe('measure', () => {
  it('requires name, id and power before starting', async () => {
    mount('#/measure');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: 'Start measuring' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Enter the name, machine ID and motor power before starting');
  });

  it('updates the criteria card as power and base change', async () => {
    mount('#/measure');
    await login();
    await userEvent.type(await screen.findByLabelText(/Motor power/), '22');
    expect(screen.getByText(/ISO 10816-3 Group 2 \(15–300 kW\) · Rigid base/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Flexible base/ }));
    expect(screen.getByText('< 2.3')).toBeInTheDocument();
    // a small motor has one set of limits, so the base choice is off
    const power = screen.getByLabelText(/Motor power/);
    await userEvent.clear(power);
    await userEvent.type(power, '7.5');
    expect(screen.getByRole('button', { name: /Flexible base/ })).toBeDisabled();
    expect(screen.getByText('< 0.71')).toBeInTheDocument();
  });

  it('runs a live measurement from a preset and saves it to the history', async () => {
    const api = mount('#/measure');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: 'Motor C · MTR-C' }));
    expect(screen.getByLabelText(/Machine name/)).toHaveValue('Motor C');
    await userEvent.click(screen.getByRole('button', { name: 'Start measuring' }));
    expect(await screen.findByText(/Measuring live/)).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Fault diagnosis' })).toBeInTheDocument();
    expect(screen.getByText('Vibration at motor frequencies')).toBeInTheDocument();
    // hiding an axis keeps the others
    await userEvent.click(screen.getByRole('button', { name: 'Axis X' }));
    expect(screen.getByRole('button', { name: 'Axis X' })).toHaveAttribute('aria-pressed', 'false');

    await userEvent.click(screen.getByRole('button', { name: 'Finish and save' }));
    expect(await screen.findByText('Measurement saved')).toBeInTheDocument();
    const h = await api.history();
    expect(h.find((x) => x.machine.id === 'MTR-C')!.sessions).toHaveLength(10);
  });

  it('pauses the picture without stopping the measurement', async () => {
    mount('#/measure');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: 'Motor A · MTR-A' }));
    await userEvent.click(screen.getByRole('button', { name: 'Start measuring' }));
    await screen.findByText(/Measuring live/);
    await userEvent.click(screen.getByRole('button', { name: 'Freeze view' }));
    expect(screen.getByText('The view is frozen. The sensor keeps measuring in the background.')).toBeInTheDocument();
  });
});

describe('live changes and displacement', () => {
  it('changes rpm and supply while measuring without starting over, and saves the new values', async () => {
    const api = mount('#/measure');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: 'Motor C · MTR-C' }));
    await userEvent.click(screen.getByRole('button', { name: 'Start measuring' }));
    await screen.findByText(/Measuring live/);
    expect(screen.getByText('X displacement')).toBeInTheDocument();
    expect(screen.getAllByText('µm p-p')).toHaveLength(3);
    const form = screen.getByRole('form', { name: 'Motor frequencies' });
    const apply = within(form).getByRole('button', { name: 'Apply while measuring' });
    expect(apply).toBeDisabled(); // nothing changed yet
    const rpm = within(form).getByLabelText('Speed (rpm)');
    await userEvent.clear(rpm);
    await userEvent.type(rpm, '1500');
    await userEvent.click(apply);
    expect(await within(form).findByText(/Updated/)).toBeInTheDocument();
    expect(screen.getByText(/1500 rpm/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText('25.0').length).toBeGreaterThan(0)); // 1× line moved to 25 Hz
    expect(screen.getByText(/Measuring live/)).toBeInTheDocument(); // still the same session
    await userEvent.click(screen.getByRole('button', { name: 'Finish and save' }));
    await screen.findByText('Measurement saved');
    expect((await api.history()).find((x) => x.machine.id === 'MTR-C')!.machine.rpm).toBe(1500);
  });

  it('refuses a negative rpm', async () => {
    mount('#/measure');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: 'Motor A · MTR-A' }));
    await userEvent.click(screen.getByRole('button', { name: 'Start measuring' }));
    await screen.findByText(/Measuring live/);
    const form = screen.getByRole('form', { name: 'Motor frequencies' });
    const hz = within(form).getByLabelText('Supply (Hz)');
    await userEvent.clear(hz);
    await userEvent.type(hz, '-5');
    await userEvent.click(within(form).getByRole('button', { name: 'Apply while measuring' }));
    expect(within(form).getByText('Enter positive numbers, or leave blank')).toBeInTheDocument();
  });

  it('gives the mock frame a displacement that matches the velocity', () => {
    const f = liveFrame({ name: 'm', id: 'm', kw: 5, base: 'rigid', rpm: 1500, supplyHz: null, customLimit: null }, 2, 5, rng(1), 'Normal', 'x');
    // 25 Hz sine: p-p displacement = 2·√2·v_rms / ω, mm -> µm
    expect(f.displacement.z).toBeCloseTo(((2 * Math.SQRT2 * 2) / (2 * Math.PI * 25)) * 1000, 3);
    expect(f.motion).toBeNull();
  });
});

describe('menu', () => {
  it('folds into an icon rail, remembers it and keeps the links named', async () => {
    mount('#/');
    await login();
    const fold = await screen.findByRole('button', { name: 'Collapse menu' });
    await userEvent.click(fold);
    expect(screen.getByRole('button', { name: 'Expand menu' })).toHaveAttribute('aria-expanded', 'false');
    expect(localStorage.getItem('vz.menuCollapsed')).toBe('1');
    expect(document.querySelector('.vz')).toHaveClass('vz--collapsed');
    expect(screen.getByRole('link', { name: 'Measure & ISO' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Expand menu' }));
    expect(localStorage.getItem('vz.menuCollapsed')).toBe('0');
  });

  it('opens as a drawer on phones and closes on navigation or Escape', async () => {
    mount('#/');
    await login();
    const open = await screen.findByRole('button', { name: 'Open menu' });
    await userEvent.click(open);
    expect(document.querySelector('.vz')).toHaveClass('vz--nav-open');
    expect(open).toHaveAttribute('aria-expanded', 'true');
    await userEvent.keyboard('{Escape}');
    expect(document.querySelector('.vz')).not.toHaveClass('vz--nav-open');
    await userEvent.click(open);
    await userEvent.click(screen.getByRole('link', { name: 'Measure & ISO' }));
    await waitFor(() => expect(document.querySelector('.vz')).not.toHaveClass('vz--nav-open'));
  });
});

describe('6-axis motion', () => {
  it('shows linear and rotation arrows with numbers for a super admin', async () => {
    mount('#/motion');
    await login();
    expect(await screen.findByRole('link', { name: '6-axis motion' })).toHaveAttribute('aria-current', 'page');
    await userEvent.click(await screen.findByRole('button', { name: 'Start measuring' }));
    expect(await screen.findByRole('img', { name: /Linear displacement: X .* micrometres/ })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /Rotation: about X .* degrees/ })).toBeInTheDocument();
    // the demo moves most along Z and rocks most about Y; said in words, not only by arrow length
    expect(screen.getByText(/Moves most/).textContent).toMatch(/along Z.*about Y/);
    expect(screen.getAllByRole('table')).toHaveLength(2);
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }));
    expect(screen.getByRole('button', { name: 'Start measuring' })).toBeInTheDocument();
  });

  it('is blocked and hidden for people who are not Super admin', async () => {
    mount('#/motion', createMockMeasureApi({ role: 'user', liveIntervalMs: 20 }));
    await login();
    expect(await screen.findByText('This page is for Super admins only')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: '6-axis motion' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Start measuring' })).not.toBeInTheDocument();
  });

  it('formats and ranks axes', () => {
    expect([0, 0.012345, 4.5678, 154.4].map(sig)).toEqual(['0', '0.0123', '4.57', '154']);
    const a = { pos: 1, neg: 1, pp: 2, rms: 1 };
    expect(dominant({ x: a, y: { ...a, pp: 5 }, z: a })).toBe('y');
  });
});

describe('collect', () => {
  it('walks prepare -> record -> check and updates the counts', async () => {
    mount('#/collect');
    await login();
    expect(await screen.findByText('Super admin only')).toBeInTheDocument();
    expect(await screen.findByText(/Files per label · 32 files/)).toBeInTheDocument();
    expect(screen.getByText(/OTHERS has few files/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'UNBALANCE' }));
    await userEvent.click(screen.getByRole('button', { name: 'Start' }));
    expect(await screen.findByText(/Sensor ready/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Record' }));
    expect(await screen.findByText(/File checked/, undefined, { timeout: 3000 })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/Files per label · 33 files/)).toBeInTheDocument());
  });

  it('is blocked for people who are not Super admin', async () => {
    mount('#/collect', createMockMeasureApi({ role: 'user' }));
    await login();
    expect(await screen.findByRole('alert')).toHaveTextContent('This page is for Super admins only');
    expect(screen.queryByRole('link', { name: 'Data collection' })).toBeNull();
  });

  it('previews the latest recording and deletes selected ones after confirming', async () => {
    mount('#/collect');
    await login();
    expect(await screen.findByRole('img', { name: 'Time domain graph' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'FFT domain graph' })).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Velocity statistics' })).toHaveTextContent('RMS');
    const peaks = screen.getByRole('table', { name: 'FFT peaks' });
    expect(peaks).toHaveTextContent('25.0 Hz');
    const threshold = screen.getByLabelText('FFT threshold (mm/s)');
    await userEvent.clear(threshold);
    await userEvent.type(threshold, '100');
    expect(screen.getByRole('table', { name: 'FFT peaks' })).not.toHaveTextContent('Hz ');
    expect(screen.getByRole('table', { name: 'FFT peaks' })).toHaveTextContent('No peak');
    const remove = screen.getByRole('button', { name: 'Delete selected (0)' });
    expect(remove).toBeDisabled();
    await userEvent.click(screen.getAllByRole('checkbox', { name: /^Select .*\.csv/ })[0]);
    await userEvent.click(screen.getByRole('button', { name: 'Delete selected (1)' }));
    await userEvent.click(screen.getByRole('button', { name: 'Yes, delete' }));
    await waitFor(() => expect(screen.getByText(/Files per label · 31 files/)).toBeInTheDocument());
  });

  it('refuses an out-of-range duration', async () => {
    mount('#/collect');
    await login();
    const d = await screen.findByLabelText(/Duration/);
    await userEvent.clear(d);
    await userEvent.type(d, '2');
    expect(screen.getByRole('button', { name: 'Start' })).toBeDisabled();
  });
});

describe('fault diagnosis', () => {
  it('shows both models side by side with a verdict and the class comparison', async () => {
    mount('#/diagnosis');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: /Diagnose Motor C/ }));
    expect(await screen.findByRole('region', { name: 'Diagnosis result' })).toBeInTheDocument();
    expect(await screen.findByText('Class-by-class comparison')).toBeInTheDocument();
    expect(screen.getAllByRole('heading', { name: /^(1D-CNN|XGBoost)$/ })).toHaveLength(2);
    expect(screen.getByText(/Stability/)).toBeInTheDocument();
  });

  it('has a menu entry and no legacy anomaly-detector entry', async () => {
    mount('#/');
    await login();
    expect(await screen.findByRole('link', { name: /Fault diagnosis/ })).toBeInTheDocument();
    expect(screen.queryByText(/anomaly detection/i)).toBeNull();
  });
});

describe('network', () => {
  it('shows status and keeps the connect button off until both fields are filled', async () => {
    mount('#/network');
    await login();
    expect(await screen.findByText('192.168.1.42')).toBeInTheDocument();
    const connect = screen.getAllByRole('button', { name: 'Connect' }).find((b) => (b as HTMLButtonElement).type === 'submit')!;
    expect(connect).toBeDisabled();
    await userEvent.type(screen.getByLabelText('Wi-Fi name (SSID)'), 'Plant-5G');
    await userEvent.type(screen.getByLabelText('Password'), 'secret-pass');
    expect(connect).toBeEnabled();
  });

  it('clears the password after submitting and never prints it', async () => {
    mount('#/network');
    await login();
    await userEvent.type(await screen.findByLabelText('Wi-Fi name (SSID)'), 'Plant-5G');
    await userEvent.type(screen.getByLabelText('Password'), 'secret-pass');
    await userEvent.click(screen.getAllByRole('button', { name: 'Connect' }).find((b) => (b as HTMLButtonElement).type === 'submit')!);
    expect(await screen.findByText('Connection to Plant-5G requested')).toBeInTheDocument();
    expect(screen.getByLabelText('Password')).toHaveValue('');
    expect(document.body.textContent).not.toContain('secret-pass');
  });

  it('switches to a saved network and toggles the hotspot', async () => {
    mount('#/network');
    await login();
    const saved = await screen.findByRole('heading', { name: 'Saved networks' });
    const list = saved.closest('section')!;
    await userEvent.click(within(list).getAllByRole('button', { name: 'Connect' })[0]);
    expect(await screen.findByText(/Connection to Lab-KMITL requested/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Turn on hotspot' }));
    expect(await screen.findByRole('button', { name: 'Turn off hotspot' })).toBeInTheDocument();
  });
});
