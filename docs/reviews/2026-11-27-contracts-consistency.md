# Review: contracts consistency (2026-11-27)

Scope: contracts/openapi.yaml (OA), contracts/db-schema.sql (DB), contracts/features.md (FT), ml/manifest.schema.json (MF)
versus docs/design/wireframe.md (WF), docs/architecture/mvp.md (MVP), docs/decisions/0002-machines-per-device.md (ADR2).
Method: read-only static review (no make/scripts run). Verify column = how to re-check.

## HIGH

### H1. Cookie-session auth on an internet-exposed API has no CSRF / cookie-flag / WebSocket-Origin requirement
- openapi.yaml:454-458 (securitySchemes.sessionCookie = bare apiKey cookie), :377-386 (/live), :59-92 (users), :156-164 (activate)
- State-changing endpoints (POST/PUT/PATCH/DELETE: delete user, activate machine, baseline, wifi/connect) are authenticated only by a cookie. Nothing in the contract requires HttpOnly + Secure + SameSite=Strict/Lax, a CSRF token or Origin check, or an Origin check on the WebSocket upgrade (cross-site WebSocket hijacking). The dashboard is exposed via Cloudflare Tunnel (CLAUDE.md "ข้อจำกัด" line 11), so this is a real surface.
- Fix (backend-api, contract first): document cookie flags, require SameSite + custom header/CSRF token (or Origin allowlist = own domain/vimpac.local) on non-GET, and Origin check on /live upgrade.
- Verify: grep -n -i "csrf\|samesite\|origin\|httponly" contracts/openapi.yaml returns nothing.

### H2. feature_windows UNIQUE(machine_id, window_index) will collide after restart / re-activation / sample-rate change
- db-schema.sql:51-64 (window_index "sequence-based", UNIQUE (machine_id, window_index)); features.md:15 (time = window_index x (window_size - overlap) / sample_rate)
- The sequence restarts whenever the reader restarts, the sensor is moved away and back to the same machine (ADR2), or sample_rate/range changes. No session/epoch/capture_id column exists, so a second run inserts duplicate (machine_id, window_index) and fails or overwrites; the features.md time formula also silently becomes wrong if sample_rate changed mid-sequence. OpenAPI FeatureWindow/AnomalyScore expose window_index as identity (openapi.yaml:584-597) so clients would see ambiguous indices.
- Fix: add a capture/session id (or make window_index global monotonic per machine, persisted) and include it in the UNIQUE key and API; expose t_start.
- Verify: read db-schema.sql:51-64; no column distinguishes runs. Simulate: insert window_index 0 twice for the same machine -> constraint error.

## MEDIUM

### M1. Wireframe uses "offline" as a machine state; contract (per ADR2) uses no_data
- wireframe.md:19 (summary bar), :20 (tabs), :22 (card D = ออฟไลน์ "ออฟไลน์ตั้งแต่"), :23 (sort order says ออฟไลน์) vs wireframe.md:52 and ADR2 line 18 (no_data, not offline). OA Machine.state/MachineSummary use no_data (openapi.yaml:499, 503-510) and have no offline. The wireframe is internally inconsistent, so frontend-web will not know which label/text to show; wireframe.md:22 "ออฟไลน์ตั้งแต่ dd/mm hh:mm" has no data source (an unreachable Pi cannot answer; must be client cache).
- Also the sort position of no_data is undefined (openapi.yaml:96 "attention order"; WF :23 lists ผิดปกติ -> เฝ้าระวัง -> ออฟไลน์ -> ปกติ).
- Fix: update wireframe text to "ไม่มีข้อมูลล่าสุด (no_data)" on home; keep "ออฟไลน์" only for the device-unreachable banner (client-derived); define sort incl. no_data in OA.
- Verify: grep -n "ออฟไลน์\|no_data" docs/design/wireframe.md contracts/openapi.yaml.

### M2. DeviceStatus.state mixes concepts and cannot express "no active machine"
- openapi.yaml:563-571: enum [normal, watch, anomaly, offline]; active_machine_id nullable (:566) but state has no value for null active machine (should be no_data); "offline = device unreachable" can never be returned by the device itself; last_update not nullable (:568) while Machine.last_update is nullable (:501).
- Fix: state = same enum as Machine.state; offline is purely client-side; make last_update nullable.

### M3. Features: Hann window ordering makes time-domain features ambiguous
- features.md:12-14 (steps: DC removal -> Hann -> FFT -> extract features) and :31-38 (rms/peak "หลังตัด DC" only). Not stated whether rms/peak/crest/kurtosis use the Hann-weighted or the DC-removed unweighted signal. Hann-weighting biases rms/peak/kurtosis. Must be fixed before analysis code and training (ml) are written, since a mismatch silently changes feature values.
- Verify: read features.md steps 2-5.

### M4. Manifest cannot validate that features have the same meaning as in training
- manifest.schema.json:35-40 (feature_order only), :49-57 (default_thresholds has properties but no "required": a manifest without low/medium/high passes), :17-25 (input.shape not tied to feature_order length), :41-48 (mean/std lengths not constrained).
- Missing fields that change feature values: window size, overlap, sample_rate, range_g, band edges / band count, kurtosis definition (Pearson vs excess, features.md:36 TBD), window function/scaling, feature-contract version (features.md:47 says bump model version). Loader would accept a model trained with different bands.
- Fix: add required `feature_contract` block (version, window_size, overlap, sample_rate_hz, range_g, bands, kurtosis_definition) and `required: [low,medium,high]`; loader must also check len(mean)==len(std)==len(feature_order).

### M5. Naming mismatch: dominant frequency
- openapi.yaml:520 `dominant_frequency_hz` vs features.md:37 `dominant_frequency` (and feature_order `x_dominant_frequency`). Overview stats are TBD per axis (openapi.yaml:518, features.md:50) but key names should align.
- Verify: grep -n "dominant_frequency" contracts/*.

### M6. DetectorSettings fields have no storage in DB
- openapi.yaml:616-623 (consecutive_windows, model_name, model_version) vs db-schema.sql:28-35 (machines has only detector, sensitivity) and :104 (settings keys TBD, none for consecutive_windows or model selection). Also ADR2 says detector/sensitivity are per machine, but consecutive_windows would be unspecified scope. /models/active (openapi.yaml:387) duplicates model info (two sources of truth).
- Fix: add machines columns or settings keys; define model_name/version as read-only from /models/active.

### M7. Time-sync flag missing from Event and raw capture; raw CSV has no time basis
- Event schema (openapi.yaml:598-608) lacks time_synced although events.time_synced exists (db-schema.sql:83) and WF banner needs it (wireframe.md:14) - History list cannot flag unsynced events. Event also lacks machine_id, kind (anomaly|error, db-schema.sql:85) and detail (:89); events of kind 'error' have peak_score NULL (db :84) but OA peak_score is not nullable (openapi.yaml:604) - the list endpoint would mix error events into the anomaly list.
- raw_captures (db-schema.sql:93-101) has sample_rate and n_samples but no start sample index/t_start and no time_synced, and the CSV columns are "TBD" (openapi.yaml:301), so per-sample time (sequence / sample_rate, CLAUDE.md line 8) cannot be reproduced reliably.
- FeatureWindow.time (openapi.yaml:586) is date-time but DB wall_time is nullable (db-schema.sql:56) when unsynced and t_start (:55) is not exposed; no `required` lists anywhere in OA, nullability not stated.

### M8. No guard against deleting the last user / self; lockout DoS
- openapi.yaml:85-92 (DELETE /users/{id}: only 204); wireframe.md:45 (all users equal). No default password exists (MVP line 73) and no recovery path is documented, so deleting the last (or own) user bricks the device. Per-user lockout (db-schema.sql:14-15, openapi.yaml:31 "lockout") also lets an internet attacker lock a known username. Responses 400/409/423 are not declared.
- Fix: 409 on deleting last user (and self-delete policy), document lockout duration and that it is audited; avoid username enumeration in 401/423 messages.

### M9. Sensor-config / delete / activate side effects undefined while baseline is collecting
- openapi.yaml:207-216 (PUT /sensors/config has no 409) - changing sample rate/range while a baseline is collecting (or after one exists) invalidates the baseline (features depend on them; features.md:23-24), and nothing says it must be refused or baseline invalidated. DELETE /machines/{id} (openapi.yaml:151-155) on the active machine or during collection has no 409 either. ADR2 consequence only covers activate (openapi.yaml:163 has 409).
- baselines table (db-schema.sql:38-49) has no constraint of "one active baseline per machine/detector" (no partial unique index like idx_machines_one_active) and no sample_rate/range_g stored to detect mismatch.

### M10. Live/latest endpoints are not machine-scoped consistently
- /live and /sensors/latest (openapi.yaml:217-226, 377-386) are device-level ("active machine") while WF navigation (wireframe.md:8, 29-30) is per machine. Opening Live of a non-active machine has undefined behaviour (should be no_data/409/empty). LatestSignal lacks machine_id/seq/time_synced (openapi.yaml:578-582) unlike LiveFrame (:529-538). Overview latest_signal for a non-active machine is undefined (nullable?).

## LOW

- L1. DeviceInfo has no last_update (openapi.yaml:557-562) but WF overview "ข้อมูลอุปกรณ์ ... อัปเดตล่าสุด" (wireframe.md:27); obtainable from machine.last_update - just document.
- L2. anomaly/scores and features/history have no limit/offset or max range (openapi.yaml:227-261) - unbounded responses on a Pi; events list has limit but no ordering/offset (:268-273). anomaly_scores has no machine_id (db-schema.sql:68-75); scoping only via window_id join, and baseline_id could belong to another machine (no constraint).
- L3. feature_windows has `complete`/`dropped_samples` (db-schema.sql:61-62) not in FeatureWindow (openapi.yaml:583-589); also no window_size/overlap/contract-version column, so old rows are uninterpretable if parameters change. idx_feature_windows_index (db-schema.sql:66) on window_index alone is redundant/unused.
- L4. BaselineStatus enum (idle|collecting|ready, openapi.yaml:612) vs DB state includes 'cancelled' (db-schema.sql:43): mapping to idle undocumented; no detector field though baselines are per detector (:41).
- L5. mark-false-alarm only sets true; no un-mark (openapi.yaml:309-318); 404 not declared. Many 2xx responses lack content/schema (PATCH machine :150, PUT :216, etc.) and 401/403/404/429 are not declared outside login.
- L6. Rate limit stated only in prose (openapi.yaml:8, 31); no X-RateLimit/429 on other endpoints; login success/failure events not listed as audited (audit_log has no ip/machine_id, db-schema.sql:111-119; user_id SET NULL loses who did it after user deletion - consider storing username).
- L7. db-schema machines.name UNIQUE (:30) but create/rename (openapi.yaml:105-155) have no 409/422 and no name length/charset limits. activate with partial unique index requires deactivate-then-activate in one transaction (db :36).
- L8. /live: session expiry mid-stream, frame rate and max frame size TBD (openapi.yaml:382-383); LiveFrame waveform/spectrum are untyped objects (:537-538).
- L9. features.md: dominant_frequency excludes only DC bin (:37), Nyquist bin handling unspecified; crest_factor rms=0 TBD (:35). Window time formula (:15) valid only for constant sample_rate (see H2).

## Checked and found consistent (no finding)
1. Wireframe coverage by endpoint: login (/auth/login, logout, me); home summary (/machines/summary), list (/machines, sorted), add machine (POST /machines name only), activate (POST .../activate, 409); overview (/machines/{id}/overview incl. score+threshold, 4 stats, latest signal, latest events, device); Live (/live WebSocket + /sensors/latest); Baseline 3 steps (detector/sensitivity via /detector/settings, model info /models/active, baseline start/stop(cancel)/status incl. windows_collected, window_count, created_at); History (scores, events with from/to/false_alarm/has_raw/limit, event detail, raw CSV, mark-false-alarm); Settings sensor (/sensors/config with range enum 2/4/8/16 and bandwidth warning), users (list/create/delete), network (/network/status, wifi scan/connect as 501 stretch); banners (DeviceStatus.state/time_synced/last_update, FeatureWindow/Machine time_synced).
2. Machine scoping: all per-machine data (features, scores, events, baseline, detector settings, overview) is under /machines/{machineId}/...; DB tables machines/baselines/feature_windows/events carry machine_id with ON DELETE CASCADE; sensor config and network are device-level, as in ADR2. machines.detector/sensitivity (DB) match DetectorSettings/Event enums (statistical|ml; low|medium|high). Machine.active matches the one-active unique index.
3. Secrets: no response schema contains password, hash, token or Wi-Fi password. User = id/username/created_at; Login/CreateUser/WifiConnect passwords are writeOnly; NetworkStatus exposes only ssid and booleans; WifiNetwork has ssid/signal/security only; sessions store id_hash; users.password_hash never in API; audit_log.detail comment forbids secrets. /health is unauthenticated but returns only status.
4. No free shell endpoint: only fixed network operations (scan/connect/status) delegated to host service (consistent with MVP section 8 and CLAUDE.md); no exec/command/path parameter exists.
5. Auth/audit: global sessionCookie security with explicit `security: []` only on /auth/login and /health; every mutating endpoint that affects the machine is marked "audited" (create/delete user, add/rename/delete machine, activate, sensors PUT, baseline start/stop, detector PUT, mark-false-alarm, wifi connect).
6. features.md vs MVP section 4 (window -> DC -> Hann -> FFT -> features; RMS, peak, crest, kurtosis, dominant freq, band energy; +-2/4/8/16 g; time = sequence / rate; complete=0 windows never fed to model) and vs db-schema (complete, dropped_samples, time_synced) and OA SensorConfig range_g enum. feature_order naming `<axis>_<feature>` is consistent between features.md:43-47 and the manifest description (manifest.schema.json:39) / features_json comment (db-schema.sql:60). Manifest required fields cover MVP section 5 (version, checksum_sha256 regex, feature_order, normalization, default thresholds) and ModelInfo.checksum_ok.
7. ADR2 consequences: activate returns 409 (during baseline), baseline/start requires active machine (409), no_data semantic present in Machine.state description; machine state derived not stored (db-schema.sql:2).
