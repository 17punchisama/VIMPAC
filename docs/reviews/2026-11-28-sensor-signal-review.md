# Review: feat/sensor-signal-pipeline (sensor-signal)

Reviewer: independent reviewer agent. Date: 2026-11-28. Diff base 23f8e1f, 6 commits, 30 files (+2124).
No code was edited and git state was not changed. Worktree: .claude/worktrees/agent-a42a01afc307041d3.

## Verdict
No HIGH findings. There are 4 MEDIUM findings, 6 LOW findings and a list of items that are only the author's memory
(section "Unverified"). The signal-processing core matches contracts/features.md as written. Nothing here has
touched a real MPU6050, and that gap is stated honestly in the code and docs.

## What was run vs only read
Run, in the worktree:
- `python -m pytest apps/api/tests -q`: 80 passed, 1 warning (anyio/pytest deprecation, unrelated).
  Environment: Python 3.11, numpy 1.24.3, scipy 1.12.0, pytest 9.2.0. `smbus2` is NOT installed
  (`import smbus2` fails). `open_smbus2_bus()` was therefore never executed.
- `make test` in the worktree: only the tools/ unittests ran (6 OK), then the message "apps/api tests do not exist yet".
  So `make test` does not exercise any of this branch's tests. This is the open request to infra-devops.
- `make check-secrets`: OK. This checks the working tree. I did not separately grep the diff for secrets, and the diff
  contains only code, docs and .npz fixtures.
Only read: every source file under app/sensor and app/analysis, all tests and fixtures meta, docs/decisions/0005,
docs/requests.md, docs/hardware-checklist.md. The .npz contents were checked only through the tests that load them.
CLAUDE.md, contracts/features.md and docs/architecture/mvp.md were read as the contract.
Hardware: nothing was run. There is no device.

## 1. Security
Nothing found. This branch has no API endpoints, no shell calls, no subprocess, no secrets, no privileged or mount
settings, no password/token handling. The sensor package only talks to an I2C bus abstraction.

## 2. Correctness against contracts/features.md
Checked and consistent:
- Feature names and order (`features.py` `feature_order`): per axis x, y, z then rms, peak, crest_factor, kurtosis,
  dominant_frequency, band_energy_0..K-1. This matches the contract. Count is 3 x (5 + bands), and the band count is
  a required parameter.
- rms, peak, crest and kurtosis use the DC-removed signal before Hann (`features.py` `extract_features`).
  `dominant_frequency` and `band_energy` use the spectrum of (dc_removed x Hann). Both match the contract.
  `test_time_domain_features_use_unwindowed_signal` is a real check of this ordering (edge impulse).
- Window time is `start_sample / fs`, and start_sample = window_index x (size - overlap). This matches the contract formula
  (`windowing.py` `_drain`). `test_window_count_indices_and_times` checks it independently with a closed-form expression.
- Dominant frequency excludes the DC bin (`p[1:]`). Verified by a test with a large offset and a tiny tone.
- Kurtosis is population, not bias-corrected. Pearson/excess is selectable and has no default, and the difference of
  exactly 3 is tested.
- Degenerate cases (rms = 0, zero variance, all-zero spectrum) return a named finite value (default 0.0), never NaN.
  The choice is explicit and recorded in requests.md #6. It is only a placeholder, because the contract says TBD.
- Band energy, spectrum and Hann were checked by hand against theory (Hann coherent gain 0.5, side bins 1/8). The test
  derives the numbers analytically and also cross-checks Hann against scipy. Good test.

Findings:
- MEDIUM-1 `app/analysis/windowing.py:110-125`, `docs/requests.md` #9. Unknown loss (overflow or I2C error) discards the
  partial buffer and starts a new session. The contract says windows hit by FIFO overflow or lost samples "must be flagged
  complete = 0". Here the affected data produces no window row at all, so the loss leaves no `complete=0` record. Only
  `QualityTracker.unknown_loss_events` counts it, and only if the caller feeds it. The behaviour is documented and
  queued as a user decision (#9), so it is not hidden, but today the code deviates from the literal contract wording.
  Repro: run `test_unknown_loss_starts_new_session_and_discards_partial` and note the 20 buffered samples vanish with no
  window. Needs a user decision before backend persistence is written. Also: `Windower.session_id` is a local counter, not
  the `capture_sessions` id, so the mapping to the DB is not defined yet.
- LOW-1 `features.py:131-138`, `spectrum.py:59`. Band edges are half-open [lo, hi), so a last edge equal to Nyquist
  excludes the Nyquist bin. If the first edge is 0, the bin 0 of a Hann-windowed DC-removed signal is included, and
  it is not exactly zero. One-sided power is not doubled for interior bins. All of this is literal to the contract
  ("sum of |X|^2 in band") but the unit and scale of band_energy depends on N (requests.md #7). Not a bug, but ml-anomaly
  should not assume Parseval-style units.
- LOW-2 Incomplete windows are zero-filled and still run through feature extraction. The values are physically meaningless
  (zero is not gravity, and DC removal is biased). They are flagged and `to_model_input()` raises `IncompleteWindowError`,
  which is correct. Only the UI must not display those values as measurements. The refusal is enforced only if callers go
  through `to_model_input()`. `FeatureVector.values` is a public field and nothing stops a caller reading it directly.

## 3. Timestamps
Checked: sample time is `index / fs` only (`timing.py`, `windowing.py`). No `time.time` or `datetime` is used in
sensor or analysis. `host_monotonic_s` is used only in `quality.py` for rate/jitter diagnostics and never feeds
`t_start_s`. `time_synced` is False unless the caller passes `SessionClock(True, epoch)`, and then
`abs_start_utc_s` is set. The `SessionClock` constructor rejects inconsistent combinations. Tested.
- LOW-3 `test_config_timing.py:84-92` ("never reads system clock" grep test) is weak. The regex only matches
  `time.time(`, `datetime.now/utcnow`, `time.time_ns`. It would miss `from time import time`, `time.monotonic()` used as
  sample time, `perf_counter`, `datetime.datetime.now`, `datetime.today`, or an aliased import. It also passes today
  although `mpu6050.py` does `import time` and defaults `monotonic=time.monotonic` (legitimate, diagnostic only). The
  test gives some regression protection against the obvious mistake, not proof. The real protection is the design
  (blocks carry indices). Suggest an AST check on imports of `time`/`datetime` with an allow-list.
- Subtle, not a bug: sample index 0 is the first sample after the FIFO is enabled, so absolute alignment to the
  start epoch has an unknown offset of up to a polling interval. Acceptable for relative analysis. Mention in the
  checklist if absolute alignment ever matters.

## 4. Loss handling
Checked and good:
- Overflow, count >= 1024 and `OSError` all produce an empty block with `unknown_loss_before=True`, a FIFO reset, and
  `_next_index = 0`. INT_STATUS is read again after the FIFO read to catch an overflow during the read. Bytes
  are read only in whole-sample multiples, and a half sample stays in the FIFO (tested).
- Known gaps are zero-filled with a validity mask, and the index timeline is not shifted (tested). Windows touching a gap
  get `complete=False` (tested for single and spanning gaps).
- Overflow in the fake bus drops the oldest bytes and leaves the stream misaligned (1024 % 6 != 0), so the reset
  logic is exercised against a misalignment scenario.
Findings:
- MEDIUM-2 `mpu6050.py` module doc and `docs/hardware-checklist.md`. The code itself says silent loss (host too slow, no
  overflow flag) cannot be detected. That is true, but the only indirect check (`estimate_rate`) is not wired to any
  decision and compares the host monotonic clock with the sample count, so it cannot tell which samples were lost.
  If silent loss happens, windows will be marked complete and fed to the model with a wrong time axis. Hardware
  checklist item exists. Recommend a counter check (expected samples from elapsed time vs delivered) before anything
  trusts `complete=True` on real hardware.
- LOW-4 `quality.py` `session_breaks` is just `unknown_loss_events` and is not aware of the Windower's
  `max_gap_fill_samples` breaks. A very large known gap breaks the Windower session but does not reset the rate fit.
  Two counters can disagree. Minor.
- LOW-5 `Windower.push` ignores `block.start_index` after a break (`broke` skips the consistency check). Harmless with the
  current readers, which always send 0. A replay source that sends a non-zero start after unknown loss would be
  silently accepted.

## 5. MPU6050 limits and unverified recollection
No code compensates beyond the limits: no extrapolation, no gain correction, no interpolation of lost samples.
`reliable_max_hz` only adds warnings and an equality test shows values are unchanged. `SensorConfig` rejects rates above
1000 Hz. Good and in line with CLAUDE.md.
Plausibility against my own knowledge of the MPU-6000/6050 register map (also memory, not verified against a datasheet):
registers 0x19, 0x1A, 0x1C, 0x23, 0x38, 0x3A, 0x6A, 0x6B, 0x72, 0x74, 0x75; FIFO_EN accel bit 0x08, USER_CTRL FIFO_EN
0x40 and FIFO_RESET 0x04, INT_STATUS FIFO_OFLOW 0x10, ACCEL_CONFIG AFS_SEL in bits 4:3, LSB/g 16384/8192/4096/2048,
WHO_AM_I 0x68, FIFO 1024 bytes, accelerometer bandwidth table 260/184/94/44/21/10/5 Hz, 1 kHz accelerometer output
rate and 8 kHz base with the filter off. All of these look plausible and match what I recall. That is not independent
confirmation, because we recall the same source. The code and docs label them unverified and have `verified=False`. Fair.
Findings:
- MEDIUM-3 `config.py:63-72` (`sample_rate_divider`) and `limits.py` BASE_RATE. The reachability check uses the 8 kHz
  base when DLPF_CFG = 0 (e.g. 800 Hz = 8000/10 is "exactly reachable"). As I recall, the accelerometer itself updates at
  1 kHz regardless. If so, a rate that is not 1000/n (e.g. 800 or 600 Hz) would resample the 1 kHz accelerometer output
  with repeated or skipped values, giving a non-uniform effective time base. That conflicts with the "time = index / fs"
  assumption. Not checked on hardware and not in the datasheet I have. Recommend restricting rates to 1000/(1+div) until
  verified, or adding this to the hardware checklist (it is not currently listed explicitly).
- MEDIUM-4 `limits.py` `usable_max_frequency_hz`. Returns min(Nyquist, bandwidth). When sample_rate/2 is below the
  analog bandwidth (e.g. 200 Hz sampling with DLPF_CFG = 0, bandwidth 260 Hz), content between Nyquist and 260 Hz aliases
  into the band with no warning, since the "reliable range" is reported as Nyquist. This overstates what can be trusted.
  Recommend a warning (or a config rejection) when bandwidth > Nyquist and no alias protection exists, and to prefer a
  DLPF_CFG whose bandwidth is below fs/2. The code never claims to handle aliasing.
- LOW-6 Reset sequence in `_reset_fifo` does not wait for or verify the FIFO_RESET bit clearing, and
  `INT_STATUS` FIFO_OFLOW being set with INT_ENABLE = 0 is an assumption (checklist item exists). If the flag is
  not visible with interrupts disabled, the reader would detect overflow only via count >= 1024, which can be a
  moment too late (misaligned bytes could be accepted). The fake bus sets the flag unconditionally, so the test cannot show
  this.

Unverified (author's memory only, flagged by the author, still unverified by me):
register addresses and bit layouts; bandwidth table; 8 kHz/1 kHz base rates; 1 kHz accelerometer output; FIFO 1024 bytes;
PLL-with-X-gyro clock recommendation (`clock_source=1`); WHO_AM_I 0x68; SMBus 32-byte block limit working on the Pi driver
with repeated FIFO_R_W block reads; INT_STATUS clear-on-read; behaviour of the FIFO after reset.

## 6. Test quality
- 80 tests pass, but the I2C reader tests only prove consistency between the reader and the fake bus. The fake bus
  (`fake_bus.py`) encodes the same recalled register map as the reader and the same overflow semantics (flag set on
  overflow, cleared on read, oldest bytes dropped). A wrong register address or bit would pass both. The fake bus
  docstring and the module docs state this, which is honest. Treat as "software logic verified", not "sensor verified".
- The synthetic fixtures are labelled honestly: file names, README, `meta_json["synthetic"]=true`, generator docstring.
  CLAUDE.md says fixtures should be recorded from a real MPU6050; none exist and the checklist records it. The
  tests `test_end_to_end_replay_imbalance_vs_normal` therefore show only that the pipeline separates two synthetic
  signals the author designed to be separable (25 Hz tone vs bigger tone plus harmonic). They are not evidence of
  detecting real faults.
- The fixture-vs-generator test (`test_sources.py:~88-101`) is meaningful only as a reproducibility and
  tamper check (fixtures match the generator with the fixed seed). It does not validate realism. Caveat: it depends on
  numpy's `default_rng().normal` stream staying identical across numpy versions, which numpy does not guarantee, so
  it may fail on a different numpy for reasons unrelated to the code (LOW).
- Test for Hann cross-checks with scipy (`test_features.py` `test_hann_values`). scipy is not an approved dependency and the
  import is unconditional inside the test, so that test fails in an environment without scipy. requests.md says this and
  offers to remove it.
- Quality (`estimate_rate`) tests use constructed arrival times. The claim that jitter is an "upper bound" on sensor clock
  jitter is a reasonable-sounding argument but not proven; it also contains host scheduling noise and polling
  aliasing. It is documented as an upper bound only, with no measured numbers. No measured latency, RAM or
  accuracy numbers are claimed anywhere on the branch (checked requests, decision, checklist, docstrings).
- Gap: no test runs the full chain I2CFifoSource -> Windower -> extract_features with an overflow mid-stream. The pieces
  are tested separately. Add one integration test.

## 7. Scope and dependencies
- Files changed are inside apps/api/app/sensor, apps/api/app/analysis, apps/api/tests/fixtures, plus docs/decisions,
  docs/requests.md and docs/hardware-checklist.md (allowed by CLAUDE.md for every agent). contracts/ was not changed. Good.
- Scope question: `apps/api/tests/sensor_signal/` is outside the folders listed for sensor-signal (only tests/fixtures).
  The agent declared it in requests.md and avoided overwriting backend-api files. A user decision is needed, not a defect.
- Dependencies: `apps/api/requirements.txt` is unchanged and still empty, so the agent respected the approval rule.
  As a result the code imports numpy, which is not declared. In the API Docker image the sensor/analysis packages cannot
  import. The tests need numpy, pytest and scipy, and the real bus needs smbus2. All four are requested in requests.md
  and need user approval. numpy 1.24.3 was only tested on the dev machine.
- `make test` does not run the new tests (see above). Until infra-devops adds pytest, "make test passes" does not cover
  this branch. Reported in requests.md.
- CLAUDE.md "done" checklist: contracts/features.md stays a draft with TBD items, which the code turns into explicit
  parameters instead of guesses. Good approach, but real feature order and band count cannot be fixed until the user
  answers requests.md #1-#7.

## Reproduction
```
cd .claude/worktrees/agent-a42a01afc307041d3
python -m pytest apps/api/tests -q        # 80 passed on numpy 1.24.3 / scipy 1.12.0
make test                                 # runs tools/ tests only
make check-secrets                        # OK
```
For MEDIUM-4: `usable_max_frequency_hz(200.0, 0)` returns 100.0; a 150 Hz tone sampled at 200 Hz appears at 50 Hz with
no warning (dominant_frequency 50 Hz, `warnings` empty).
For MEDIUM-3: `SensorConfig(sample_rate_hz=800.0, accel_range_g=2, dlpf_cfg=0, i2c_bus=1, i2c_address=0x68)` is accepted.
