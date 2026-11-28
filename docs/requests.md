# คำขอระหว่าง agent / ถึงผู้ใช้

รูปแบบ: `[วันที่] จาก -> ถึง : เรื่อง`

## ถึงผู้ใช้ (backend-api, 2026-11-28)

### R1. Dependency ที่ยังไม่ได้เพิ่ม (ต้องอนุมัติ)
`apps/api/requirements.txt` มีเฉพาะ fastapi, uvicorn, pydantic (ชื่อใน docs/architecture/mvp.md) ส่วนที่ต้องขออนุมัติ:
- `argon2-cffi` หรือ `bcrypt`: กฎ auth ระบุ argon2/bcrypt แต่ยังไม่ได้เพิ่ม ตอนนี้ใช้ `hashlib.scrypt` (stdlib) ชั่วคราว รูปแบบ hash มี prefix `scrypt$` จึงย้ายได้ภายหลัง
- `websockets` (หรือ `uvicorn[standard]`): uvicorn ต้องมี library WebSocket ถึงจะรับ `/live` ได้ใน image จริง (ในเครื่องพัฒนามี websockets 12.0 อยู่แล้ว แต่ requirements.txt ไม่ได้ระบุ)
- `pytest` และ `httpx` (dev only): ใช้รัน tests (`TestClient` ต้องใช้ httpx) ควรแยก `requirements-dev.txt` ไม่ให้ลงใน image
- formatter/linter ตาม Makefile ยังไม่กำหนด (ruff?)

### R2. ADR 0004 (CSRF/cookie) ยังไม่ตัดสิน
โค้ดใช้ค่าเริ่มต้นที่ง่ายที่สุดและปลอดภัยพอ โดยมี `TODO(ADR 0004)` ใน `app/api/routes/auth.py` และ `app/core/config.py`:
cookie `HttpOnly` + `SameSite=Strict`, `Secure` เปิดด้วย env `VIMPAC_COOKIE_SECURE` (ค่าเริ่มต้นปิด เพราะทางเข้า LAN เป็น HTTP)
ยังไม่มี: การตรวจ Origin/Host ของ POST/PUT/PATCH/DELETE และ WebSocket upgrade, CSRF token
ต้องตัดสินก่อนเปิดผ่าน tunnel จริง

### R3. คำถามที่ต้องการคำตอบ
- IP ของ client เมื่ออยู่หลัง tunnel: ตอนนี้ rate limit ใช้ `request.client.host` (อาจเป็น IP ของ cloudflared ทั้งหมด จึงใช้ร่วมกัน) จะเชื่อ `CF-Connecting-IP` ไหม (ปลอมได้ถ้าเปิดพอร์ตตรง)
- `time_synced`: ไม่มีวิธีตรวจ NTP โดยไม่รันคำสั่ง shell ตอนนี้อ่านจาก env `VIMPAC_TIME_SYNCED` (ค่าเริ่มต้น false) ต้องการให้ host service รายงานสถานะ sync ผ่าน socket (ขอ infra-devops เพิ่มคำสั่ง `TIME`)?
- สถานะ `watch` ของเครื่อง: API ยังไม่สร้างค่านี้ (ต้องใช้ logic consecutive windows ของ detector)
- Overview `stats` (4 ค่า) ส่งเป็น `{}` จนกว่า contracts/features.md จะกำหนดการรวมแกน
- Raw CSV `/raw`: ตอบ 501 เมื่อมี raw แล้ว เพราะรูปแบบ BLOB และคอลัมน์ยัง TBD

## ถึง sensor-signal
- implement protocol ใน `apps/api/app/interfaces.py`: `SensorService`, `LiveSource`, `BaselineBuilder` (ร่วมกับ ml-anomaly) แล้ว inject ผ่าน `create_app(settings, Services(...))`
- reader ต้องเขียน `capture_sessions`, `feature_windows` (`wall_time` ควรไม่ NULL เพราะ contract ให้ `time` เป็น date-time) และ `baselines.windows_collected`

## ถึง ml-anomaly
- implement `ModelRegistry.active_model()` ใน `app/interfaces.py` (`/models/active` ตอบ 404 เมื่อไม่มีโมเดล)

## ถึง infra-devops
- `apps/api/Dockerfile` ใช้ `python -m app.main` ได้แล้ว; สร้างผู้ใช้แรกด้วย `docker compose exec app python -m app.manage create-user <name>`
- Dockerfile ยังไม่ copy `contracts/`: schema จึงถูกแพ็กเป็น `app/repositories/schema.sql` (test ตรวจว่าตรงกับ contracts/db-schema.sql)
- env ที่ API อ่าน: `VIMPAC_DB_PATH` (ค่าเริ่มต้น /data/vimpac.db), `VIMPAC_HOST`, `VIMPAC_PORT`, `DEVICE_ID`, `WIFI_SOCKET_PATH`, `VIMPAC_COOKIE_SECURE`, `VIMPAC_SESSION_TTL_SECONDS`, `VIMPAC_RETENTION_DAYS`, `VIMPAC_TIME_SYNCED`
