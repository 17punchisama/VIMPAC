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
import { clock, mmss, shortDate, toCsv, withCsv } from './format';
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
    expect(screen.getByRole('heading', { name: /Measurement history · Motor C/ })).toBeInTheDocument();
    expect(screen.getAllByRole('row')).toHaveLength(1 + 9);
    expect(screen.getByText('The data on this page is simulated to show the layout. It does not come from the sensor.')).toBeInTheDocument();
  });

  it('switches machine when a card is pressed', async () => {
    mount('#/');
    await login();
    await userEvent.click(await screen.findByRole('button', { name: /Motor A/ }));
    expect(await screen.findByRole('heading', { name: /Measurement history · Motor A/ })).toBeInTheDocument();
    expect(screen.getByText(/No abnormal trend/)).toBeInTheDocument();
  });

  it('says plainly when the device has no API for this yet', async () => {
    const real: MeasureApi = { ...createMockMeasureApi(), history: () => Promise.reject(new ApiError('http', 501, 'x', NOT_AVAILABLE_CODE)) };
    mount('#/', real);
    await login();
    expect(await screen.findByText(/the API does not support it/)).toBeInTheDocument();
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
