# คำขอระหว่าง agent / ถึงผู้ใช้

รูปแบบ: `[วันที่] จาก -> ถึง : เรื่อง`

## ถึงผู้ใช้ (backend-api, 2026-11-28)

### R1. Dependency ที่ยังไม่ได้เพิ่ม (ต้องอนุมัติ)
`apps/api/requirements.txt` มีเฉพาะ fastapi, uvicorn, pydantic (ชื่อใน docs/architecture/mvp.md) ส่วนที่ต้องขออนุมัติ:
- `argon2-cffi` หรือ `bcrypt`: กฎ auth ระบุ argon2/bcrypt แต่ยังไม่ได้เพิ่ม ตอนนี้ใช้ `hashlib.scrypt` (stdlib) ชั่วคราว รูปแบบ hash มี prefix `scrypt$` จึงย้ายได้ภายหลัง
- `websockets` (หรือ `uvicorn[standard]`): uvicorn ต้องมี library WebSocket ถึงจะรับ `/live` ได้ใน image จริง (ในเครื่องพัฒนามี websockets 12.0 อยู่แล้ว แต่ requirements.txt ไม่ได้ระบุ)
- `pytest` และ `httpx` (dev only): ใช้รัน tests (`TestClient` ต้องใช้ httpx) ควรแยก `requirements-dev.txt` ไม่ให้ลงใน image
- formatter/linter ตาม Makefile ยังไม่กำหนด (ruff?)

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
- lockout เป็นรายผู้ใช้ (ไม่ผูก IP) และ audit_log ไม่เก็บ IP จึงไม่มีจุดอื่นที่ใช้ client address
- infra-devops: ตั้ง `VIMPAC_TRUSTED_PROXIES` เป็น subnet ที่ pin ไว้ใน compose (ไม่ใช่ 0.0.0.0/0)

## ถึง sensor-signal
- implement protocol ใน `apps/api/app/interfaces.py`: `SensorService`, `LiveSource`, `BaselineBuilder` (ร่วมกับ ml-anomaly) แล้ว inject ผ่าน `create_app(settings, Services(...))`
- reader ต้องเขียน `capture_sessions`, `feature_windows` (`wall_time` ควรไม่ NULL เพราะ contract ให้ `time` เป็น date-time) และ `baselines.windows_collected`

## ถึง ml-anomaly
- implement `ModelRegistry.active_model()` ใน `app/interfaces.py` (`/models/active` ตอบ 404 เมื่อไม่มีโมเดล)

## ถึง infra-devops
- `apps/api/Dockerfile` ใช้ `python -m app.main` ได้แล้ว; สร้างผู้ใช้แรกด้วย `docker compose exec app python -m app.manage create-user <name>`
- Dockerfile ยังไม่ copy `contracts/`: schema จึงถูกแพ็กเป็น `app/repositories/schema.sql` (test ตรวจว่าตรงกับ contracts/db-schema.sql)
- env ที่ API อ่าน: `VIMPAC_DB_PATH` (ค่าเริ่มต้น /data/vimpac.db), `VIMPAC_HOST`, `VIMPAC_PORT`, `DEVICE_ID`, `WIFI_SOCKET_PATH`, `VIMPAC_COOKIE_SECURE` (ค่าเริ่มต้น true), `VIMPAC_ALLOWED_ORIGINS`, `VIMPAC_SESSION_TTL_SECONDS`, `VIMPAC_RETENTION_DAYS`, `VIMPAC_TIME_SYNCED`
