import { useState } from 'react';
import { formatDateTime } from '../lib/format';

interface Props {
  offline: boolean;
  lastOkAt: number | null;
  /** undefined = not known yet (no status received) */
  timeSynced: boolean | undefined;
}

/** Banners shown on every page when their condition holds. */
export function Banners({ offline, lastOkAt, timeSynced }: Props) {
  const [dismissed, setDismissed] = useState(false);
  return (
    <div className="banners">
      {offline && (
        <div className="banner banner--offline" role="alert">
          <strong>Offline</strong>
          <span>
            Cannot reach the device ·{' '}
            {lastOkAt ? `showing data last received at ${formatDateTime(lastOkAt)}` : 'no data has been received from the device yet'}
          </span>
        </div>
      )}
      {timeSynced === false && !dismissed && (
        <div className="banner banner--time" role="status">
          <strong>Clock not synced</strong>
          <span>The device clock is not synced, so timestamps in this period may be off.</span>
          <button type="button" className="btn btn--ghost" onClick={() => setDismissed(true)}>
            Dismiss
          </button>
        </div>
      )}
    </div>
  );
}
