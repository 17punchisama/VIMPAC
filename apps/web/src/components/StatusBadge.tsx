import type { MachineState } from '../api/types';
import { STATE_LABEL } from '../lib/format';

/** Distinct glyph + border style per state, so status never depends on colour alone. */
const GLYPH: Record<MachineState, string> = { normal: '✓', watch: '!', anomaly: '✕', no_data: '○' };

export function StatusBadge({ state }: { state: MachineState }) {
  return (
    <span className={`badge badge--${state}`} data-state={state}>
      <span aria-hidden="true" className="badge__glyph">
        {GLYPH[state]}
      </span>
      {STATE_LABEL[state]}
    </span>
  );
}
