# Requests ระหว่าง agent / ถึงผู้ใช้

รูปแบบ: ผู้ขอ -> ผู้รับ, เรื่อง, สถานะ

## sensor-signal -> ผู้ใช้ (ต้องตัดสินใจ; contracts/features.md ยังเป็นร่าง ไม่ได้แก้)
โค้ดใน `apps/api/app/analysis` ทำตามสัญญาตามที่เขียนไว้ทุกข้อ ส่วนที่สัญญาระบุ TBD หรือกำกวม ถูกทำเป็นพารามิเตอร์ที่ตั้งชื่อชัด
(`FeatureParams`, `WindowSpec`) เปลี่ยนค่าได้โดยไม่ต้องแก้โค้ด

| # | หัวข้อ | พารามิเตอร์ในโค้ด | ค่าเริ่มต้น | หมายเหตุ |
|---|---|---|---|---|
| 1 | ขนาดหน้าต่าง / overlap | `WindowSpec(size, overlap)` | ไม่มี (บังคับระบุ) | ข้อเสนอสัญญา: ยกกำลังสอง |
| 2 | จำนวนและขอบเขต band, หน่วยของ band_energy | `FeatureParams.band_edges_hz` | ไม่มี (บังคับระบุ) | band k = [edge_k, edge_k+1) Hz; จำนวน feature = 3 x (5 + band) ตอนนี้ `feature_order` สร้างจากพารามิเตอร์นี้ |
| 3 | kurtosis แบบ Pearson (ปกติ=3) หรือ excess (ปกติ=0) | `FeatureParams.kurtosis_definition` | ไม่มี (บังคับระบุ) | คำนวณแบบ population (ไม่ใช้ bias correction) |
| 4 | การปรับสเกลสเปกตรัม | `FeatureParams.spectrum_scaling` = `none` / `coherent_gain` | `none` (rfft ดิบหลังคูณ Hann) | `coherent_gain` = X / mean(window) ไม่มีตัวหาร N |
| 5 | Hann แบบ periodic หรือ symmetric | `FeatureParams.hann_symmetric` | `False` (periodic) | สัญญาเขียนแค่ "Hann" |
| 6 | crest_factor เมื่อ rms=0, kurtosis เมื่อความแปรปรวน=0, dominant_frequency เมื่อสเปกตรัมเป็นศูนย์ | `FeatureParams.degenerate_value` | `0.0` | ไม่ใช้ NaN เพราะจะทำให้โมเดลพัง |
| 7 | หน่วยของ band_energy | - | ผลรวม abs(X)^2 ตามสเกลที่เลือก (ไม่มีหน่วยฟิสิกส์ตรง ๆ) | ผูกกับข้อ 4 และขนาดหน้าต่าง: ค่าเปลี่ยนตาม N ถ้าไม่ normalize |
| 8 | sample rate และ DLPF_CFG จริง | `SensorConfig` | ไม่มีค่าเริ่มต้น | รับเฉพาะ rate = 1000/n (n จำนวนเต็ม) จนกว่าจะยืนยัน accelerometer output rate กับดาต้าชีต/ฮาร์ดแวร์; ถ้า DLPF bandwidth > Nyquist จะมี `alias_risk` และ warning (ยังไม่ปฏิเสธ config); `extract_features(..., sensor=...)` บังคับส่ง SensorConfig (หรือ None โดยชัดแจ้ง ซึ่งจะมี warning ว่าไม่ได้ประเมิน alias) เพื่อไม่ให้ลืม; UI ควรแสดง `FeatureVector.warnings`/`alias_risk` |
| 9 | (ตัดสินแล้วโดยผู้ใช้) FIFO overflow / I2C error | `Windower` | ออก window ปิด session ที่ `complete=0` (`unknown_loss=True`) แล้วเริ่ม session ใหม่ (window_index=0) | ตรงกับ `capture_sessions` / `UNIQUE(session_id, window_index)`; `Window.session_id` เป็น ordinal ต่อ Windower; `clock_provider(ordinal)` ถูกเรียกครั้งเดียวต่อ session ให้ backend สร้างแถว capture_sessions และ map ordinal -> id; `invalid_samples` -> `dropped_samples` (ในแถวปิด session ค่านี้คือ padding ไม่ใช่จำนวนที่หาย และอาจมีเฉพาะ sample ที่ซ้อนกับ window ก่อนหน้า); ค่า feature ของ window ที่ complete=0 อ่านได้เฉพาะ `diagnostic_values` และ backend ต้องตัดสินว่าจะเก็บ `features_json` ของแถวเหล่านี้อย่างไร (คอลัมน์ NOT NULL) เช่น `{}` |
| 10 | gap ที่ทราบจำนวนแต่ใหญ่มาก | `Windower(max_gap_fill_samples)` | 4 x ขนาดหน้าต่าง | เกินกว่านี้ถือเป็นการตัด session |

## sensor-signal -> infra-devops (Makefile)
`make test` รันเฉพาะ unittest ของ `tools/` ยังไม่รัน pytest ของ `apps/api/tests` ขอให้เพิ่ม `python -m pytest apps/api/tests -q`
(รันจาก repo root) ตอนนี้ต้องรัน pytest ตรง ๆ เอง

## Dependency (ผู้ใช้อนุมัติแล้ว 2026-11-28)
เพิ่ม `numpy>=1.24,<2` และ `smbus2>=0.4,<1` ท้าย `apps/api/requirements.txt` และ `pytest>=8,<10` ใน `apps/api/requirements-dev.txt`
(ไฟล์ใหม่ ยังไม่มี convention ใน repo; backend-api/infra ปรับได้ เช่นให้ Dockerfile ไม่ลง dev). scipy ไม่ได้รับอนุมัติและถูกเอาออกจากเทสต์แล้ว
numpy ทดสอบกับ 1.24.3 เท่านั้น (ช่วง <2 เป็นการเลือกอย่างระวังโดยไม่ได้ทดสอบเวอร์ชันอื่น)

## sensor-signal -> ผู้ใช้ (ขอบเขตโฟลเดอร์)
เทสต์อยู่ที่ `apps/api/tests/sensor_signal/` (โฟลเดอร์ใหม่ ไม่ทับไฟล์ของ backend-api) ซึ่งอยู่นอกรายชื่อโฟลเดอร์ที่ CLAUDE.md ให้
sensor-signal (`tests/fixtures`) ขอให้ยืนยันหรือย้ายตามที่ต้องการ

---

# คำขอระหว่าง agent / ถึงผู้ใช้

รูปแบบ: `[วันที่] จาก -> ถึง : เรื่อง`

## ถึงผู้ใช้ (backend-api, 2026-11-28)

### R1. Dependency (อนุมัติแล้ว 2026-11-28, เพิ่มแล้ว)
- runtime (`apps/api/requirements.txt`, pin ช่วง minor ตามเวอร์ชันที่ทดสอบ): fastapi, uvicorn, websockets, pydantic, argon2-cffi (password เป็น argon2id; hash `scrypt$` เก่ายังตรวจได้และถูก rehash เป็น argon2 เมื่อ login สำเร็จ)
- dev (`apps/api/requirements-dev.txt`, บรรทัดแรก `-r requirements.txt`): pytest, httpx, ruff (ตั้งค่าใน `apps/api/pyproject.toml`; ใช้ `python -m ruff check` และ `python -m ruff format`)
- infra-devops: `make test` ต้องรัน `pytest` ใน `apps/api` (`cd apps/api && python -m pytest -q`) และ `make lint` ควรรัน `ruff check` + `ruff format --check` ใน `apps/api` (เฉพาะไฟล์ของ backend-api; app/sensor, app/analysis, app/models เป็นของ agent อื่น)

### R1b. หน้าต่างที่ไม่สมบูรณ์ (`feature_windows.complete = 0`)
- ผู้เขียน (sensor-signal) เก็บ `features_json = '{}'` สำหรับหน้าต่างที่ complete=0 / unknown_loss (ไม่มีค่า feature ใช้ได้, ห้ามเก็บค่าที่ pad ศูนย์เป็น feature)
- API ไม่คืนและไม่ใช้แถว complete=0 ใน `features/history`, `anomaly/scores`, overview score, `last_update` และการหา state (เครื่องที่มีแต่หน้าต่างไม่สมบูรณ์เป็น `no_data`) ผู้เขียนห้ามให้ anomaly_scores อ้างหน้าต่างเหล่านี้ (ถ้ามีก็ถูกกรองออกที่ API)
- เหตุการณ์ `kind = 'error'` ใน `events` ใช้บันทึกการสูญเสีย sample ที่ผู้ใช้ควรเห็น (ตัดสินโดย sensor-signal)

### R2. ADR 0004 (ตัดสินแล้ว: ทางเลือก 1) implement แล้ว
- cookie `HttpOnly` + `SameSite=Strict` + `Secure` (เปิดเป็นค่าเริ่มต้น; ปิดได้ด้วย `VIMPAC_COOKIE_SECURE=false` เฉพาะ dev ผ่าน http)
- POST/PUT/PATCH/DELETE ทุก endpoint (รวม `/auth/login`) และ `/live` ตรวจ Origin แบบ exact match กับ `VIMPAC_ALLOWED_ORIGINS` (คั่นด้วย comma, เช่น `https://name.vimpac.site,http://vimpac.local`; ห้าม wildcard, ค่าที่ผิดรูปแบบทำให้ app ไม่ start) ถ้าไม่ตั้งแต่มี `DEVICE_ID` จะใช้ `https://<DEVICE_ID>.vimpac.site` ถ้าไม่มีทั้งคู่ จะปฏิเสธทุก request ที่เปลี่ยนสถานะ (fail closed) และ log warning ตอน start
- ไม่มี header Origin: ปฏิเสธ 403 `forbidden_origin` (กฎที่ปลอดภัยกว่า) เพราะเบราว์เซอร์ส่ง Origin เสมอใน POST/PUT/PATCH/DELETE ข้ามไซต์และ WebSocket ส่วน client ที่ไม่ใช่เบราว์เซอร์ (curl, สคริปต์) ต้องส่ง `Origin: <origin ที่อนุญาต>` เอง; GET/HEAD ไม่ตรวจ
- `/live` ปฏิเสธก่อน accept (close code 1008) จึงเห็นเป็น HTTP 403 ทั้งกรณี Origin ผิดและไม่มี session
- เปิดผ่าน LAN แบบ http (`vimpac.local`) ต้องเพิ่ม origin นั้นใน env และตั้ง `VIMPAC_COOKIE_SECURE=false` (cookie Secure ไม่ถูกส่งผ่าน http): infra-devops ต้องใส่ค่าใน `.env` ของแต่ละเครื่อง
- ยังไม่มี CSRF token (ทางเลือก 2)

### R3. คำถามที่ต้องการคำตอบ
- IP ของ client เมื่ออยู่หลัง tunnel: ตัดสินแล้ว implement แล้ว ดู R4
- `time_synced`: ไม่มีวิธีตรวจ NTP โดยไม่รันคำสั่ง shell ตอนนี้อ่านจาก env `VIMPAC_TIME_SYNCED` (ค่าเริ่มต้น false) ต้องการให้ host service รายงานสถานะ sync ผ่าน socket (ขอ infra-devops เพิ่มคำสั่ง `TIME`)?
- สถานะ `watch` ของเครื่อง: API ยังไม่สร้างค่านี้ (ต้องใช้ logic consecutive windows ของ detector)
- Overview `stats` (4 ค่า) ส่งเป็น `{}` จนกว่า contracts/features.md จะกำหนดการรวมแกน
- Raw CSV `/raw`: ตอบ 501 เมื่อมี raw แล้ว เพราะรูปแบบ BLOB และคอลัมน์ยัง TBD

### R4. VIMPAC_TRUSTED_PROXIES (client IP หลัง tunnel)
- env `VIMPAC_TRUSTED_PROXIES` = รายการ CIDR คั่นด้วย comma ของ proxy ที่เชื่อ header `CF-Connecting-IP` (เช่น subnet ของ compose ที่ cloudflared อยู่) ว่างหรือไม่ตั้ง = ไม่เชื่อใคร
- ใช้ TCP peer (`request.client.host`) เสมอ; ถ้า peer อยู่ใน CIDR ที่เชื่อ และ header มีค่าเดียวที่เป็น IP ถูกต้อง จึงใช้ค่า header เป็นคีย์ของ rate limit (global และ login) มิฉะนั้นใช้ peer; ไม่อ่าน `X-Forwarded-For` เลย
- ปฏิเสธตอน start: CIDR ผิดรูปแบบ หรือกว้างเกิน (IPv4 ต่ำกว่า /8, IPv6 ต่ำกว่า /32 รวม 0.0.0.0/0 และ ::/0) ข้อความ error ไม่แสดงค่าที่ใส่มา
- client address ใช้เป็น key ของ rate limit และ login backoff เท่านั้น: IPv6 รวมเป็น /64, IPv4 ต่อที่อยู่ (IPv4-mapped IPv6 = IPv4)
- login ใช้ exponential backoff ต่อคู่ (username, client IP) แทน lockout รายผู้ใช้ (ผู้ใช้อนุมัติ 2026-11-28 ดู ADR 0005); audit_log ไม่เก็บ IP
- infra-devops: ตั้ง `VIMPAC_TRUSTED_PROXIES` เป็น subnet ที่ pin ไว้ใน compose (ไม่ใช่ 0.0.0.0/0)

## ถึง sensor-signal
- implement protocol ใน `apps/api/app/interfaces.py`: `SensorService`, `LiveSource`, `BaselineBuilder` (ร่วมกับ ml-anomaly) แล้ว inject ผ่าน `create_app(settings, Services(...))`
- reader ต้องเขียน `capture_sessions`, `feature_windows` (`wall_time` ควรไม่ NULL เพราะ contract ให้ `time` เป็น date-time) และ `baselines.windows_collected`

## ถึง ml-anomaly
- implement `ModelRegistry.active_model()` ใน `app/interfaces.py` (`/models/active` ตอบ 404 เมื่อไม่มีโมเดล)

## ถึง infra-devops
- `apps/api/Dockerfile` ใช้ `python -m app.main` ได้แล้ว; สร้างผู้ใช้แรกด้วย `docker compose exec app python -m app.manage create-user <name>`
- Dockerfile ยังไม่ copy `contracts/`: schema จึงถูกแพ็กเป็น `app/repositories/schema.sql` (test ตรวจว่าตรงกับ contracts/db-schema.sql)
- env ที่ API อ่าน: `VIMPAC_DB_PATH` (ค่าเริ่มต้น /data/vimpac.db), `VIMPAC_HOST`, `VIMPAC_PORT`, `DEVICE_ID`, `WIFI_SOCKET_PATH`, `VIMPAC_COOKIE_SECURE` (ค่าเริ่มต้น true), `VIMPAC_ALLOWED_ORIGINS`, `VIMPAC_SESSION_TTL_SECONDS`, `VIMPAC_RETENTION_DAYS`, `VIMPAC_TIME_SYNCED`, `VIMPAC_WEB_DIR` (โฟลเดอร์ build ของเว็บ, ใน image คือ `/app/web`; ไม่ตั้ง/ไม่มี index.html = ไม่เสิร์ฟ static) ดู docs/decisions/0008-serve-web-from-api.md

## สถานะคำขอจาก frontend-web -> backend-api (backend-api, 2026-11-28)
- ข้อ 6 (เสิร์ฟ dist): ทำแล้ว (ADR 0008) ข้อยกเว้น: bundle static เข้าได้โดยไม่ login
- ข้อ 4 (CSRF header): ไม่ต้องส่ง header เพิ่ม; เบราว์เซอร์ส่ง `Origin` เองใน POST/PUT/PATCH/DELETE และ WebSocket และ cookie เป็น SameSite=Strict
- ข้อ 5: login ผิดตอบ 401 และ session หมดอายุตอบ 401 (ทำแล้ว) lockout ตอบ 401 เหมือนรหัสผิดโดยตั้งใจ (ไม่ใช้ 429) ส่วน 429 `rate_limited` (+`Retry-After`) มาจาก rate limit ต่อ IP เท่านั้น frontend ต้องปรับ: mock ใน `src/api/mock/index.ts` และ `mock.test.ts` จำลอง lockout เป็น 429 ซึ่งไม่ตรง API จริง ควรแสดงข้อความ 401 เป็น "ชื่อผู้ใช้/รหัสผ่านไม่ถูกต้อง หรือถูกให้รอ" และ 429 เป็น "ลองบ่อยเกินไป" โดยอ่าน `Retry-After`
- ข้อ 1-3 (ต้องแก้ contracts/openapi.yaml: required, schema ของ LiveFrame/LatestSignal, คอลัมน์ CSV, `X-Time-Synced`): ยังเปิดอยู่ ไม่ได้แก้สัญญาในรอบนี้
- หมายเหตุ: Vite `base: './'` ทำให้ asset เป็น relative ใช้ได้ที่ `/` เท่านั้น (ดู ADR 0008)

---

# คำขอข้าม agent

รูปแบบ: ผู้ขอ → ผู้รับ · เรื่อง · เหตุผล

## frontend-web → backend-api (contracts/openapi.yaml)
1. ระบุ `required` ใน schema ของ response (Machine, DeviceStatus, Event ฯลฯ) type ที่ generate ตอนนี้ทุก field เป็น optional frontend จึงต้องครอบด้วย type ช่วยเอง
2. ระบุรูปแบบ `LiveFrame` และ `LatestSignal` ให้ชัด (ตอนนี้เป็น `object`) ที่ frontend สมมติไว้: `waveform` / `spectrum` เป็น `{x: number[], y: number[], z: number[]}` และแกนความถี่ของ spectrum ไล่จาก 0 ถึง `sample_rate_hz/2` เท่ากันทุก bin ถ้า sensor-signal ใช้รูปแบบอื่นแจ้งด้วย
3. ระบุคอลัมน์ของ CSV จาก `/anomaly/events/{id}/raw` และยืนยัน header `X-Time-Synced` (ค่า `true`/`false`) frontend อ่านค่านี้เพื่อเตือนผู้ใช้
4. ADR 0004: เมื่อตัดสินแล้ว แจ้ง frontend ว่าต้องส่ง CSRF header หรือไม่ ตอนนี้ frontend ส่งเฉพาะ cookie (`credentials: same-origin`) และไม่เก็บ token ที่ใดเลย
5. `/auth/login` ควรตอบ 401 สำหรับรหัสผ่านผิดและ 429 สำหรับ lockout (frontend แสดงข้อความต่างกัน) และ endpoint อื่นตอบ 401 เมื่อ session หมดอายุ (frontend จะกลับไปหน้า login)
6. API ต้องเสิร์ฟ `apps/web/dist` แบบ static และตั้ง path `/api/v1` ตามเดิม (frontend ใช้ hash routing จึงไม่ต้องมี rule fallback)

## frontend-web → infra-devops
1. เพิ่มขั้น build ของเว็บ (`cd apps/web && npm ci && npm run build`) ใน Dockerfile ของ API (multi-stage) หรือใน Makefile และให้ `make test` เรียก `npm test` ใน apps/web ตอนนี้ target `test` / `lint` ยังไม่ครอบ apps/web
2. ตรวจว่า `make check-secrets` ไม่ scan `apps/web/node_modules` และ `dist` (ควรข้ามโฟลเดอร์เหล่านี้)

## frontend-web → ผู้ใช้ (ต้องอนุมัติ)
1. ฟอนต์ไทยที่ bundle เอง: ตอนนี้ใช้ system font stack ล้วน ถ้าต้องการฟอนต์เดียวกันทุกเครื่อง ต้องอนุมัติเพิ่มไฟล์ฟอนต์ (เช่น Noto Sans Thai หรือ Sarabun สัญญาอนุญาต OFL) ไว้ใน apps/web/src/assets หรือ dependency `@fontsource/*`
2. @types/node ไม่ได้เพิ่ม: test หนึ่งไฟล์ใช้ type shim เล็ก ๆ ใน `src/test/node-shim.d.ts` แทน

## frontend-web → sensor-signal / ml-anomaly
1. ค่า sample rate ที่อนุญาตจริง: UI เสนอรายการชั่วคราว 100/200/500/1000 Hz (ต้องยืนยันบน Pi แล้วบันทึกใน docs/hardware-checklist.md)
2. สถิติ 4 ตัวของหน้าภาพรวม (RMS, ความถี่เด่น, Crest factor, Kurtosis) ใน contract ยังไม่บอกว่ารวมแกนหรือแยกแกน frontend แสดงเป็นค่าเดียว

---

# หน้าใหม่ตามดีไซน์ Blue/Gold (frontend-web, 2026-11-30)

หน้า แดชบอร์ด / วัดสัญญาณ & ISO / เก็บข้อมูลฝึกโมเดล / เครือข่าย อยู่ใน `apps/web/src/measure/` ใช้ข้อมูลจำลองใน mock mode
ส่วนที่ใน `contracts/openapi.yaml` ยังไม่มี `real` mode จึงตอบ "ส่วนนี้ยังไม่มีข้อมูลจากอุปกรณ์" ไม่ใส่ข้อมูลปลอม
ต้องการจากผู้ที่รับผิดชอบสัญญา (ยังไม่ได้แก้ contracts ในรอบนี้)

## frontend-web → backend-api (contracts/openapi.yaml)
1. **ผู้ใช้และสิทธิ์**: `/auth/me` ควรคืน `role` (`user` | `super_admin`) และชื่อที่แสดง หน้าเก็บข้อมูลฝึกโมเดลต้องเข้าได้เฉพาะ `super_admin` และฝั่ง API ต้องบังคับด้วย (หน้าเว็บซ่อนเมนูเท่านั้น ไม่ใช่การป้องกัน) ทุกคำสั่งที่มีผลต่อเครื่องต้องมี audit log
2. **เครื่องจักรสำหรับวัด ISO**: field ต่อเครื่อง `code` (เช่น MTR-C), `kw`, `base` (`rigid`|`flex`), `rpm`, `supply_hz`, `custom_limit_mms` ตอนนี้ `Machine` มีแค่ `name`/`state`
3. **ประวัติการวัด (session)**: `GET /machines/{id}/sessions` และ `POST` ฟิลด์ `started_at`, `duration_s`, `rms_mms` (แกนที่แรงสุด), `zone` (A–D คำนวณฝั่งเซิร์ฟเวอร์จากตารางเดียวกับ `analysis`), `prediction` (`label`, `confidence`, `probs`), `by` เวลาต้องมี flag `time_synced`
4. **วัดสด**: ใช้ `/live` เดิมได้ แต่ frame ต้องมี `level` ต่อแกน, สถิติ 20 วิ (min/mean/max), `peak_accel`, `read_error_pct`, `clipping`, และผลทำนายของทั้ง 1D-CNN และ XGBoost แยกกัน (ดู `ml/` ข้อ 2)
5. **เก็บข้อมูลฝึก** (ทำแล้ว 2026-12-01: `/collect/*`, `app/collect`, ADR 0009): `GET /collect/files`, `POST /collect` (`machine`, `duration_s`, `filename`, `label`) พร้อมสถานะความคืบหน้า, `GET /collect/files/{name}` และ zip ทั้งหมด ชื่อไฟล์ต้องถูกตรวจ (ไม่มี path, ไม่มี `..`) และห้ามให้ API รัน shell อิสระ
6. **เครือข่าย** (ทำแล้ว 2026-12-01: `/network/overview`, `/network/wifi/saved/connect`, `/network/hotspot`, scan/connect ใช้งานจริง; คำขอเดิม): ตอนนี้มีเฉพาะ `/network/status`, `/network/wifi/scan`, `/network/wifi/connect` ต้องเพิ่ม: รายการเครือข่ายที่บันทึกไว้, connect จากรายการที่บันทึก, สถานะ/เปิด/ปิด hotspot, IP ในวงแลน, hostname (รหัสผ่าน Wi-Fi ห้ามอยู่ใน response หรือ log)
7. **การ์ดอุปกรณ์** (sidebar): ชื่ออุปกรณ์, สถานะเซ็นเซอร์ + ที่อยู่ I2C ใช้ `/device` กับ `/device/status` ได้ถ้าเพิ่ม field

## frontend-web → ml-anomaly / sensor-signal
1. ดีไซน์แสดงผลทำนาย 4 คลาส: Unbalance, Foundation looseness, Normal, Others ส่วนโมเดล ONNX ที่เทรนใน `prototype/` ตอนนี้เป็น 2 คลาส (normal/abnormal) ต้องตัดสินใจว่าจะเทรนแบบ 4 คลาส (`MODE=multiclass` ใน `cnn_common.py`) หรือปรับดีไซน์ ต้องถามผู้ใช้ก่อนเปลี่ยนรูปแบบโมเดล/สัญญา feature
2. XGBoost และ 1D-CNN ต้องส่งผลแยกกัน (probabilities ต่อคลาส) ตามที่หน้า "วัดสัญญาณ" แสดงสองการ์ด
3. เกณฑ์ ISO ในหน้าเว็บ (`apps/web/src/measure/iso.ts`) ต้องตรงกับตารางฝั่ง `analysis` (ดูค่าใน `docs/decisions/0011-iso-vibration-limits.md`) เป็นค่าอ้างอิง ไม่ใช่การรับรอง ISO 20816

## frontend-web → ผู้ใช้
1. ฟอนต์: ดีไซน์ต้นฉบับใช้ Google Fonts (Inter + Noto Sans Thai) แต่ระบบต้องทำงานได้โดยไม่มีอินเทอร์เน็ต หน้าเว็บจึงใช้ system font stack ต่อไป ตัวหนังสือจะต่างจากดีไซน์เล็กน้อย ถ้าต้องการฟอนต์ตรงดีไซน์ต้องอนุมัติ bundle ไฟล์ฟอนต์ (ดูข้อ 1 ด้านบน)
2. เส้นทางเดิม (`#/devices`, `#/m/<id>/<tab>`: ภาพรวม/Live/Baseline/ประวัติ/ตั้งค่าแบบตรวจจับความผิดปกติ) ยังอยู่ เพราะดีไซน์ใหม่ไม่มีหน้าเทียบเท่า และใช้ API จริงตามสัญญาได้แล้ว ต้องการให้ลบหรือคงไว้
3. ปุ่ม "ตั้งค่า" ในเมนูข้างยังไม่มีหน้า (ดีไซน์เป็นลิงก์ว่าง) แสดงเป็นเมนูที่กดไม่ได้ "เร็ว ๆ นี้" และปุ่มกระดิ่งแจ้งเตือนยังไม่ได้ทำ เพราะดีไซน์ไม่ได้กำหนดว่าแจ้งเตือนอะไร


## 2026-12-01 — งานข้ามโฟลเดอร์และ dependency ที่ผู้ใช้สั่งให้ทำ (รายการพร้อมใช้ข้อ 1-6)
- **Dependency ใหม่:** `onnxruntime>=1.18,<2` ใน `apps/api/requirements.txt` (รันโมเดลสด) ผู้ใช้สั่งให้ทำฟีเจอร์วัดสด+ทำนาย ถือเป็นการอนุมัติ ยังไม่ได้ยืนยันว่า wheel aarch64 ติดตั้งได้บน image (checklist)
- **สัญญาเปลี่ยน:** `contracts/openapi.yaml` (`/collect/*`, `/measure/*`, `/network/overview`, `/network/hotspot`, `/network/wifi/saved/connect`, `User.role`), `contracts/db-schema.sql` (`users.role`, `measure_machines`, `measure_sessions`)
- **ml-anomaly:** `app/models/` (fft_features.py, predictor.py) และ `ml/models/` เขียนโดย agent หลักเพื่อให้วัดสดทำงาน; `prototype/train_all.py` ยังแปลงทุกป้ายที่ไม่ใช่ normal เป็น abnormal ต้องแก้เป็นหลายคลาสเพื่อให้หน้าเว็บแยก Unbalance/Looseness ได้
- **sensor-signal:** `app/collect/recorder.py` และ `app/live/measurer.py` อ่านเซนเซอร์แบบ polling เหมือน `prototype/collect_data.py` (ที่ใช้ได้บน Pi เดิม) ไม่ได้ใช้ `app/sensor/mpu6050.py` (FIFO) เพราะ FIFO ยังไม่ยืนยันบนฮาร์ดแวร์ ควรรวมสองทางเมื่อยืนยันแล้ว
- **infra-devops:** `docker-compose.yml` เพิ่ม mount `ml/models` และ env `VIMPAC_MODELS_DIR`, `VIMPAC_REAL_SENSOR`; ไฟล์ใหม่ `docker-compose.lan.yml`, `scripts/lan.sh`, `infrastructure/host/setup-pi.sh`; `vimpac-wifi-handler.sh` เพิ่มคำสั่ง INFO/SAVED/UP/HOTSPOT และ unit ใส่ `KillMode=process`
