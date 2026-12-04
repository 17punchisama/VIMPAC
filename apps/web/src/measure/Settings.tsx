import { useState, type FormEvent } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { useMeasure } from './context';
import { clock, shortDate } from './format';
import { ErrorNote, PageHeader } from './Shell';
import type { Account, Profile } from './types';

type Role = Profile['role'];
type Message = { ok: boolean; text: string } | null;

const ROLE_TEXT: Record<Role, string> = { user: 'User', super_admin: 'Super admin' };
const USERNAME = /^[A-Za-z0-9._-]{3,32}$/;
const MIN_PASSWORD = 10;
const MAX_PASSWORD = 128;
const PASSWORD_HINT = `${MIN_PASSWORD}–${MAX_PASSWORD} characters`;
const passwordOk = (p: string) => p.length >= MIN_PASSWORD && p.length <= MAX_PASSWORD;

const ACTION_TEXT: Record<string, string> = {
  'auth.login': 'Signed in',
  'auth.login_failed': 'Sign-in failed',
  'auth.change_password': 'Changed own password',
  'auth.unlock': 'Sign-in wait cleared',
  'auth.revoke_sessions': 'Signed out everywhere',
  'collect.delete': 'Deleted recording',
  'users.create': 'Added user',
  'users.delete': 'Deleted user',
  'users.set_role': 'Changed role',
  'users.set_password': 'Reset password',
  'network.wifi_connect': 'Wi-Fi connection requested',
  'network.wifi_connect.result': 'Wi-Fi connection result',
  'network.wifi_switch': 'Switched Wi-Fi',
  'network.hotspot': 'Hotspot switched',
};

/** Runs one action at a time and reports how it went next to the form that started it. */
function useAction() {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Message>(null);
  const run = async (fn: () => Promise<void>, okText: string): Promise<boolean> => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ ok: true, text: okText });
      return true;
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : 'Could not connect' });
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, msg, run };
}

function Result({ msg }: { msg: Message }) {
  if (!msg) return null;
  return (
    <p className={`vz-note ${msg.ok ? 'vz-note--info' : 'vz-note--bad'}`} role={msg.ok ? 'status' : 'alert'}>
      {msg.text}
    </p>
  );
}

function OwnPassword() {
  const measure = useMeasure();
  const { busy, msg, run } = useAction();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const mismatch = again !== '' && next !== again;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const ok = await run(() => measure.changePassword(current, next), 'Password changed. Other devices signed in to this account were signed out.');
    if (ok) {
      setCurrent('');
      setNext('');
      setAgain('');
    }
  };

  return (
    <form className="vz-card vz-grow vz-form" onSubmit={(e) => void submit(e)} aria-labelledby="vz-own">
      <div>
        <h2 id="vz-own">My password</h2>
        <p className="vz-hint">{PASSWORD_HINT}</p>
      </div>
      <div className="vz-fieldset vz-fieldset--row">
        <label>
          Current password
          <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" />
        </label>
        <label>
          New password
          <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
        </label>
        <label>
          Repeat new password
          <input type="password" value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password" />
        </label>
      </div>
      <div className="vz-row">
        <button type="submit" className="vz-btn vz-btn--primary" disabled={busy || !current || !passwordOk(next) || next !== again}>
          Change password
        </button>
        {mismatch && <span className="vz-hint">The new passwords do not match</span>}
      </div>
      <Result msg={msg} />
    </form>
  );
}

function DeviceInfo() {
  const measure = useMeasure();
  const info = useApi(() => measure.deviceDetails(), [measure]);
  const d = info.data;
  return (
    <div className="vz-card vz-side-card">
      <h2>Device</h2>
      {info.error && <ErrorNote error={info.error} retry={info.reload} />}
      {d && (
        <dl className="vz-facts">
          <dt>Device ID</dt>
          <dd>{d.deviceId}</dd>
          <dt>Sensor</dt>
          <dd>
            {d.sensorModel} · {d.sensorOk ? 'Ready' : 'Problem'}
          </dd>
          <dt>Device clock</dt>
          <dd>{d.timeSynced ? 'Synced' : 'Not synced (times may be wrong)'}</dd>
        </dl>
      )}
      <a className="vz-btn" href="#/network">
        Wi-Fi and hotspot
      </a>
    </div>
  );
}

function Users({ onChange }: { onChange: () => void }) {
  const measure = useMeasure();
  const list = useApi(() => measure.accounts(), [measure]);
  const add = useAction();
  const manage = useAction();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<Role>('user');
  const [pending, setPending] = useState<{ kind: 'password' | 'delete'; user: Account } | null>(null);
  const [newPassword, setNewPassword] = useState('');

  const refresh = () => {
    list.reload();
    onChange();
  };
  const close = () => {
    setPending(null);
    setNewPassword('');
  };
  const ask = (kind: 'password' | 'delete', user: Account) => {
    close();
    setPending({ kind, user });
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const name = username.trim().toLowerCase();
    if (await add.run(() => measure.createAccount(name, password, role), `User ${name} added`)) {
      setUsername('');
      setPassword('');
      setRole('user');
      refresh();
    }
  };

  const changeRole = async (u: Account, r: Role) => {
    await manage.run(() => measure.setAccountRole(u.id, r), `${u.username} is now ${ROLE_TEXT[r]}`);
    refresh();
  };

  const confirm = async (e: FormEvent) => {
    e.preventDefault();
    if (!pending) return;
    const { kind, user } = pending;
    const ok =
      kind === 'delete'
        ? await manage.run(() => measure.deleteAccount(user.id), `User ${user.username} deleted`)
        : await manage.run(() => measure.resetPassword(user.id, newPassword), `New password set for ${user.username}`);
    if (ok) {
      close();
      refresh();
    }
  };

  return (
    <>
      <form className="vz-card vz-form" onSubmit={(e) => void submit(e)} aria-labelledby="vz-add">
        <div>
          <h2 id="vz-add">Add user</h2>
          <p className="vz-hint">User: measure and view history. Super admin: also records training data, controls Wi-Fi and hotspot, and manages users.</p>
        </div>
        <div className="vz-fieldset vz-fieldset--row">
          <label>
            Username
            <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
            <small>3–32 characters: a–z 0–9 . _ -</small>
          </label>
          <label>
            Initial password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
            <small>{PASSWORD_HINT}</small>
          </label>
          <label>
            Role
            <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
              <option value="user">{ROLE_TEXT.user}</option>
              <option value="super_admin">{ROLE_TEXT.super_admin}</option>
            </select>
          </label>
        </div>
        <div className="vz-row">
          <button type="submit" className="vz-btn vz-btn--primary" disabled={add.busy || !USERNAME.test(username.trim()) || !passwordOk(password)}>
            Add user
          </button>
        </div>
        <Result msg={add.msg} />
      </form>

      <section className="vz-card vz-table-card" aria-labelledby="vz-users">
        <div className="vz-card__head">
          <h2 id="vz-users">Users</h2>
        </div>
        {list.error && <ErrorNote error={list.error} retry={list.reload} />}
        <div className="vz-scroll">
          <table className="vz-table">
            <thead>
              <tr>
                <th scope="col">Username</th>
                <th scope="col">Role</th>
                <th scope="col">Added</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {(list.data ?? []).map((u) => (
                <tr key={u.id}>
                  <td>
                    <span>{u.username}</span> {u.isSelf && <small>(you)</small>}
                  </td>
                  <td>
                    {u.isSelf ? (
                      ROLE_TEXT[u.role]
                    ) : (
                      <select aria-label={`Role of ${u.username}`} value={u.role} disabled={manage.busy} onChange={(e) => void changeRole(u, e.target.value as Role)}>
                        <option value="user">{ROLE_TEXT.user}</option>
                        <option value="super_admin">{ROLE_TEXT.super_admin}</option>
                      </select>
                    )}
                  </td>
                  <td>{shortDate(u.createdAt)}</td>
                  <td>
                    {!u.isSelf && (
                      <div className="vz-row">
                        <button type="button" className="vz-btn" aria-label={`Reset password of ${u.username}`} onClick={() => ask('password', u)}>
                          Reset password
                        </button>
                        <button type="button" className="vz-btn" aria-label={`Delete ${u.username}`} onClick={() => ask('delete', u)}>
                          Delete
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {(pending || manage.msg) && (
          <div className="vz-inline">
            {pending && (
              <form className="vz-form" onSubmit={(e) => void confirm(e)}>
                {pending.kind === 'password' ? (
                  <label>
                    New password for {pending.user.username} ({PASSWORD_HINT})
                    <input type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} autoComplete="new-password" />
                  </label>
                ) : (
                  <p className="vz-note vz-note--warn">Delete {pending.user.username}? They are signed out at once. This cannot be undone.</p>
                )}
                <div className="vz-row">
                  <button type="submit" className="vz-btn vz-btn--primary" disabled={manage.busy || (pending.kind === 'password' && !passwordOk(newPassword))}>
                    {pending.kind === 'password' ? 'Save new password' : 'Yes, delete'}
                  </button>
                  <button type="button" className="vz-btn" onClick={close}>
                    Cancel
                  </button>
                </div>
              </form>
            )}
            <Result msg={manage.msg} />
          </div>
        )}
      </section>
    </>
  );
}

function ActivityLog({ version }: { version: number }) {
  const measure = useMeasure();
  const log = useApi(() => measure.auditLog(), [measure, version]);
  return (
    <section className="vz-card vz-table-card" aria-labelledby="vz-log">
      <div className="vz-card__head">
        <div>
          <h2 id="vz-log">Activity log</h2>
          <p>Latest 50 sign-ins and changes</p>
        </div>
        <button type="button" className="vz-btn" onClick={log.reload}>
          Refresh
        </button>
      </div>
      {log.error && <ErrorNote error={log.error} retry={log.reload} />}
      <div className="vz-scroll">
        <table className="vz-table">
          <thead>
            <tr>
              <th scope="col">Time</th>
              <th scope="col">By</th>
              <th scope="col">Action</th>
              <th scope="col">Target</th>
              <th scope="col">Detail</th>
            </tr>
          </thead>
          <tbody>
            {(log.data ?? []).map((a) => (
              <tr key={a.id}>
                <td>
                  {shortDate(a.at)} {clock(a.at)} {!a.timeSynced && <small>(clock not synced)</small>}
                </td>
                <td>{a.username ?? '—'}</td>
                <td>{ACTION_TEXT[a.action] ?? a.action}</td>
                <td>{a.target ?? '—'}</td>
                <td>{a.detail ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {log.data && log.data.length === 0 && <p className="vz-empty">No activity yet</p>}
      </div>
    </section>
  );
}

export function Settings() {
  const measure = useMeasure();
  const profile = useApi(() => measure.profile(), [measure]);
  const [version, setVersion] = useState(0);
  const admin = profile.data?.role === 'super_admin';

  return (
    <>
      <PageHeader title="Settings" subtitle={admin ? 'Your password, users, device information and activity log' : 'Your password and device information'} />
      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          Demo mode: changes are kept only until the page is reloaded.
        </p>
      )}
      {profile.error && <ErrorNote error={profile.error} retry={profile.reload} />}
      <section className="vz-split">
        <OwnPassword />
        <DeviceInfo />
      </section>
      {admin && (
        <>
          <Users onChange={() => setVersion((v) => v + 1)} />
          <ActivityLog version={version} />
        </>
      )}
    </>
  );
}
