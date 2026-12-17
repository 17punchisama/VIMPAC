import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { App } from '../App';
import { connection, tracked } from '../api/connection';
import { createMockApi, DEMO_PASSWORD, DEMO_USER } from '../api/mock';
import { ApiProvider } from '../context';
import { MeasureProvider } from './context';
import { createMockMeasureApi } from './mock';
import { dominantHz, referenceCsv } from './Reference';
import type { HsFrame } from './types';

async function open(role: 'user' | 'super_admin' = 'super_admin') {
  window.location.hash = '#/calibration';
  connection.reset();
  const h = createMockApi({ scenario: 'normal', liveIntervalMs: 50 });
  render(
    <ApiProvider value={{ api: tracked(h.api), live: h.live, mock: h }}>
      <MeasureProvider value={createMockMeasureApi({ role, liveIntervalMs: 40, collectSpeed: 100 })}>
        <App />
      </MeasureProvider>
    </ApiProvider>,
  );
  await userEvent.type(await screen.findByLabelText('Username'), DEMO_USER);
  await userEvent.type(screen.getByLabelText('Password'), DEMO_PASSWORD);
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe('calibration helpers', () => {
  it('finds the strongest line inside the velocity band only', () => {
    expect(dominantHz([0, 5, 10, 25, 50], [9, 8, 1, 4, 2])).toBe(25);
    expect(dominantHz([0, 5], [1, 2])).toBeNull();
  });

  it('writes a reading as CSV in the units of a normal measurement', () => {
    const frame = { rms: 2.5, displacement: 12, min20: 2, mean20: 2.4, max20: 3, peakAccel: 4, at: 'T', sampleRateHz: 860, dropPct: 0, clipping: false, peaks: [], spectrum: { hz: [0, 25], v: [0, 1.5] } } as unknown as HsFrame;
    const csv = referenceCsv(frame, { point: '=HYPERLINK("x")', rpm: 1500, supplyHz: null });
    expect(csv).toContain('velocity RMS (mm/s),2.5');
    expect(csv).toContain('strongest frequency (Hz),25');
    expect(csv).toContain('measurement point,"HYPERLINK(""x"")"');
  });
});

describe('calibration page', () => {
  it('is in the menu and open only for a super admin', async () => {
    await open('user');
    expect(await screen.findByText('This page is for Super admins only')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Calibration' })).toBeNull();
  });

  it('records the noise profile here', async () => {
    await open();
    expect(await screen.findByRole('link', { name: 'Calibration' })).toBeInTheDocument();
    const card = await screen.findByRole('region', { name: 'Noise profile' });
    const duration = within(card).getByLabelText('Duration (seconds)');
    await userEvent.clear(duration);
    await userEvent.type(duration, '10');
    expect(within(card).getByText('Set a duration of 20–600 seconds')).toBeInTheDocument();
    await userEvent.clear(duration);
    await userEvent.type(duration, '20');
    await userEvent.click(within(card).getByRole('button', { name: 'Start' }));
    await userEvent.click(await within(card).findByRole('button', { name: 'Record' }));
    expect(await within(card).findByText(/Noise profile saved\. It is applied/)).toBeInTheDocument();
  });

  it('reads the reference sensor, and warns until the mapping is saved', async () => {
    await open();
    const card = await screen.findByRole('region', { name: /Reference sensor/ });
    await userEvent.click(within(card).getByRole('button', { name: 'Start reading' }));
    expect(await within(card).findByText('Velocity RMS')).toBeInTheDocument();
    expect(within(card).getByRole('alert')).toHaveTextContent('No sensor mapping has been saved');
    expect(within(card).getByRole('button', { name: 'Save result (CSV)' })).toBeDisabled();
  });

  it('shows the filter cutoffs, accepts them empty, and rejects a zero cutoff', async () => {
    await open();
    const form = await screen.findByRole('form', { name: 'Sensor mapping' });
    const lp = within(form).getByLabelText(/Low-pass in front of the pin/);
    expect(lp).toHaveValue('338.6');
    await userEvent.clear(lp);
    expect(within(form).getByRole('button', { name: 'Save mapping' })).toBeEnabled();
    await userEvent.type(lp, '0');
    expect(within(form).getByRole('button', { name: 'Save mapping' })).toBeDisabled();
  });

  it('tells what was corrected in the live reading', async () => {
    await open();
    const card = await screen.findByRole('region', { name: /Reference sensor/ });
    await userEvent.click(within(card).getByRole('button', { name: 'Start reading' }));
    expect(await within(card).findByText(/Corrected for the ADS1115.s averaging, low-pass 339 Hz \(10/)).toBeInTheDocument();
    await userEvent.click(within(card).getByRole('button', { name: 'Stop' }));
  });
});
