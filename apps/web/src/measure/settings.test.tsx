import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { App } from '../App';
import { connection, tracked } from '../api/connection';
import { createMockApi, DEMO_PASSWORD, DEMO_USER } from '../api/mock';
import { ApiProvider } from '../context';
import { MeasureProvider } from './context';
import { createMockMeasureApi } from './mock';

async function open(hash: string, role: 'user' | 'super_admin' = 'super_admin') {
  window.location.hash = hash;
  connection.reset();
  const h = createMockApi({ scenario: 'normal', liveIntervalMs: 50 });
  render(
    <ApiProvider value={{ api: tracked(h.api), live: h.live, mock: h }}>
      <MeasureProvider value={createMockMeasureApi({ role })}>
        <App />
      </MeasureProvider>
    </ApiProvider>,
  );
  await userEvent.type(await screen.findByLabelText('Username'), DEMO_USER);
  await userEvent.type(screen.getByLabelText('Password'), DEMO_PASSWORD);
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
}

const users = () => screen.getByRole('region', { name: 'Users' });

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe('settings', () => {
  it('lets a super admin add a user and delete it after confirming', async () => {
    await open('#/settings');
    const form = await screen.findByRole('form', { name: 'Add user' });
    await userEvent.type(within(form).getByLabelText(/^Username/), 'NewPerson');
    await userEvent.type(within(form).getByLabelText(/^Initial password/), 'a long password');
    await userEvent.click(within(form).getByRole('button', { name: 'Add user' }));
    expect(await within(users()).findByText('newperson')).toBeInTheDocument();
    await userEvent.click(within(users()).getByRole('button', { name: 'Delete newperson' }));
    await userEvent.click(within(users()).getByRole('button', { name: 'Yes, delete' }));
    expect(await screen.findByText('User newperson deleted')).toBeInTheDocument();
  });

  it('shows a plain user only their password and the device', async () => {
    await open('#/settings', 'user');
    expect(await screen.findByRole('heading', { name: 'My password' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Add user' })).toBeNull();
    expect(screen.queryByRole('heading', { name: 'Activity log' })).toBeNull();
  });

  it('records noise through the NOISE label, without a checkbox', async () => {
    await open('#/collect');
    const group = await screen.findByRole('group', { name: 'Machine condition label' });
    expect(screen.queryByRole('checkbox', { name: /noise/i })).toBeNull();
    await userEvent.click(within(group).getByRole('button', { name: 'NOISE' }));
    expect(screen.getByText('NOISE writes no CSV file')).toBeInTheDocument();
    const duration = screen.getByLabelText('Duration (seconds)');
    await userEvent.clear(duration);
    await userEvent.type(duration, '10');
    expect(screen.getByText('Set a duration of 20–600 seconds')).toBeInTheDocument();
  });
});
