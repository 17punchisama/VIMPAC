# Review: branch feat/backend-api-skeleton (backend-api)

วันที่: 2026-11-28 · ผู้ตรวจ: reviewer (อ่านอย่างเดียว) · base 23f8e1f, 3 commits (f7c4924, 722e57e, 395938a)
ตรวจที่ worktree `.claude/worktrees/agent-ad7bee2a6c13cab3f` (diff 27 ไฟล์, +2703/-3)

## สิ่งที่รันเองกับสิ่งที่อ่านอย่างเดียว

รันเอง:
- `python -m pytest -q` ใน apps/api (Python 3.11.9, fastapi 0.133.1, starlette 0.52.1, pydantic 2.12.5, httpx 0.28.1, websockets 12.0, uvicorn 0.25.0): 43 passed. Dependency ครบเพราะติดตั้งไว้ในเครื่องผู้ตรวจ ไม่ได้มาจาก requirements.txt (ดู M6)
- `make check-secrets` ใน worktree: FAIL (ดู H1)
- `make test` ใน worktree: ผ่าน แต่รันแค่ tools/ (6 tests) และพิมพ์ "apps/api tests do not exist yet" คือ Makefile ของ branch นี้ยังไม่รัน test ของ API เลย (Makefile ของ infra-devops อยู่คนละ branch)
- สคริปต์ probe ของผู้ตรวจเอง (นอก repo, ไม่ได้แก้ code) ยืนยันพฤติกรรมในหัวข้อ M1-M3 ด้วย TestClient

อ่านอย่างเดียว (ไม่ได้รัน): scrypt cost ว่าพอบน Pi 5 หรือไม่, พฤติกรรมจริงของ uvicorn/websockets ใน image, unix socket จริง, cloudflared จริง, Dockerfile build

ไม่ได้ทดสอบกับฮาร์ดแวร์/Pi/tunnel จริงเลย ผลทั้งหมดมาจาก TestClient + SQLite ชั่วคราว

## Verdict

มี HIGH 1 ข้อ (H1: check-secrets ไม่ผ่าน ซึ่งเป็นเงื่อนไข "เสร็จ" ใน CLAUDE.md) ไม่มี HIGH ด้านช่องโหว่ในโค้ด auth แต่มี MEDIUM หลายข้อที่ต้องตัดสินก่อนเปิดผ่าน tunnel
H1 แก้ได้ง่ายโดยไม่ต้องเปลี่ยน logic: ตัวอย่างทดสอบสองจุดถูก scanner จับเป็น secret
สรุป: ห้าม merge จนกว่า H1 แก้ และ M1-M3 (ที่ผูกกับ ADR 0004 / tunnel) ต้องถูกตัดสินก่อนเปิดใช้งานผ่านอินเทอร์เน็ต

## HIGH

### H1. make check-secrets ไม่ผ่านบน branch
- ไฟล์: apps/api/tests/test_auth.py:121 และ apps/api/tests/test_endpoints.py:251
- ทำซ้ำ: `cd <worktree> && make check-secrets` -> exit 1 ทั้งสองบรรทัดเป็นตัวแปร `secret = "<ข้อความทดสอบ>"` ที่ตั้งใจให้เป็นรหัสผ่านปลอมเพื่อตรวจว่าไม่รั่วใน response
- เป็น false positive ในเชิงเนื้อหา (ไม่มี secret จริง) แต่ CLAUDE.md กำหนดว่า "เสร็จ" ต้องผ่าน make check-secrets
- ข้อเสนอ (ให้ backend-api ทำ): เปลี่ยนชื่อตัวแปรและสร้างค่าด้วยการต่อสตริงใน runtime ไม่ใช่ literal ที่ตรง pattern หรือขอ allowlist ผ่าน docs/requests.md ถึง infra-devops (อย่าแก้ scanner เอง)
- หมายเหตุ: scanner ใน worktree เป็นรุ่นฐาน (ก่อน commit hardening ล่าสุดบน feat/infra-review-fixes) ควรรันซ้ำหลัง rebase

## MEDIUM

### M1. ADR 0004 ยังไม่ตัดสิน: สิ่งที่เปิดอยู่ตอนนี้ (ยืนยันด้วย probe)
สิ่งที่โค้ดมีจริง: cookie `vimpac_session` = HttpOnly, SameSite=Strict, Path=/, Max-Age 8 ชม., Secure ปิดโดยค่าเริ่มต้น (เปิดด้วย env VIMPAC_COOKIE_SECURE) อยู่ที่ apps/api/app/api/routes/auth.py (set_cookie) และ core/config.py
สิ่งที่ยังไม่มี และผลที่เกิด:
1. ไม่มีการตรวจ Origin/Host ทั้ง POST/PUT/PATCH/DELETE และ WebSocket: probe พบ `/live` รับ upgrade ที่มี Origin ภายนอกถ้ามี cookie (device/deps.py:ws_user ไม่ดู Origin)
2. SameSite=Strict ไม่กันข้าม subdomain: อุปกรณ์แต่ละตัวเป็น `<name>.vimpac.site` ซึ่งเป็น "same-site" เดียวกัน หน้าเว็บของอุปกรณ์อื่นหรือ subdomain ใดๆ ใต้ vimpac.site ยิง request พร้อม cookie มาที่เครื่องนี้ได้ (cookie เป็น host-only ไม่ถูกแชร์ แต่ถูกส่งไปเมื่อ request ถูกยิงไปที่ host นั้น) ผู้ใช้ที่ login ที่เครื่อง A แล้วเปิดหน้าอันตรายบน subdomain B จึงถูกสั่งงาน เช่น /users, /machines/{id}/activate, /baseline/start ได้ ข้อนี้ทำให้ "Strict ก็พอ" ที่ ADR/ผู้พัฒนาสันนิษฐานไม่จริงสำหรับโดเมนแบบนี้
3. ไม่มี CSRF token
4. Secure ปิดเป็นค่าเริ่มต้น: ถ้าลืมตั้ง env บน production cookie จะถูกส่งผ่าน HTTP ได้ (ทางเข้า LAN เป็น HTTP ตาม config.py) ควร fail-safe: เปิด Secure เมื่อ DEVICE_ID ถูกตั้ง หรืออย่างน้อยใส่ใน provisioning checklist
5. การป้องกัน JSON CSRF ขึ้นกับเวอร์ชัน: probe บน fastapi 0.133.1 ปฏิเสธ text/plain (422) แต่ requirements.txt ระบุ `fastapi>=0.110,<1` เวอร์ชันเก่าจะรับ body JSON โดยไม่ตรวจ content-type ทำให้เป็น "simple request" ข้าม site ได้ ควร pin ขั้นต่ำให้ตรงกับที่ทดสอบ
ข้อเสนอ: ตัวเลือก 1 ใน ADR 0004 (ตรวจ Origin/Host ทุก method ที่เปลี่ยนสถานะและ WebSocket) แก้ M1.1-2 ได้เกือบหมดโดยไม่เพิ่ม dependency ต้องถามผู้ใช้ตาม CLAUDE.md
ข้อนี้ไม่ถูกจัดเป็น HIGH เฉพาะเพราะผู้ใช้เลือก "ตัดสินทีหลัง" ไว้เป็นลายลักษณ์อักษรใน ADR 0004 และยังไม่ได้เปิดผ่าน tunnel แต่ต้องปิดก่อนเปิดใช้จริง

### M2. rate limit รายเครื่อง/รายผู้ใช้ ใช้ได้ไม่เต็มที่หลัง tunnel และเปิดช่อง DoS
- ไฟล์: apps/api/app/api/deps.py:client_ip, apps/api/app/main.py (middleware ใช้ `request.client.host` ซ้ำอีกชุด ไม่เรียก client_ip)
- ใน infrastructure/docker-compose.yml cloudflared เป็น container แยก (ไม่ใช่ host network) request จากอินเทอร์เน็ตทั้งหมดจึงมี client.host เป็นที่อยู่ของ cloudflared ตัวเดียว คีย์ rate limit คือคีย์เดียวทั้งโลก
  - ผู้โจมตีส่ง login 10 ครั้ง/5 นาที ก็ทำให้ผู้ใช้จริง login ไม่ได้ (429) และ API 240 req/นาทีทั้งระบบถูกใช้หมดได้ ทำให้ dashboard ใช้ไม่ได้ (availability)
  - ข้อดีที่เป็นผลข้างเคียง: อัตรา brute force รวมถูกจำกัดต่ำมาก
- X-Forwarded-For: ไม่ถูกเชื่อ (ยืนยัน probe: ส่ง XFF ต่างกัน 4 ครั้ง ถูก 429 ที่ครั้งที่ 3 เท่าเดิม) จึง bypass ด้วย header ปลอมไม่ได้ แต่ uvicorn.run ใช้ค่าเริ่มต้น proxy_headers=True ที่เชื่อ XFF จาก 127.0.0.1 เท่านั้น ถ้า infra ตั้ง FORWARDED_ALLOW_IPS เป็น * ภายหลัง จะเปลี่ยนพฤติกรรมเป็นปลอมได้ ควรเขียนไว้ใน ADR
- R3 ที่ agent ถามเรื่อง CF-Connecting-IP ยังไม่มีคำตอบ: ผู้ตรวจแนะนำเชื่อ header เฉพาะเมื่อ peer เป็น cloudflared (ตรวจ IP ของ peer) ไม่ใช่เชื่อทุกคำขอ
- ไม่มี test เรื่อง XFF หรือหลายคีย์ test_login_rate_limit_per_ip ทดสอบ client เดียว

### M3. Lockout รายบัญชีใช้ล็อกผู้ใช้จริงได้โดยไม่ต้อง login
- ไฟล์: apps/api/app/api/routes/auth.py:login, apps/api/app/repositories/users.py:record_failure
- ทำซ้ำ (probe): ส่ง login ผิด 5 ครั้งไปที่ username ที่มีอยู่ แล้ว login ด้วยรหัสถูกได้ 401 เป็นเวลา 900 วินาที ผู้โจมตีรู้ username (หรือเดา เช่น admin) ก็ล็อกเจ้าของได้ซ้ำๆ โดยใช้โควตา 5 ครั้งต่อ 15 นาที (ภายใต้ rate limit ที่ใช้ร่วมกัน M2 ยิ่งง่าย)
- เป็น trade-off ที่ตั้งใจ (ตอบ 401 เหมือนรหัสผิด กัน enumerate) และสัญญาระบุ lockout ไว้ แต่ควรบันทึกเป็นความเสี่ยงที่ยอมรับ และไม่มีทางกู้คืนนอก CLI (ไม่มี `manage` สำหรับ unlock/reset password) ผู้ใช้คนสุดท้ายที่ถูกล็อกต้องรอหมดเวลา
- ผลต่อ session ที่มีอยู่: lockout ไม่ยกเลิก session เดิม และไม่มี endpoint เปลี่ยนรหัสผ่าน/revoke session ทำให้ session ที่ถูกขโมยใช้ได้จนครบ 8 ชม.

### M4. Audit log ไม่ครบสำหรับเหตุการณ์ด้านความปลอดภัยและคำสั่งที่ไม่สำเร็จ
ตรวจแล้วมี audit ใน: users.create/delete, machines.create/rename/delete/activate, baseline.start/stop/cancel, sensors.config_update, detector.update, events.mark_false_alarm, network.wifi_connect, auth.login, auth.lockout (ทุกตัวอยู่ใน transaction เดียวกับการเปลี่ยนแปลง ดี)
ช่องว่าง:
- login ล้มเหลว (ยกเว้นครั้งที่ทำให้ lockout) ไม่ถูกบันทึก และ login ที่ไม่มี username ในระบบไม่ถูกบันทึก ตัวบ่งชี้การโจมตีจึงไม่เห็น
- auth.logout ไม่ถูกบันทึก (ยอมรับได้)
- `network.wifi_connect` เขียน audit เฉพาะหลัง connect สำเร็จ (apps/api/app/api/routes/device.py ~บรรทัด 154-163) ความพยายามที่ล้มเหลวหรือโดน 501 ไม่มีร่องรอย ตอนนี้ MVP ตอบ 501 เสมอ จึงยังไม่มีผล แต่เมื่อเปิด stage 3 ต้องเขียน audit ก่อนเรียก host
- ไม่มี audit ของการปฏิเสธ 401/403 บน endpoint ที่มีผลต่อเครื่อง (สัญญาไม่ได้บังคับ)
- audit.at ใช้เวลาระบบ + flag time_synced ซึ่งสอดคล้อง CLAUDE.md แต่ time_synced มาจาก env VIMPAC_TIME_SYNCED (ค่าเริ่มต้น false) ไม่ใช่การวัดจริง หลักฐานว่า "sync" จึงเป็นการประกาศของผู้ติดตั้งเท่านั้น
- ตรวจ audit/log ว่าไม่มีรหัสผ่านหรือ token: audit.write รับแค่ id/ชื่อ/enum; detail ของ sensors/detector เป็น JSON ของค่าตัวเลข/enum; ไม่พบรหัสผ่านใน audit, access_log ปิด (uvicorn access_log=False), error handler log เฉพาะชื่อ type; validation error ส่งกลับเฉพาะชื่อ field ไม่ echo ค่า (test ยืนยัน) ผ่าน

### M5. ความสอดคล้องกับ contracts/openapi.yaml และ db-schema.sql
contracts/ ไม่ถูกแก้ใน branch นี้ (diff ว่าง) และ app/repositories/schema.sql เท่ากับ contracts/db-schema.sql ทุก byte (ผู้ตรวจรัน diff เอง: SAME) test_packaged_schema_matches_contract จะ skip ถ้าไม่มี contracts/ ซึ่งเป็นกรณีใน image จริง จึงเป็นการป้องกันเฉพาะตอนพัฒนา

Drift ที่พบ (เรียงตามความรุนแรง):
| # | ความต่าง | สัญญา | โค้ด | ระดับ |
|---|---|---|---|---|
| D1 | `/live` ไม่ผ่าน auth | 401 ตอน upgrade | ปิด WebSocket ก่อน accept (code 1008) client เห็น HTTP 403 (device.py live_ws) | medium: frontend ที่รอ 401 จะจัดการผิด ต้องแก้สัญญาเป็น 403 หรือแก้โค้ด |
| D2 | Schema ขัดกับสัญญาที่ non-null | FeatureWindow.time, AnomalyScore.time เป็น string | ส่ง null ได้เมื่อ wall_time เป็น NULL (schemas.py ไฟล์ระบุ NOTE เอง) | medium: ต้องตัดสินว่าสัญญาต้อง nullable หรือ reader ต้องไม่เขียน NULL (ขอ sensor-signal แล้วใน requests.md) |
| D3 | `DeviceStatus.last_update` | string date-time ไม่ null | null เมื่อไม่มีข้อมูล | low-medium (สัญญาควรเป็น nullable) |
| D4 | `Event.detector/sensitivity` | enum ไม่ null | nullable (คอลัมน์ในสคีมาเป็น nullable) | low |
| D5 | Request schema ปฏิเสธ field ส่วนเกิน (`extra=forbid`) | สัญญาไม่ได้ห้าม | 422 | low: เข้มกว่าสัญญา frontend ต้องส่งเฉพาะ field ที่กำหนด |
| D6 | `/anomaly/events/{id}/raw` | 200 text/csv | 501 เสมอเมื่อมี raw | low (ระบุในโค้ดว่า format TBD; สัญญาก็ Columns TBD) |
| D7 | `/overview.stats` | 4 ค่า | `{}` | low (TBD ใน features.md) และ `score` อาจเป็น null ซึ่งสัญญาไม่ระบุ |
| D8 | `LatestSignal` | ไม่มี machine_id ใน schema | ส่ง machine_id เพิ่ม (คำอธิบายสัญญาบอกว่ามีใน payload) | low: สัญญาต้องเติม field |
| D9 | `state=watch` | enum มี | ไม่เคยถูกสร้าง (derive_state) | low: ระบุไว้ใน R3; ฟีเจอร์ด้านสถานะขาด |
| D10 | `sensor_model` | TBD ยืนยันบน Pi | hard-code "MPU6050" | low: ขัด CLAUDE.md ข้อ "ห้ามเดา" เล็กน้อย ควรมาจากการตรวจพบจริงหรือบรรทัดใน hardware-checklist |
| D11 | ค่าเริ่มต้น sample rate 500 Hz / range 4 g | TBD | placeholder ใน config.py | low: ไม่เป็นความจริงบน Pi จนกว่าจะยืนยัน ตรวจว่าระบุใน docs/hardware-checklist.md หรือไม่ |
| D12 | `password_hash` | คอมเมนต์สคีมา "argon2/bcrypt" | ใช้ scrypt (stdlib) | medium: ตรงกับกฎ auth ของโครงการที่ระบุ argon2/bcrypt แต่เลี่ยงโดยบันทึกใน ADR 0005 + R1 รอผู้ใช้อนุมัติ scrypt เป็นตัวเลือกที่ยอมรับได้ทางเทคนิค (ดู L2) |
| D13 | rate limit 429 | สัญญาระบุ 429 เฉพาะ login ทั้งที่บอกว่าทุก endpoint มี rate limit | ทุก endpoint ตอบ 429 | low: เอกสารสัญญาไม่ครบ |
| D14 | Error body ของ 404/405/422/500 | `{code,message}` | ตรงกัน (ยืนยันจากโค้ด error handler) | ไม่มี drift |

เส้นทางครบหรือไม่: ผู้ตรวจเทียบ operation ในสัญญา (36 รายการ รวม /live) กับ router ของโค้ด (35 HTTP method ที่นับจาก app.routes จริง + WebSocket /live) แล้ว ไม่พบเส้นทางที่ขาดหรือเกินสำหรับ HTTP; `/docs`, `/redoc`, `/openapi.json` ถูกปิด (ตรงกับ "ทุก endpoint ต้อง auth") ผู้ตรวจไม่ได้เขียนสคริปต์เทียบอัตโนมัติ เป็นการเทียบด้วยการอ่าน

### M6. Dependency และ requirements.txt ไม่พอสำหรับ image จริง
- apps/api/requirements.txt มีแค่ fastapi, uvicorn, pydantic (เป็นไปตามกฎ ไม่เพิ่ม dependency โดยไม่ถาม) แต่ผลคือ:
  - `/live` ใน image จริงอาจใช้ไม่ได้ถ้าไม่มี library WebSocket (uvicorn ไม่มี `[standard]`) ผู้ตรวจทดสอบบนเครื่องที่ติดตั้ง websockets อยู่แล้ว (12.0) จึง **test ผ่านโดยไม่ได้เป็นหลักฐานว่า image จริงรับ WebSocket ได้** agent ระบุไว้เองใน R1
  - pytest และ httpx ไม่อยู่ในไฟล์ใดๆ จึงรันเทสต์จากสภาพแวดล้อมสะอาดไม่ได้
  - ช่วงเวอร์ชันกว้าง (`fastapi>=0.110`) ไม่ตรงกับเวอร์ชันที่ทดสอบ (0.133.1) และกระทบ M1.5
- ข้อเสนอ: pin ช่วงเวอร์ชันที่ทดสอบจริง และขออนุมัติ websockets/pytest/httpx ตาม R1

## LOW

### L1. Timing / enumeration
- ใช้ `DUMMY_HASH` สำหรับ username ที่ไม่มีและบัญชีที่ล็อกแล้ว จึงมี scrypt หนึ่งครั้งทุกกรณี ดี แต่ในกรณีบัญชีมีจริงและรหัสผิด มีการเขียน DB (UPDATE failed_logins) เพิ่ม ทำให้เวลาตอบต่างกันเล็กน้อยกับ username ที่ไม่มี (ไม่ได้วัด ผู้ตรวจอ่านเท่านั้น) ผลกระทบต่ำเพราะรวม rate limit
- login ใช้ `BEGIN IMMEDIATE` ครอบ scrypt ทั้งหมด: scrypt ใช้ CPU ราว 50-100 ms (ไม่ได้วัดบน Pi) ระหว่างล็อก DB เขียน ทำให้ login ที่ถูกยิงถี่บล็อกการเขียนของ reader ที่จะมาเขียน feature_windows (busy_timeout 5 s) ควรย้ายการ verify ออกนอก transaction
- POST /users: ตรวจชื่อซ้ำจาก IntegrityError 409 และ username ที่ผ่านการตรวจแล้วเท่านั้น; ผู้ใช้ที่ login แล้วแยกแยะ username ได้อยู่แล้ว (ไม่ใช่ปัญหา)
- 401 ของ login แยกจาก 429 ตามสัญญา; ข้อความ 401 เหมือนกันทั้งรหัสผิด/ไม่มีบัญชี/ล็อก (test ยืนยันสองกรณีแรก ไม่ได้ทดสอบกรณีล็อกแบบเทียบ body)

### L2. scrypt และ session
- พารามิเตอร์ N=2^14, r=8, p=1, dklen 32, salt 16 byte สุ่ม, ใช้ `hmac.compare_digest` และ maxmem 64 MB: ตรงกับค่าแนะนำขั้นต่ำของ OWASP สำหรับ scrypt (ต่ำกว่า N=2^17 ที่แนะนำสำหรับ r=8 แต่ยอมรับได้บนอุปกรณ์เล็ก ต้องวัดเวลา/ RAM บน Pi จริง ไม่มีใน docs/hardware-checklist.md ที่ผู้ตรวจเห็น: ควรเพิ่ม)
- verify_password รับ n/r/p จากค่าที่เก็บใน DB (ถ้า DB ถูกแก้ ค่า n ใหญ่ทำให้ scrypt ใช้หน่วยความจำมากขึ้น แต่ maxmem 64 MB กันไว้ จึงโยน ValueError -> False) ปลอดภัย
- session id สุ่ม 32 byte (token_urlsafe), เก็บเฉพาะ SHA-256 ใน DB, ไม่ต่ออายุ/หมุนเมื่อ login ซ้ำ (session fixation ไม่ใช่ปัญหาเพราะ id ออกใหม่ทุกครั้งที่ login), ไม่มีเพดานจำนวน session ต่อผู้ใช้ (ผู้โจมตีที่ login สำเร็จเท่านั้นที่สร้างได้), session ถูกลบตอนผู้ใช้ถูกลบ (ON DELETE CASCADE และ PRAGMA foreign_keys เปิดทุก connection)
- เวลาหมดอายุของ session และ lockout ใช้เวลาระบบ: Pi ไม่มี RTC ถ้านาฬิกากระโดด (NTP sync หลัง boot) session หมดอายุ/ยืดได้ผิดปกติ ยอมรับได้แต่ควรบันทึก

### L3. Unix-socket Wi-Fi client
- apps/api/app/interfaces.py:UnixSocketWifi ส่งได้เฉพาะสตริงคงที่ `"STATUS"` ไม่มีโค้ดส่ง SCAN/CONNECT (scan/connect โยน WifiNotImplemented ก่อนแตะ socket) ไม่มี string ใดประกอบจาก input ผู้ใช้ อ่านตอบกลับจำกัด 64 KB timeout 3 วินาที ข้อผิดพลาดแปลงเป็น WifiUnavailable โดยไม่ส่งรายละเอียดออก ผ่านข้อกำหนด "ห้ามให้ API รัน shell command"
- ข้อสังเกต: เมื่อ stage 3 เปิดใช้ ต้องส่งแบบ tab-separated ตามที่ handler script กำหนด ไม่ใช่ `ssid`/`password` ที่มี `\t` หรือ `\n` (ตอนนี้ WifiConnectRequest ไม่ห้ามอักขระควบคุม ใน ssid/password: schemas.py WifiConnectRequest ควรเพิ่ม validator ก่อนเปิดใช้) ปัจจุบันปลอดภัยเพราะไม่ถูกส่ง
- test ไม่ได้ทดสอบ client กับ socket จริงหรือ fake server (ทดสอบเฉพาะกรณี path ไม่มี) ความเข้ากันกับ vimpac-wifi-handler.sh (รูปแบบ `OK` ตามด้วยบรรทัด `KEY:VALUE`) อ่านแล้วดูตรงกัน แต่ไม่มีหลักฐานการทำงาน และ handler เองระบุ "UNTESTED on a real Pi"
- `/network/status` กลืน WifiUnavailable แล้วรายงาน "ไม่ได้เชื่อมต่อ" แทนการแจ้งว่าไม่ทราบสถานะ ทำให้ UI ปลอม "ออฟไลน์" ได้เมื่อ host service ล่ม

### L4. อื่นๆ
- WebSocket `/live` ไม่ผ่าน rate-limit middleware (`@app.middleware("http")` ไม่ครอบ WebSocket) และไม่มีเพดานจำนวนการเชื่อมต่อต่อผู้ใช้ ผู้ที่มี session ไล่เปิดได้ไม่จำกัด; การปฏิเสธ unauthenticated ทำ DB read ต่อครั้ง
- `NullLive.subscribe` ไม่ส่งอะไรและ `pump` ถูกทดสอบเฉพาะที่ยอมรับ upgrade: ไม่มี test ส่ง frame จริง
- `GET /machines/{id}/features/history` ใช้ `limit` สูงสุด 5000 และ `scores` มี limit ภายใน 5000 แต่ endpoint ไม่ให้ client กำหนด ไม่ใช่ปัญหา
- SQL: ทุก query ใช้ placeholder; ส่วนที่ต่อสตริง (`_range_clause`, `_EVENT_SELECT`) ต่อเฉพาะชื่อคอลัมน์ที่เป็นค่าคงที่ในโค้ด ไม่พบ SQL injection; `PRAGMA busy_timeout = {int(...)}` แปลงเป็น int แล้ว
- Error leakage: handler ครอบ ApiError/validation/HTTPException/Exception; /health คืน `{"status":"error"}` เมื่อ DB พัง โดยไม่ลายละเอียด ผ่าน
- เพิ่ม security header ได้ `Cache-Control: no-store`, `X-Content-Type-Options: nosniff` แต่ไม่มี `X-Frame-Options`/CSP (frontend อาจกำหนดเอง)
- `iso_or_none` ใน schemas.py ไม่ถูกใช้ (dead code) และ `TimeRange` ไม่ถูกใช้ (ตรวจด้วยการอ่าน ไม่ได้รัน linter)
- `device_status.sensor_ok` และ `remote_ok` เป็นค่า null-implementation (false) จนกว่าจะเสียบ implementation จริง: `remote_connected` ไม่มี probe ใดๆ

## การทดสอบ: ทำสิ่งที่อ้างหรือไม่

- test_every_http_route_requires_auth_except_login_and_health: **รายการ route สร้างจาก `app.routes` ไม่ใช่เขียนมือ** จึงจับ route ใหม่ที่ลืมใส่ auth ได้ (ดีมาก) ข้อจำกัด: ข้ามเส้นทางที่ไม่ใช่ APIRoute (WebSocket แยกทดสอบใน test_websocket_requires_session) PUBLIC เป็นรายการเขียนมือ 2 รายการซึ่งถูกต้อง และมีเพดาน `checked >= 25` (ผู้ตรวจนับได้ 35 method ในแอปจริง รวมสองรายการ public จึงตรวจจริง 33)
- test_websocket_requires_session ยืนยัน WebSocketDisconnect เท่านั้น ไม่ยืนยัน code หรือ status ซึ่งซ่อน drift D1
- ทุกเทสต์ใช้ TestClient + SQLite ชั่วคราว + null/สตั๊บของ sensor, models, builder, wifi: **ไม่มีหลักฐานเรื่องฮาร์ดแวร์ Pi, I2C, unix socket จริง, cloudflared, uvicorn ใน container, WebSocket ใน image จริง, เวลา scrypt บน Pi, RAM** ซึ่งถูกต้องตามขอบเขต (ห้ามเดา) แต่รายงานของ agent ต้องไม่อ้างความพร้อมของส่วนเหล่านี้ ผู้ตรวจไม่พบคำอ้าง latency/RAM/ผลทดลองที่ไม่มีหลักฐานในไฟล์ที่ตรวจ (ADR 0005 และ requests.md ไม่มีตัวเลข)
- ช่องว่างของ test: ไม่มี test สำหรับ lockout หมดอายุแล้ว login ได้, lockout ของ user ไม่มีอยู่, ความต่างของ body ระหว่างกรณีล็อกกับรหัสผิด, XFF, ลำดับ Origin/CSRF (เพราะยังไม่ตัดสิน), ผลของ session ที่ยังอยู่หลัง lockout, ผู้ใช้ถูกลบแล้ว session ถูกยกเลิก, login ซ้ำพร้อมกัน, `retention_loop`, client Wi-Fi กับ fake socket, ค่า `Retry-After`
- test_packaged_schema_matches_contract: skip ใน image ที่ไม่มี contracts/ (ดู M5)
- Makefile ของ branch นี้ไม่รัน test ของ API (`make test` พิมพ์ว่ายังไม่มี) จึงไม่มีการรันอัตโนมัติจนกว่าจะ merge กับ Makefile ของ infra-devops ตัวเลข "43 passed" มาจาก pytest ตรงที่ผู้ตรวจรันเอง

## ขอบเขต (agent แก้ไฟล์นอกโฟลเดอร์ตัวเองหรือไม่)

diff 27 ไฟล์ทั้งหมดอยู่ใน apps/api (ยกเว้น app/sensor, app/analysis, tests/fixtures ซึ่งไม่ถูกแตะ) กับ docs/decisions/0005-api-skeleton-choices.md และ docs/requests.md (ไฟล์ใหม่ทั้งไฟล์): ทั้งสองไฟล์เป็นช่องทางที่ CLAUDE.md อนุญาตให้ agent เขียน ไม่แตะ contracts/, Makefile, Dockerfile, infrastructure/, scripts/, apps/web, ml/ ไม่พบการละเมิดขอบเขต
หมายเหตุ: requests.md ขอให้ผู้ใช้อนุมัติ dependency และขอให้ infra-devops/sensor-signal/ml-anomaly ทำงาน ซึ่งทำตามกระบวนการ ไม่มีการแก้ไฟล์ของคนอื่นเอง

## ข้อกำหนดโครงการอื่นที่ตรวจแล้วผ่าน
- ไม่มี Cloudflare API token/tunnel token หรือรหัสผ่านเริ่มต้นในโค้ด: ผู้ใช้แรกสร้างผ่าน CLI ด้วย prompt (`manage.py`) ไม่มี endpoint สมัครเปิด
- ไม่มี privileged/mount/docker socket ใน diff ที่ตรวจ; ไม่มีการเรียก subprocess/os.system/shell ใน app/ (ผู้ตรวจ grep ด้วยการอ่าน; ไม่ได้รัน bandit)
- API ฟังที่ 0.0.0.0 ใน container (compose publish เฉพาะ 127.0.0.1:8000) ตรงที่เอกสารระบุ
- `Cache-Control: no-store` ครอบทุก response ผ่าน middleware (ยกเว้น 429 จากตัว middleware เอง)
- ผู้ใช้ทุกคนมีสิทธิ์เท่ากัน (ไม่มี role) ผู้ใช้ที่ login แล้วสร้าง/ลบผู้ใช้อื่นได้ ตรงตามสัญญา MVP แต่ session ที่ถูกขโมยจึงสร้างบัญชี backdoor ได้ (บันทึกใน audit แล้ว)

## ข้อเสนอลำดับการแก้
1. H1: แก้ตัวอย่างทดสอบสองจุดหรือขอ allowlist ผ่าน requests.md แล้วรัน make check-secrets ใหม่
2. ตัดสิน ADR 0004 ก่อนเปิดผ่าน tunnel (M1), เพิ่ม pin ของ fastapi และ websockets (M6)
3. ตัดสินวิธีหา IP ของ client หลัง tunnel (M2) และบันทึกความเสี่ยง lockout DoS (M3)
4. แก้สัญญา/โค้ดที่ drift D1-D4 ผ่านขั้นตอน "สัญญาก่อนโค้ด" แยก commit และแจ้งผู้ใช้
5. เพิ่ม audit login ล้มเหลว (M4) และย้าย scrypt verify ออกจาก transaction (L1)
