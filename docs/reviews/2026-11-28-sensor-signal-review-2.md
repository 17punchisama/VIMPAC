# Review 2: feat/sensor-signal-pipeline (follow-up to 2026-11-28-sensor-signal-review.md)

Reviewer: independent reviewer agent. Date: 2026-11-28. Diff: `git diff feat/infra-review-fixes..feat/sensor-signal-pipeline`
(11 commits, 32 files). Nothing was edited and git state was not changed. Worktree: .claude/worktrees/agent-a42a01afc307041d3.

## Verdict
No HIGH findings. Verdict on HIGH: none, because nothing here is reachable from the network, handles secrets, or silently
feeds bad data to a model. There are 2 MEDIUM and 5 LOW new findings. All four earlier MEDIUMs (M1-M4) are fixed in code and
tests, with the caveats below. M1 introduced a new defect in the sibling path (known large gap), listed as N-M1.

## What was run vs only read
Run (in the worktree):
- `python -m pytest apps/api/tests -q`: 100 passed, 1 warning (pytest internal deprecation). Python 3.11, numpy 1.24.3, pytest 9.2.0.
  scipy 1.12.0 is installed on this machine but no code or test imports it (grep: only a comment in spectrum.py mentions it).
  `smbus2` is NOT installed here, so `open_smbus2_bus()` still never ran.
- `bash scripts/check-secrets.sh`: OK. `make test` in the worktree: tools tests pass (14/14 of the secret-scanner tests) then
  "apps/api tests do not exist yet", so `make test` still does not run this branch's pytest (open request to infra-devops).
- My own experiments with the Windower using a throwaway script outside the repo (scratchpad), scenarios listed under N-M1 and M1.
Only read: all source under app/sensor and app/analysis, the changed tests, contracts/features.md and contracts/db-schema.sql,
ADR 0007, requests.md, hardware-checklist.md. No hardware, no datasheet.

## Earlier findings re-checked

### M1 unknown loss -> flagged closing window then new session: FIXED, with one new defect (N-M1)
Checked against contracts/features.md (line 16-17: new session on reader restart, window_index restarts, incomplete windows flagged
complete=0) and db-schema.sql (capture_sessions, UNIQUE(session_id, window_index), dropped_samples, complete, features_json NOT NULL).
Experiments I ran (fs 100, size 8, overlap 4):
- 13 samples, then overflow: windows 0 (start 0) and 1 (start 4) emitted, closing window has window_index 2, start_sample 8,
  t_start 0.08 s (= 8/100, correct), invalid_samples 3, data row `[1,1,1,1,1,0,0,0]`, complete False, unknown_loss True.
  Next block: session_id 1, window_index 0, t_start 0.0. No off-by-one and no key collision (UNIQUE holds).
- Two consecutive breaks with no samples in between: the second does not create an empty session (session_id stays at 2 after
  two breaks with one real session). Correct per the "nothing to flag" rule.
- Padded zeros: they exist only in `Window.data` of the closing window (complete=False). `FeatureVector.values`, `as_dict`
  and `to_model_input` raise `IncompleteWindowError`; the integration test checks this. Zeros cannot reach the model through
  the public API. They are reachable via `diagnostic_values` (explicit name) and via the private `_values` field, plus
  `dataclasses.asdict/replace/repr` expose `_values`. See L-3.
- Contract mapping: the schema requires `features_json NOT NULL` for complete=0 rows. The code does not decide it; requests.md
  #9 hands it to backend-api (suggests `{}`). This is correct scoping, but it is still an undecided integration point.
- L-1 (below): a closing window can contain only samples already covered by a complete window (overlap leftovers).

### M2 rate_suspect / QualityTracker is only a hint: CONFIRMED, nothing claims more
`rate_suspect` is None unless a tolerance is given (no default) and at least 3 timed blocks exist; docstrings, ADR 3b and the
checklist all say software cannot prove silent loss. No numbers are claimed. Nothing consumes it to mark windows complete or
incomplete, so silent loss still yields `complete=True` windows. That residual risk is stated, not hidden.

### M3 SensorConfig only accepts 1000/n: FIXED, register math consistent
`config.py`: the 1000/n check runs first (tolerance 1e-6), then `sample_rate_divider` = round(base/rate) - 1 with an exactness
check. DLPF_CFG 0 (base 8 kHz): rate 1000/n gives div = 8n - 1, which needs n <= 32, so the minimum rate is 31.25 Hz. DLPF_CFG 1..6
(base 1 kHz): div = n - 1, n <= 256, minimum 3.90625 Hz. Both are consistent with the 0..255 check, and 800 Hz (the earlier repro) is
now rejected. Tests cover this. All of it rests on the recalled claim that the accelerometer outputs at 1 kHz independent of the
gyro base; that is on the hardware checklist and is still unverified.

### M4 alias_risk: PARTLY FIXED (N-M2)
`alias_risk()` and `SensorConfig.alias_risk` correctly compare recalled bandwidth with fs/2; `extract_features(alias_risk=True)` adds
a warning; the usable-frequency docstring says it is only a ceiling. But the flag is a caller-supplied argument that defaults to
False, nothing connects `SensorConfig.alias_risk` to `extract_features`, and `SensorConfig` still accepts alias-prone configs.

### LOW items
- LOW-3 AST clock test: much improved (imports of time/datetime/calendar/timeit, `from time import`, aliases, bare perf_counter/
  time_ns/utcnow/today, allow-list per file, and a check that it really saw `monotonic` and `sleep` in mpu6050.py). Remaining holes
  (L-4): `importlib.import_module("time")` / `__import__`, `os.times`, `numpy.datetime64("now")`, `getattr`, and only
  top-level `*.py` of the two packages are scanned (no subpackages). It also cannot stop `monotonic` being used as sample time
  inside mpu6050.py. It is regression protection, not proof; the design (blocks carry indices) is the real protection.
- LOW-2 IncompleteWindowError on `.values`/`.as_dict`: done and tested (`test_incomplete_window_flagged_and_refused_for_model`).
- LOW-4 counters: Windower is now the single owner of `session_breaks` and feeds QualityTracker; `test_session_break_counters_agree_for_both_break_kinds`
  covers both break kinds. Caveat: if a caller also feeds the tracker manually, counts double (docstring warns).
- LOW-5 `start_index` after unknown loss: now rejected unless 0 (tested). But see N-M1 for the known-gap equivalent.
- Integration test `test_pipeline_i2c_source_to_features_across_overflow`: good (I2CFifoSource, Windower, extract_features, overflow mid-stream,
  asserts keys, flags, times, finite values, counters). It still runs against the fake bus, which encodes the same recalled register map
  as the reader, so it proves software logic only. The tone amplitude/frequency assertions are checked with tolerances, not exact values.
- LOW-6 and the fixture-vs-generator numpy-stream caveat from review 1 are unchanged (not addressed, still low).

## New findings

### MEDIUM
- N-M1 `apps/api/app/analysis/windowing.py:99-120` (known gap larger than `max_gap_fill_samples`). After the break the new session
  resets `_expected_index` to `len(block)` (via `_buf_start + len(buf)`), but the next block from the source continues with the
  original source `start_index` (previous index + lost + len). The following push raises `ValueError("block start_index ... inconsistent")`.
  The only test, `test_huge_known_gap_is_treated_as_session_break` (test_windowing.py:140), pushes just one block after the gap, so it hides this.
  Repro: `Windower(WindowSpec(8,4), 100.0, max_gap_fill_samples=5)`; push `SampleBlock(ones((10,3)),0)`, then `SampleBlock(ones((10,3)),60,lost_before=50)`
  (accepted, closing window emitted), then `SampleBlock(ones((10,3)),70)` -> ValueError. Reachable through `ArraySource`/`ReplaySource`
  with a gap longer than 4 x window size (the live I2C reader never emits `lost_before`, so hardware is not affected). Fix belongs to
  sensor-signal: after a known-gap break, rebase the expected index (e.g. remember `block.start_index - 0` offset), and add a two-block test.
- N-M2 `apps/api/app/analysis/features.py` (`extract_features(alias_risk=False)` default) and `app/sensor/config.py`. The alias warning is opt-in per call. A
  caller that forgets to pass `config.alias_risk` produces features with no warning for an alias-prone setup (e.g. 200 Hz with DLPF_CFG 0). Suggest
  a required argument, or a small pipeline helper that takes the SensorConfig, and a UI rule that shows the flag. The config is still accepted
  (documented in requests.md #8 as not rejected), so the exposure is a user decision rather than a bug.

### LOW
- L-1 `windowing.py:_break_session`: when only overlap leftovers are buffered (already inside a complete window), a closing window is still emitted with `invalid_samples` > 0 and
  `unknown_loss=True`. Repro: size 8, overlap 4, push 8 samples, then unknown loss: window index 1 at start 4 with 4 valid samples, all already in window 0. This is harmless
  (it is a loss marker) but it counts in `incomplete_windows` and its `dropped_samples` is not "samples lost"; the loss amount is unknown anyway. Document that
  `dropped_samples` on an unknown-loss closing row is padding, not loss.
- L-2 After a known-gap break the new session's start has no absolute alignment to the previous one (a synced `clock_provider` must provide a new epoch); not documented in the checklist.
- L-3 `FeatureVector._values` is a public-looking private field; `dataclasses.asdict`, `replace` and `repr` bypass the `IncompleteWindowError` guard. Only an accidental-use risk.
- L-4 AST test holes listed above.
- L-5 Dependency housekeeping: `apps/api/requirements.txt` (owner backend-api) and the new `requirements-dev.txt` were edited by sensor-signal under
  explicit user approval (recorded in requests.md); acceptable, but backend-api/infra should confirm the Dockerfile uses only requirements.txt so pytest is not in the image.
  numpy is pinned `>=1.24,<2` and was tested on 1.24.3 only; smbus2 `>=0.4,<1` was never imported in this review (not installed).

## Dependencies and scope
- requirements.txt: numpy, smbus2. requirements-dev.txt: `-r requirements.txt` plus pytest. scipy fully removed from code, tests, docs and requirements (only an explanatory comment remains).
- Files changed outside sensor-signal folders: `apps/api/requirements.txt`, `apps/api/requirements-dev.txt` (approved), `docs/decisions/0007-...`, `docs/hardware-checklist.md`,
  `docs/requests.md` (docs allowed for all), and `apps/api/tests/sensor_signal/` (flagged by the agent in requests.md, still awaiting a user decision on the folder).
  contracts/ was not touched. Nothing else changed.
- Security: no endpoints, subprocess, shell, secrets, privileged or mount settings, or password/token handling in the diff. check-secrets OK.

## MPU6050 claims that still come only from memory
Register addresses and bit layouts (0x19, 0x1A, 0x1C, 0x23, 0x38, 0x3A, 0x6A, 0x6B, 0x72, 0x74, 0x75, FIFO_EN, USER_CTRL, INT_STATUS bits); the bandwidth table 260/184/94/44/21/10/5 Hz;
the 8 kHz vs 1 kHz SMPLRT_DIV base; accelerometer output rate fixed at 1 kHz (the basis of M3); FIFO 1024 bytes; LSB/g values; WHO_AM_I 0x68; PLL clock source choice; INT_STATUS overflow flag
visible with interrupts off and cleared on read; FIFO state after reset; SMBus 32-byte block reads with the Pi driver. They are marked `verified=False` or in the checklist, and the fake bus encodes the
same recollection, so the tests cannot catch a wrong value. I did not verify any of them either.

## Reproduction
```
cd .claude/worktrees/agent-a42a01afc307041d3
python -m pytest apps/api/tests -q        # 100 passed
bash scripts/check-secrets.sh             # check-secrets: OK
```
N-M1: see the three pushes above (set PYTHONPATH=apps/api).
