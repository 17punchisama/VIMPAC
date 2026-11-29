# Review 2: branch feat/backend-api-skeleton (backend-api) หลัง rebase

วันที่: 2026-11-28 · ผู้ตรวจ: reviewer (อ่านอย่างเดียว) · ต่อจาก docs/reviews/2026-11-28-backend-api-review.md
Base ที่ rebase: 44901ca (feat/infra-review-fixes ณ จุดนั้น) branch มี 16 commits (829fc80 ถึง a105599) ตรวจที่ worktree `.claude/worktrees/agent-ad7bee2a6c13cab3f`
หมายเหตุ: `feat/infra-review-fixes` ตอนนี้ไปไกลกว่า base (มี commit quick-tunnel / `VIMPAC_ALLOWED_ORIGINS` ใน compose) การเทียบ `git diff feat/infra-review-fixes..feat/backend-api-skeleton` จึงโชว์ไฟล์ infra เป็นลบ นั่นเป็นผลของ base ที่ต่างกัน ไม่ใช่การแก้ของ agent ใช้ merge-base 44901ca แทน

## สิ่งที่รันเอง กับสิ่งที่อ่านอย่างเดียว

รันเอง (ที่ worktree):
- `cd apps/api && python -m pytest -q`: **137 passed** (1 warning จาก anyio/pytest เรื่อง CallSpec2 ไม่เกี่ยวกับโค้ด) ใช้เวลา 58 วินาที นี่คือการรันหลัง rebase ที่ agent บอกว่าไม่ได้รัน
- `bash scripts/check-secrets.sh`: **OK** (exit 0) ใช้ scanner รุ่น hardening ของ infra
- `bash scripts/test-check-secrets.sh`: 14/14 checks passed
- `python -m ruff check .`: All checks passed; `python -m ruff format --check .`: 37 files already formatted
- `cmp` ระหว่าง contracts/db-schema.sql กับ apps/api/app/repositories/schema.sql: **เหมือนกันทุก byte** และ contracts/db-schema.sql ไม่ถูกแก้ใน branch (เทียบกับ merge-base)
- probe ของผู้ตรวจเอง (สคริปต์อยู่นอก repo, TestClient + SQLite ชั่วคราว, รหัสผ่านทดสอบประกอบตอนรัน): ตัวแปรของ Origin, WebSocket path, key ของ IP, audit ที่โตตาม username, ความเร็ว rate limiter (ดูผลในแต่ละข้อ)

อ่านอย่างเดียว ไม่ได้รัน:
- `make test` (Makefile ใน main ยังพิมพ์ "apps/api tests do not exist yet" บรรทัด 12 คือยังไม่เรียก pytest ของ API ตามคำขอ R1 ถึง infra-devops จึงยังไม่มี gate อัตโนมัติ)
- เวลา/RAM ของ argon2id บน Pi 5, พฤติกรรม uvicorn/websockets ใน image จริง, ที่อยู่ peer จริงเมื่อ publish แบบ loopback ผ่าน bridge, header `CF-Connecting-IP` จริงจาก cloudflared, unix socket Wi-Fi จริง, Docker build บน arm64
- ไม่มีหลักฐานจากฮาร์ดแวร์/Pi/tunnel ใดๆ ผลทั้งหมดมาจาก TestClient และ SQLite ชั่วคราว

## Verdict

**ไม่มี HIGH** H1 เดิม (check-secrets ไม่ผ่าน) แก้แล้ว: `check-secrets` ผ่านและ test ของ scanner ผ่าน
ช่องโหว่ที่เคยเป็น MEDIUM ของรอบก่อน (CSRF/Origin, rate limit หลัง tunnel, lockout DoS) ปิดได้จริงตามที่ทดสอบ ไม่พบ bypass ของ Origin check
เหลือ MEDIUM ใหม่ 4 ข้อ ทั้งหมดเกี่ยวกับการโจมตีแบบกระจาย IP (โดยเฉพาะ IPv6) และทรัพยากรของ Pi: ควรแก้หรือบันทึกเป็นความเสี่ยงที่ยอมรับก่อนเปิดผ่านอินเทอร์เน็ตจริง แต่ไม่ถึงขั้นห้าม merge

## สถานะข้อพบรอบก่อน

| ข้อ | สถานะ | หลักฐาน |
|---|---|---|
| H1 check-secrets | แก้แล้ว | รันเอง: OK, 14/14 |
| M1 CSRF/Origin/Secure/pin | แก้แล้ว (ข้อ 3 ไม่ทำตามการตัดสินใจของผู้ใช้) | ดูหัวข้อ Origin ด้านล่าง; Secure ค่าเริ่มต้น true (config.py `cookie_secure`); fastapi pin `>=0.133.1,<0.134` |
| M2 rate limit หลัง tunnel | แก้บางส่วน | `core/clientip.py` ใช้ `CF-Connecting-IP` เฉพาะ peer ที่อยู่ใน CIDR; เหลือ M-B, M-A ด้านล่าง |
| M3 lockout DoS / ไม่มีทางกู้ | แก้แล้ว | backoff ต่อ (username, IP), CLI `unlock/revoke-sessions/set-password` |
| M4 audit ไม่ครบ | แก้ส่วนใหญ่ | failed login มี audit รวมแถว; wifi_connect audit ก่อน+หลัง; logout และการปฏิเสธ 401/403/Origin ยังไม่ audit (ยอมรับได้) |
| M5 drift สัญญา | แก้ส่วนใหญ่ | ดูหัวข้อสัญญา; เหลือ low |
| M6 requirements | แก้แล้ว | requirements.txt pin ช่วง minor + websockets + argon2-cffi; requirements-dev.txt มี pytest/httpx/ruff |
| L1 verify ใน write transaction | แก้แล้ว | auth.py อ่านนอก transaction, hash นอก transaction; มี test `test_login_does_not_hold_write_transaction_while_hashing` |
| L3 Wi-Fi ssid/password ควบคุมอักขระ, `/network/status` กลืน error | ยังเหมือนเดิม | schemas.py `WifiConnectRequest`, device.py `network_status` (ไม่ได้ถูกส่งไปที่ socket ในตอนนี้) |
| L4 `/live` ไม่ผ่าน rate limit/ไม่มีเพดาน connection | ยังเหมือนเดิม | middleware `@app.middleware("http")` ไม่ครอบ WebSocket |

## HIGH

ไม่มี

## MEDIUM

### M-A. Rate limiter มี `_prune` ที่ทำให้ event loop ค้างเมื่อมี key จำนวนมาก (DoS)
- ไฟล์: apps/api/app/core/ratelimit.py:26-35 (เรียกจาก middleware ใน apps/api/app/main.py `rate_limit_and_headers` ซึ่งเป็น async จึงบล็อก event loop ทั้งตัว)
- เมื่อ `len(_hits) > 10_000` ทุกการเรียก `allow` จะวนทุก key (O(n)) และ key ที่ยังอยู่ในหน้าต่างไม่ถูกลบ ดังนั้น n ไม่ลด แต่ละ request จึงจ่าย O(n) ต่อเนื่อง
- ทำซ้ำ: `RateLimiter(10, 300)` แล้วเรียก `allow("k%d" % i)` 30,000 ครั้ง ผลที่ผู้ตรวจวัดบนเครื่องพัฒนา (Windows ไม่ใช่ Pi): **119.6 วินาที** (เฉลี่ยราว 6 ms ต่อ request ที่ n ประมาณ 20,000 และโตเชิงเส้นตาม n) บน Pi จะช้ากว่า
- ผู้โจมตีต้องมี key ต่างกันจำนวนมาก: ทำได้ง่ายด้วย IPv6 หมุนที่อยู่ใน /64 เพราะ key เป็นที่อยู่เต็ม (ดู M-B) ผ่าน header ที่ Cloudflare ส่งมา ตัวเดียวทำให้ dashboard ค้างทั้งระบบ (availability) โดยไม่ต้อง login
- ข้อเสนอ: ลบ key หมดอายุแบบ amortized (ทุก N วินาทีหรือทุก M ครั้ง) และตั้งเพดานแข็ง (ถ้าเกินให้ปฏิเสธ key ใหม่หรือรวมเป็น bucket เดียว) และรวม IPv6 เป็น /64 (M-B)
- test ที่หายไป: ไม่มี test ที่ใส่ key จำนวนมากแล้ววัดเวลา

### M-B. IPv6 ไม่ถูกรวมเป็น prefix: rate limit และ backoff รายคู่ (username, IP) ถูกข้ามได้ด้วยผู้โจมตีรายเดียว
- ไฟล์: apps/api/app/core/clientip.py:46-58 (`resolve_client_ip` คืนที่อยู่ IPv6 เต็ม)
- ทำซ้ำ: `resolve_client_ip("10.89.77.5", ["2001:db8::1"], nets)` และ `["2001:db8::2"]` ได้ key ต่างกัน (ผู้ตรวจรันแล้ว) ผู้โจมตีที่มี /64 (มาตรฐานของ ISP ที่บ้าน) จึงมี key ไม่จำกัด: ทั้ง login rate limit (10 ครั้ง/5 นาที ต่อ IP), backoff 1-300 วินาทีต่อคู่ และ api limiter 240/นาที ถูกข้ามทั้งหมด
- ADR 0005 บันทึกข้อจำกัด "โจมตีกระจายหลาย IP" ไว้แล้ว แต่ไม่ได้ระบุว่า IPv6 ทำให้กลายเป็นผู้โจมตีรายเดียว แนวป้องกันที่เหลือคือรหัสผ่านอย่างน้อย 10 ตัวอักษร (schemas.py `CreateUserRequest`) กับต้นทุน CPU ของ argon2
- ข้อเสนอ: ใช้ /64 เป็น key ของ IPv6 (IPv4 ใช้ /32 เหมือนเดิม) และเขียนใน ADR; พิจารณาเพิ่มเพดานรวมต่อ username ที่ไม่ล็อกผู้ใช้จริง (เช่น ชะลอทุกคำขอ login ของ username นั้นแบบเบา) ซึ่งเป็นการตัดสินของผู้ใช้ตาม CLAUDE.md (มีผลต่อความปลอดภัย)

### M-C. audit_log โตไม่จำกัดจาก login ล้มเหลวที่ username/IP ไม่ซ้ำ
- ไฟล์: apps/api/app/api/routes/auth.py `_record_failure` (รวมแถวเฉพาะคู่ (username, IP) เดียวกัน), apps/api/app/repositories/data.py `run_retention` (docstring ระบุว่า audit_log ไม่ถูกลบ)
- ทำซ้ำ: ส่ง login ผิด 50 ครั้งด้วย username ต่างกัน 50 ชื่อ: ได้ `auth.login_failed` 50 แถวและ state `loginfail:` 50 แถว (ผู้ตรวจรัน) ตัวแปรที่ผู้โจมตีควบคุม: username ที่ไม่มีในระบบก็สร้างแถว (target ถูก sanitize เหลือ a-z0-9._- ยาวสุด 64 แล้ว ส่วนนี้ดี)
- ผลรวมกับ M-B: ผู้โจมตีรายเดียวเขียนแถวถาวรได้ตามอัตราที่ argon2/CPU ของ Pi รับได้ ไปจนเต็มการ์ด SD ซึ่งกระทบ sensor writer และ DB ทั้งหมด (ผู้ตรวจไม่ได้วัดอัตราจริงบน Pi)
- ส่วนแถว `loginfail:` ใน settings ถูกลบโดย retention หลังว่าง 1 ชม. (มี test) จึงโตจำกัด แต่ audit ไม่มีการลบ
- ข้อเสนอ: เพดานจำนวนแถว `auth.login_failed` (เช่นรวมต่อ IP หรือรวมทั้งหมดต่อหน้าต่าง) หรือ retention เฉพาะ action นี้ ต้องไม่ลบ audit ของคำสั่งที่มีผลต่อเครื่อง

### M-D. argon2id ใช้ค่าเริ่มต้นของ library (64 MiB ต่อการ verify) ไม่มีการจำกัดจำนวนที่รันพร้อมกัน และไม่มีหลักฐานบน Pi
- ไฟล์: apps/api/app/core/security.py `_ARGON2 = PasswordHasher()` และ auth.py (endpoint แบบ sync รันใน thread pool)
- ค่าเริ่มต้นของ argon2-cffi 25.x: time_cost 3, memory 64 MiB, parallelism 4 (ผู้ตรวจอ่านจากเอกสาร library ไม่ได้รันวัด) ถ้ามีหลาย IP (M-B) ยิง login พร้อมกันได้หลาย thread: หน่วยความจำที่ต้องใช้ = จำนวน thread x 64 MiB โดยไม่มี semaphore (thread pool เริ่มต้นของ anyio ประมาณ 40) จึงเสี่ยง OOM ของ container บน Pi
- ไม่มีรายการใน docs/hardware-checklist.md สำหรับ "เวลา login และ RAM ของ argon2id บน Pi 5" ตามกฎ "ห้ามเดา" (ผู้ตรวจ grep ไม่พบคำว่า argon/hash)
- ข้อเสนอ: จำกัดการ hash พร้อมกัน (semaphore 1-2) และเพิ่มรายการวัดจริงใน hardware-checklist (ขอผ่าน docs/requests.md ถึงผู้ดูแลไฟล์นั้น หรือ backend-api ใส่ถ้าได้รับอนุญาต)

## ผลการตรวจละเอียดตามที่ขอ

### (1) Origin check ตาม ADR 0004 ทางเลือก 1: ไม่พบ bypass
โค้ด: apps/api/app/main.py (middleware ตรวจหลัง rate limit, ก่อนถึง route), apps/api/app/api/deps.py `origin_allowed`, apps/api/app/api/routes/device.py `live_ws`, apps/api/app/core/config.py
probe (รันเอง) บน POST /machines ด้วย session ที่ถูกต้อง:

| Origin ที่ส่ง | ผล |
|---|---|
| ตรง exact | 201 |
| `null` | 403 |
| ลงท้าย `/` | 403 |
| `:443` เพิ่ม | 403 |
| ลงท้ายจุด `.` | 403 |
| `https://dash.test@evil.test` | 403 |
| `https://dash.test.evil.test` | 403 |
| `http://` แทน `https://` | 403 |
| ไม่มี Origin | 403 |
| Referer ตรงแต่ไม่มี Origin | 403 |
| ตัวพิมพ์ใหญ่ของ scheme | 201 (ถูกต้อง origin ไม่แยกตัวพิมพ์ และเบราว์เซอร์ส่งเป็นตัวเล็กอยู่แล้ว) |

- HEAD /machines: 405 (FastAPI ไม่สร้าง HEAD ให้ GET) GET ที่ส่ง `X-HTTP-Method-Override: DELETE`: 200 (ถูกเพิกเฉย ไม่มี middleware override) ผู้ตรวจ grep แล้ว GET ไม่มี side effect
- เมธอดตัวพิมพ์เล็ก: ไม่ได้ทดสอบ (httpx ปรับเป็นตัวใหญ่) ผู้ตรวจอ่านแล้ว Starlette เทียบเมธอดแบบ case-sensitive กับ route จึงได้ 405 ไม่ผ่านเข้า handler
- WebSocket: `/api/v1/live` ไม่มี Origin: ปิดก่อน accept, Origin ผิด: ปิดก่อน accept, Origin ถูก+cookie: accept `/api/v1/live/` และ `/api/v1//live` ถูกปฏิเสธทุกกรณี (route ไม่ตรง) ไม่มีเส้นทางสำรองที่ข้าม Origin
- ลำดับ: rate limit (ตาม IP) -> Origin -> auth ใน dependency ดังนั้นการปฏิเสธ Origin ยังนับ rate limit และคำขอที่ Origin ถูกยังผ่าน auth ตามปกติ (test `test_every_http_route_requires_auth_except_login_and_health` ยังตรวจจาก `app.routes`)
- Fail-closed เมื่อ allowed list ว่าง: ยืนยันด้วย test + อ่านโค้ด (`origin_allowed` คืน False เมื่อไม่มี Origin หรือรายการว่าง) ค่า env ผิดรูป (wildcard, ไม่มี scheme, มี path) ทำให้ app ไม่ start (`_parse_origins`)
- ข้อสังเกต LOW: `effective_allowed_origins()` สร้าง `https://<DEVICE_ID>.vimpac.site` โดยไม่ lower-case `DEVICE_ID` ขณะที่ Origin ของ request ถูก lower-case ก่อนเทียบ: ถ้า `DEVICE_ID` มีตัวพิมพ์ใหญ่ จะไม่มี origin ไหนตรงเลย (fail closed ไม่ใช่ช่องโหว่ แต่ dashboard ใช้ไม่ได้) และ DEVICE_ID ไม่ถูกตรวจรูปแบบ
- ข้อสังเกต LOW: ข้อจำกัดที่ต้องบอก frontend: ใช้ `fetch` (ส่ง Origin เสมอ) ไม่ใช้ form post แบบ navigate ร่วมกับ `Referrer-Policy: no-referrer` เพราะจะส่ง `Origin: null`
- Secure cookie เป็นค่าเริ่มต้น (`cookie_secure=True`, `_bool(..., True)`) test `test_secure_is_the_default_and_env_can_turn_it_off` ผ่าน ผลข้างเคียงที่ต้องจัดการ: เข้า LAN ผ่าน http จะ login ไม่ติดโดยไม่มีข้อความ ตรงกับ R2 ใน docs/requests.md อยู่แล้ว
- test ทั้งหมดของ Origin ใช้ TestClient ที่ตั้ง header Origin เป็นค่าเริ่มต้นใน conftest; ไม่มีหลักฐานจาก uvicorn จริงหรือเบราว์เซอร์จริงที่อยู่หลัง Cloudflare (Cloudflare ส่ง Origin ผ่านโดยไม่แก้ เป็นข้อสมมุติที่ยังไม่ยืนยัน)

### (2) client IP หลัง trusted proxy
- X-Forwarded-For ไม่ถูกอ่านที่ใดเลย (grep + test `test_x_forwarded_for_is_never_used`)
- header ซ้ำหลายค่า (`getlist` ต้องได้ 1 ค่า) หรือค่ามี comma: ใช้ peer แทน (ผู้ตรวจรัน: ได้ peer ทั้งสองกรณี); ค่ามี zone id (`%eth0`) หรือไม่ใช่ IP: ใช้ peer
- peer เป็น IPv4-mapped IPv6 (`::ffff:10.89.77.5`) ถูก normalize แล้วอยู่ใน CIDR ถูกต้อง; ค่า header แบบ mapped ถูก normalize เป็น IPv4 (ผู้ตรวจรัน)
- CIDR กว้างเกิน: ปฏิเสธที่ IPv4 ต่ำกว่า /8 และ IPv6 ต่ำกว่า /32, ข้อความ error ไม่แสดงค่าที่ใส่ (test `test_over_broad_or_malformed_config_refused`) หมายเหตุ: /8 ยังกว้างมาก ในทางปฏิบัติควรให้ใช้ subnet ของ compose เท่านั้น เป็นเพียงข้อเสนอ
- compose ตรงกับเอกสาร: infrastructure/docker-compose.yml (ที่ base 44901ca) ตั้ง `VIMPAC_TRUSTED_PROXIES=10.89.77.0/24` และ network `vimpac` subnet `10.89.77.0/24` และ infrastructure/README.md ระบุ subnet เดียวกันกับข้อความว่า publish แบบ loopback ถึง app จาก gateway `10.89.77.1` ซึ่งอยู่ใน /24 ที่เชื่อ: ผู้ใช้ที่เข้าถึง `127.0.0.1:8000` บน host ตั้ง `CF-Connecting-IP` เองได้ (บันทึกไว้ใน README แล้ว ยอมรับได้ ผู้ใช้ระดับนั้นเข้าถึง DB ได้อยู่แล้ว) ข้อนี้ผู้ตรวจอ่านเท่านั้น ที่อยู่ peer จริงต้องยืนยันบน Pi (Docker rootful/rootless ต่างกันได้) ยังไม่อยู่ใน hardware-checklist
- ข้อนี้ยังมี M-A/M-B ที่เกี่ยวข้อง

### (3) login backoff, loginguard, CLI เจ้าของเครื่อง
- ตาราง: ล้มเหลวครั้งที่ 5 รอ 1 วินาที ครั้งที่ 6 รอ 2 วินาที ... สูงสุด 300 วินาที (`delay_for`) ตรงกับสัญญาและ ADR 0005; ความพยายามระหว่างรอไม่ถูกนับ จึงยืดเวลารอไม่ได้ (test `test_attempt_during_wait_does_not_extend_it`)
- 401 body เหมือนกันทั้งรหัสผิด/ไม่มีบัญชี/ระหว่างรอ และไม่มี Set-Cookie (test `test_responses_indistinguishable` ครอบกรณีรอด้วย ซึ่งรอบก่อนไม่มี) verify ทำหนึ่งครั้งเสมอ (DUMMY_HASH เมื่อไม่มีบัญชีหรือกำลังรอ) ความต่างเวลาที่เหลือ: เส้นทางที่กำลังรอไม่มีการเขียน DB จึงเร็วกว่าเล็กน้อย ไม่ได้วัด และเนื่องจาก username ที่ไม่มีก็เข้าสถานะรอได้ด้วย จึงไม่แยก username จริงออกจากปลอม
- key = sha256(username)[:24] + IP เก็บใน `settings` คีย์ `loginfail:` ไม่เก็บ username ดิบ; การอ่านสถานะแล้วเขียนผลทำใน transaction เดียวซึ่งอ่านซ้ำภายใน (`_record_failure`) จึงไม่เสีย update แต่คำขอขนานหลายตัวที่อ่านก่อนมีการเขียนจะ hash ได้พร้อมกัน (เดาขนานได้ในช่วงเวลาสั้น ถูกจำกัดโดย rate limit ต่อ IP)
- argon2/scrypt verify ทำนอก write transaction (ยืนยันด้วย test ที่ monkeypatch และอ่านโค้ด)
- state โต: ดู M-C (audit) ส่วน settings มี purge หลัง 1 ชม. และมี test; `audit_log` ใช้ AUTOINCREMENT จึงไม่มีการใช้ id ซ้ำ ทำให้ `update_detail` ด้วย id ปลอดภัย
- `app/manage.py`: unlock ล้าง state ของผู้ใช้ (ทุก IP) และ audit `auth.unlock`; revoke-sessions ลบ session และ audit; set-password เปลี่ยน hash + ลบ session + audit `users.set_password` โดยไม่มีรหัสผ่านใน audit/print (test `test_set_password_changes_hash_revokes_sessions_and_never_audits_password`) รหัสผ่านอ่านด้วย `getpass` (ไม่ echo, ไม่อยู่ใน argv) นโยบายรหัสผ่านใช้ schema เดียวกับ API
- LOW: `set_password` หลังตรวจ: ถ้า login ที่ verify รหัสเก่าสำเร็จแล้วอยู่ระหว่างรอเขียน (ช่วง argon2 หลายสิบ ms) เมื่อ owner สั่ง set-password เสร็จ login นั้นยังสร้าง session ใหม่ได้ เพราะผล `rehash_password` (rowcount) ถูกเมินและกรณี hash เป็น argon2 ปัจจุบันไม่มีการเช็กว่า hash ยังเท่าเดิม หน้าต่างแคบมาก
- LOW: `manage.main` เรียก `Settings.from_env()` นอก try ถ้า `VIMPAC_ALLOWED_ORIGINS`/`VIMPAC_TRUSTED_PROXIES` ผิดรูป CLI จะพ่น traceback (ไม่มี secret) ทำให้เจ้าของเครื่องกู้บัญชีไม่ได้จนกว่าแก้ env
- audit ของ wifi_connect: เขียน `attempt` แล้ว commit ก่อนเรียก host และเขียน `.result` ใน `finally` (test ครอบกรณีล้มเหลว) ไม่มีรหัสผ่าน Wi-Fi ใน audit (target = SSID เท่านั้น) SSID ยังไม่ผ่านการตรวจอักขระควบคุม (L3 เดิม)
- ผู้ใช้ถูกลบ: ล้าง state `loginfail:` ของผู้ใช้นั้นและ session หายตาม CASCADE (มี test)

### (4) migration scrypt -> argon2id
- รูปแบบถูกเลือกจากค่าที่เก็บใน DB ไม่ใช่จาก input ผู้ใช้ จึงไม่มี algorithm confusion: `$argon2...` -> argon2, `scrypt$...` -> scrypt, อย่างอื่นไม่ผ่านเสมอ (test `test_garbage_hashes_never_verify`)
- ไม่มี downgrade: hash ใหม่เป็น argon2id เสมอ และ `needs_rehash` คืน True สำหรับ scrypt หรือ argon2 ที่พารามิเตอร์เก่า; rehash ทำเมื่อ login สำเร็จเท่านั้น (login ล้มเหลวไม่ rehash มี test) และใช้ `UPDATE ... WHERE password_hash = <ค่าเดิม>` กัน race ระหว่าง login ซ้อน
- scrypt เดิมยังจำกัด maxmem 64 MB และ `hmac.compare_digest`
- LOW: timing: ผู้ใช้ที่ยังเป็น scrypt เทียบกับ DUMMY_HASH ที่เป็น argon2 ใช้เวลาต่างกัน จึงแยกผู้ใช้ legacy ออกจาก username ที่ไม่มีได้ในช่วงก่อน migrate ผลกระทบต่ำ (ระบบยังไม่ deploy)
- พารามิเตอร์ argon2 ดู M-D

### (5) การปรับสัญญา openapi (commit 4a259b7 และ 58cdd20)
อ่าน diff ทั้งหมดของ contracts/openapi.yaml เทียบกับโค้ด: ตรงกันในประเด็นที่อ้างดังนี้
- response body ของ login/rename/activate/sensors config/detector/baseline start+stop ตรงกับ response_model หรือ dict ที่คืน
- nullable: `last_update` (DeviceStatus), `FeatureWindow.time`, `AnomalyScore.time`, `MachineOverview.score`/`latest_signal.machine_id`, `consecutive_windows` ตรงกับ `schemas.py`
- ข้อจำกัดการตรวจ: login username 1-64, password 1-256; สร้างผู้ใช้ pattern 3-32 และ password 10-128; machine name 1-64; wifi ssid 1-32 และ password 8-63; `sample_rate_hz` (0,1000]; `features/history` limit 1-5000 (default 500) และ events limit 1-1000 (default 100) ตรงกับ `Query(...)`
- `additionalProperties: false` ตรงกับ `extra="forbid"` ยกเว้น LOW ด้านล่าง
- `/live` ตอบ 403 (ปิดก่อน accept) ตรงกับโค้ด ปิด drift D1 เดิม
- error 403 `forbidden_origin` และ 429 เขียนระดับทั้งเอกสารแล้ว (ปิด D13)
- db-schema.sql ไม่ถูกแก้ และ packaged schema.sql เหมือนกันทุก byte (รันเอง) ส่วน test เทียบไฟล์ยังข้ามเมื่อไม่มี contracts/ (เหมือนเดิม)
- drift ที่ยังเหลือ (ทั้งหมด LOW):
  - `Event.detector` และ `Event.sensitivity` ในสัญญายังเป็น enum ไม่ null แต่โค้ดคืน null ได้ (schemas.py `Event`)
  - `DetectorSettingsRequest` ใช้ `extra="ignore"` (ละเลยทุก field ที่ไม่รู้จัก) ขณะที่สัญญาเขียนว่าละเลยเฉพาะ field readOnly
  - `POST /machines/{id}/activate` มี 409 `baseline_collecting` ใน summary แต่ไม่ได้ระบุใน responses (ผู้ตรวจดูจาก diff ไม่ได้เทียบทั้ง path ทีละบรรทัด)
  - ที่ค้างเดิมและบันทึกว่า TBD: `/overview.stats = {}`, `/raw` ตอบ 501, `state=watch` ยังไม่ถูกสร้าง, `sensor_model` hard-code "MPU6050" (ยังไม่ยืนยันบน Pi), ค่าเริ่มต้น 500 Hz/4 g เป็น placeholder
- เทียบด้วยการอ่าน ไม่ได้เขียนสคริปต์เทียบอัตโนมัติ

### (6) หน้าต่าง complete=0
- ทุก query ที่เกี่ยวข้องมี `complete = 1`: `feature_history`, `scores` (ซึ่ง `latest_score` ใช้ต่อ จึงครอบ overview), `last_update`, `derive_state` (repositories/data.py, repositories/machines.py)
- test `test_incomplete_windows_never_returned_or_scored_as_valid` ครอบ history, scores, state (`no_data`), `last_update` (null) และ overview score ทั้งตอนมีแต่ complete=0 และหลังเพิ่ม complete=1 ผ่านจริง (รันเอง)
- หมายเหตุ: events (`kind='error'` / anomaly) ไม่ผูกกับ complete จึงไม่ถูกกรอง ตามที่ R1b ระบุไว้

### (7) requirements, pyproject, ruff, ขอบเขต
- requirements.txt: pin ช่วง minor ตรงกับเวอร์ชันที่ทดสอบ; มี websockets (ปิด M6: `/live` ใน image ไม่ต้องพึ่ง library ที่บังเอิญติดตั้ง) argon2-cffi เพิ่มโดยคำขอ R1 ที่เขียนว่าอนุมัติแล้ว (ผู้ตรวจไม่เห็นข้อความของผู้ใช้ที่อนุมัติ ต้องให้ผู้ใช้ยืนยัน) ไม่มี hash pinning และไม่ได้ build image บน arm64 (wheel ของ argon2-cffi บน aarch64 ยังไม่ยืนยัน)
- pyproject.toml: ruff เลือก E,F,I,B,UP,S และ ignore ที่ตั้งใจ (S101, B008) กับ per-file ที่เหตุผลชัด; ruff ผ่าน
- ขอบเขต: จาก merge-base มีไฟล์ใน apps/api, contracts/openapi.yaml (backend-api เป็นเจ้าของ), docs/decisions/0005-api-skeleton-choices.md, docs/requests.md เท่านั้น ไม่พบการแก้ app/sensor, app/analysis, tests/fixtures, ml/, apps/web, Makefile, infrastructure/, scripts/, contracts/db-schema.sql, ADR 0004 การเปลี่ยนสัญญาแยก commit ตามกฎ (58cdd20, 4a259b7) ส่วนการแจ้งผู้ใช้ผู้ตรวจยืนยันไม่ได้

## LOW

- L-1 เอกสารขัดกัน: docs/requests.md หัวข้อ R4 ยังเขียนว่า "lockout เป็นรายผู้ใช้ (ไม่ผูก IP) และ audit_log ไม่เก็บ IP" แต่ ADR 0005 และโค้ดใช้ backoff ต่อ (username, IP) แล้ว (ปัจจุบัน audit ก็ไม่เก็บ IP จริง ส่วนแรกเท่านั้นที่ผิด)
- L-2 กระบวนการ: ADR 0005 บันทึกการเปลี่ยน lockout 15 นาที เป็น backoff และไม่ระบุว่าผู้ใช้เป็นผู้ตัดสิน/อนุมัติ CLAUDE.md กำหนดให้ถามผู้ใช้ก่อนแก้เรื่องความปลอดภัย และสัญญา auth (lockout) เปลี่ยนไปด้วย ควรให้ผู้ใช้ยืนยัน
- L-3 `baseline_stop` เรียก `baseline_builder.build()` ภายใน write transaction (apps/api/app/api/routes/machines.py `baseline_stop`) ถือ lock เขียนตลอดเวลาที่ builder ทำงาน writer ของ sensor-signal รอได้สูงสุด `busy_timeout` 5 วินาที ไม่ทราบเวลาที่ builder ใช้จริง (ยังไม่มี implementation) ควรกำหนดเพดานเวลาในสัญญา interface
- L-4 ค่าที่ API เชื่อโดยไม่มีหลักฐานบน Pi: `time_synced` มาจาก env, `CF-Connecting-IP` จากที่ Cloudflare เติมจริง, peer address ผ่าน bridge, `sensor_ok`/`remote_ok` เป็น null implementation ทั้งหมดยังไม่อยู่ใน docs/hardware-checklist.md (checklist ปัจจุบันมีเฉพาะแถว quick tunnel ที่พูดถึง `VIMPAC_ALLOWED_ORIGINS`)
- L-5 base ของ rebase (44901ca) เก่ากว่า tip ของ infra: compose ที่ base ไม่ส่ง `VIMPAC_ALLOWED_ORIGINS` โดยตรง (ไปอยู่ commit 91eec54 บน infra) env_file `.env` ยังส่งค่าให้ได้ ตอน merge ต้องตรวจให้ชื่อตัวแปรตรงกันและลำดับ merge ไม่ทำให้ compose ที่ได้ไม่มี `DEVICE_ID`/origin เลย (จะ fail closed)
- L-6 response 429 และ 403 ที่ middleware สร้างเองไม่มี `Cache-Control: no-store` (main.py `rate_limit_and_headers` คืนก่อนเรียก `call_next`) ผลต่ำ
- L-7 `/live` ไม่ผ่าน rate limit, ไม่มีเพดาน connection ต่อผู้ใช้ (เหมือนรอบก่อน) และ `NullLive` ไม่ส่ง frame จึงไม่มี test ส่ง frame จริง

## การทดสอบ: ผ่านเพราะ mock หรือไม่

- 137 test ใช้ TestClient + SQLite ชั่วคราว + stub ของ sensor/models/builder/wifi และ clock ที่ฉีด ไม่ใช่หลักฐานว่าฮาร์ดแวร์หรือ container ทำงาน: ไม่มี uvicorn จริง, WebSocket ใน image, unix socket จริง, cloudflared, argon2 บน Pi, RAM (ถูกต้องตามขอบเขต แต่ต้องไม่อ้างว่าพร้อม)
- test เรื่อง trusted proxy ใช้ peer ปลอมผ่าน `request.client` จึงพิสูจน์ตรรกะ ไม่ได้พิสูจน์ว่า peer จริงของ container เป็นอย่างที่ README อ้าง
- test ที่ยังขาด (ตรงกับ M-A ถึง M-D): IPv6 prefix, rate limiter ที่มี key จำนวนมาก, เพดานแถว audit ของ login ล้มเหลว, การ hash พร้อมกัน, login ที่ verify เสร็จคร่อมกับ set-password
- ข้อดีที่ตรวจแล้ว: test route ต้อง auth สร้างจาก `app.routes`; test Origin ครอบหลาย method และ `/live` พร้อมยืนยัน "ปิดก่อน accept"; test backoff ใช้ clock ฉีดเข้า จึงทดสอบ schedule ได้จริง
- ไม่พบคำกล่าวอ้างตัวเลข latency/RAM/ผลทดลองที่ไม่มีหลักฐานใน ADR 0005, docs/requests.md หรือคอมเมนต์ในโค้ด (พารามิเตอร์ argon2 เป็นค่าของ library ไม่ใช่ผลวัด)

## ข้อเสนอลำดับการแก้

1. M-A (ratelimit prune) และ M-B (รวม IPv6 เป็น /64): แก้ในไฟล์เดียวกลุ่ม core ของ backend-api เล็กและไม่เปลี่ยนสัญญา
2. M-C (เพดาน audit ของ login ล้มเหลว) และ M-D (จำกัด hash พร้อมกัน + เพิ่มรายการวัดบน Pi ใน hardware-checklist)
3. ให้ผู้ใช้ยืนยัน L-2 (backoff แทน lockout) และอนุมัติ argon2-cffi ตามที่ R1 อ้าง
4. แก้ L-1 และ drift เล็กในสัญญา (Event nullable, DetectorSettings ละเลยฟิลด์) ผ่านขั้นตอน "สัญญาก่อนโค้ด"
5. เมื่อ merge ให้ infra-devops ทำให้ `make test` รัน `pytest` ของ apps/api (R1) แล้วรัน make test จริงอีกครั้ง
