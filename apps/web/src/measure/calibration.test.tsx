import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { App } from '../App';
import { connection, tracked } from '../api/connection';
import { createMockApi, DEMO_PASSWORD, DEMO_USER } from '../api/mock';
import { ApiProvider } from '../context';
import { MeasureProvider } from './context';
import { createMockMeasureApi } from './mock';
import { diffText } from './Reference';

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
  it('writes the difference with a sign and one decimal', () => {
    expect(diffText(10)).toBe('+10.0 %');
    expect(diffText(-4.25)).toBe('−4.3 %');
    expect(diffText(0)).toBe('0.0 %');
    expect(diffText(null)).toBe('—');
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

  it('records the reference sensor, stores it, and warns until the mapping is saved', async () => {
    await open();
    const card = await screen.findByRole('region', { name: /Reference sensor/ });
    await userEvent.click(within(card).getByRole('button', { name: 'Start recording' }));
    expect(await within(card).findByText(/Stored as reading 1/)).toBeInTheDocument();
    expect(within(card).getAllByRole('alert')[0]).toHaveTextContent('No sensor mapping has been saved');
    const stored = within(card).getByRole('region', { name: 'Stored reference readings' });
    expect(within(stored).getByText('4.20')).toBeInTheDocument();
    await userEvent.click(within(stored).getByRole('button', { name: 'Delete reading 1' }));
    expect(await within(stored).findByText('Nothing stored yet.')).toBeInTheDocument();
  });

  it('shows a live view without storing anything', async () => {
    await open();
    const card = await screen.findByRole('region', { name: /Reference sensor/ });
    await userEvent.click(within(card).getByRole('button', { name: 'Live view' }));
    const live = await within(card).findByRole('region', { name: 'Live reference reading' });
    expect(within(live).getByText('Velocity RMS now')).toBeInTheDocument();
    expect(within(live).getByText('Min, 20 s')).toBeInTheDocument();
    expect(within(card).getByRole('button', { name: 'Stop' })).toBeInTheDocument();
    await userEvent.click(within(card).getByRole('button', { name: 'Stop' }));
    expect(within(card).getByText('Nothing stored yet.')).toBeInTheDocument();
    expect(within(card).getByRole('button', { name: 'Live view' })).toBeInTheDocument();
  });

  it('pairs a reading with the main sensor of the chosen machine', async () => {
    await open();
    const card = await screen.findByRole('region', { name: /Reference sensor/ });
    const machine = within(card).getByLabelText('Machine');
    await waitFor(() => expect(within(machine).getAllByRole('option').length).toBeGreaterThan(1));
    await userEvent.selectOptions(machine, within(machine).getAllByRole('option')[1].getAttribute('value')!);
    await userEvent.click(within(card).getByRole('button', { name: 'Start recording' }));
    const stored = await within(card).findByRole('region', { name: 'Stored reference readings' });
    expect(await within(stored).findByText(/^[+−]\d+\.\d %$/)).toBeInTheDocument();
  });

  it('checks the mapping points and has no filter fields any more', async () => {
    await open();
    const form = await screen.findByRole('form', { name: 'Sensor mapping' });
    expect(within(form).queryByLabelText(/Low-pass/)).toBeNull();
    const b = within(form).getByLabelText('Point B · volts at the ADC input (V)');
    expect(b).toHaveValue('5');
    await userEvent.clear(b);
    await userEvent.type(b, '1'); // the same as point A
    expect(within(form).getByRole('button', { name: 'Save mapping' })).toBeDisabled();
    await userEvent.clear(b);
    await userEvent.type(b, '4');
    expect(within(form).getByRole('button', { name: 'Save mapping' })).toBeEnabled();
  });
});
