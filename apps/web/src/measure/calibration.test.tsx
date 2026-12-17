import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { App } from '../App';
import { connection, tracked } from '../api/connection';
import { createMockApi, DEMO_PASSWORD, DEMO_USER } from '../api/mock';
import { ApiProvider } from '../context';
import { MeasureProvider } from './context';
import { createMockMeasureApi } from './mock';
import { diffPct, dominantHz } from './Reference';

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

  it('reports the difference to the reference in percent', () => {
    expect(diffPct(1.1, 1)).toBeCloseTo(10);
    expect(diffPct(0.9, 1)).toBeCloseTo(-10);
    expect(diffPct(1, 0)).toBeNull();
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

  it('reads the reference sensor, warns until the mapping is saved, and compares with the GY-521', async () => {
    await open();
    const card = await screen.findByRole('region', { name: /Reference sensor/ });
    await userEvent.click(within(card).getByRole('button', { name: 'Start reading' }));
    expect(await within(card).findByText('Velocity RMS')).toBeInTheDocument();
    expect(within(card).getByRole('alert')).toHaveTextContent('No sensor mapping has been saved');
    const cmp = await within(card).findByRole('region', { name: 'Comparison' }, { timeout: 4000 });
    expect(await within(cmp).findByText('Velocity RMS (mm/s)')).toBeInTheDocument();
    await userEvent.click(within(card).getByRole('button', { name: 'Stop' }));
  });

  it('refuses a mapping whose two points coincide', async () => {
    await open();
    const form = await screen.findByRole('form', { name: 'Sensor mapping' });
    const bv = within(form).getByLabelText(/Point B · volts/);
    await userEvent.clear(bv);
    await userEvent.type(bv, '3');
    expect(within(form).getByRole('button', { name: 'Save mapping' })).toBeDisabled();
    await userEvent.clear(bv);
    await userEvent.type(bv, '0.6');
    await userEvent.click(within(form).getByRole('button', { name: 'Save mapping' }));
    expect(await within(form).findByText(/Saved\./)).toBeInTheDocument();
  });

  it('shows the filter cutoffs, accepts them empty, and rejects a zero cutoff', async () => {
    await open();
    const form = await screen.findByRole('form', { name: 'Sensor mapping' });
    const lp = within(form).getByLabelText(/Low-pass in front of the pin/);
    expect(lp).toHaveValue('723.4');
    await userEvent.clear(lp);
    expect(within(form).getByRole('button', { name: 'Save mapping' })).toBeEnabled();
    await userEvent.type(lp, '0');
    expect(within(form).getByRole('button', { name: 'Save mapping' })).toBeDisabled();
  });

  it('tells what was corrected in the live reading', async () => {
    await open();
    const card = await screen.findByRole('region', { name: /Reference sensor/ });
    await userEvent.click(within(card).getByRole('button', { name: 'Start reading' }));
    expect(await within(card).findByText(/Corrected for 8× averaging in the Arduino, low-pass 723 Hz, high-pass 1\.6 Hz/)).toBeInTheDocument();
    await userEvent.click(within(card).getByRole('button', { name: 'Stop' }));
  });
});
