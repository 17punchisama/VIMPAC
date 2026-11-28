# 0005 — ตัวเลือกในโครง API รุ่นแรก

สถานะ: ใช้งาน

## บริบท
ต้องมี `python -m app.main` ที่ทำงานได้ โดยไม่เพิ่ม dependency นอกรายการใน docs/architecture/mvp.md และเรื่อง CSRF ทำตาม ADR 0004 ทางเลือก 1 (ดู docs/requests.md R2)

## การตัดสินใจ
- Hash รหัสผ่านด้วย argon2id (argon2-cffi, อนุมัติแล้ว) รูปแบบ PHC `$argon2id$...`; hash `scrypt$...` จากรุ่นก่อนหน้ายังตรวจได้และถูก rehash เมื่อ login สำเร็จ
- ผู้ใช้แรกสร้างผ่าน CLI `python -m app.manage create-user` (รหัสผ่านจาก prompt) ไม่มีรหัสผ่านเริ่มต้นและไม่มี endpoint สมัครแบบเปิด
- ปิด `/docs`, `/redoc`, `/openapi.json` เพราะทุก endpoint ต้องผ่าน authentication
- การยืนยันจากผู้ใช้: ผู้ใช้อนุมัติให้แทน lockout ด้วย exponential backoff เมื่อ 2026-11-28 (ตัดสินใจใน session นี้) พร้อมกับ: ไม่ใช้ 429 สำหรับ lockout/backoff (ตอบ 401 เหมือนรหัสผิด) และมี CLI เจ้าของเครื่อง `unlock` / `revoke-sessions` / `set-password`
- Login backoff (แทน lockout 15 นาที): หลังล้มเหลวติดกัน 5 ครั้ง ต่อคู่ (username, client IP ที่ resolve แล้ว) ครั้งถัดไปต้องรอ 1s, 2s, 4s ... สูงสุด 5 นาที; รีเซ็ตเมื่อ login สำเร็จ; ความพยายามระหว่างรอถูกปฏิเสธโดยไม่นับเพิ่ม (ผู้โจมตียืดเวลารอไม่ได้) ตอบ 401 body เดียวกับรหัสผิด (ไม่ใช้ 429, กัน enumerate); 429 มาจาก rate limit ต่อ IP เท่านั้น
- ไม่มี ceiling ต่อ username ข้าม IP: ทุกค่าที่ตั้งได้จะทำให้ผู้โจมตีล็อกเจ้าของได้ จึงพึ่ง backoff ต่อคู่ + rate limit ต่อ IP + รหัสผ่านอย่างน้อย 10 ตัวอักษร (ข้อจำกัด: โจมตีกระจายหลาย IP เดาได้ตาม rate ต่อคู่)
- สถานะ failure เก็บในตาราง `settings` (คีย์ `loginfail:<hash username>:<ip>`) ไม่เปลี่ยน schema และให้ CLI ล้างได้; ข้อมูลเก่าเกิน 1 ชม. ถูกลบโดย retention job; scrypt/argon2 verify ทำนอก write transaction
- ล้มเหลวถูกบันทึก audit รวมเป็นแถวเดียวต่อ (username, IP) ต่อหน้าต่าง 5 นาที (นับใน detail, ไม่มีรหัสผ่าน)
- CLI เจ้าของเครื่อง (รันบน Pi เท่านั้น): `python -m app.manage unlock|revoke-sessions|set-password <username>` ทุกคำสั่งเขียน audit
- Rate limit และ session อยู่ใน memory/SQLite ของ process เดียว (rate limit รีเซ็ตเมื่อรีสตาร์ท)

### การแก้ตามรีวิวรอบ 2 (docs/reviews/2026-11-28-backend-api-review-2.md)
- **M-A rate limiter**: เก็บ key ใน OrderedDict เรียงตามการใช้ล่าสุด, กวาด key หมดอายุจากปลายเก่าตามช่วงเวลา (ไม่เกินทุก 30 วินาที หยุดที่ key แรกที่ยัง live จึงเป็น amortised O(1)), เพดานแข็ง 10,000 key ต่อ limiter (เกินแล้วลบ key ที่ใช้ล่าสุดนานที่สุด) ผลข้างเคียงที่ยอมรับ: ระหว่างถูกยิงด้วย key จำนวนมาก ตัวนับของผู้ใช้จริงอาจถูกลืม (fail-open เฉพาะรายนั้น) ดีกว่าการปฏิเสธ key ใหม่ที่ทำให้ผู้ใช้จริงเข้าไม่ได้ วัดบนเครื่องพัฒนา (Windows ไม่ใช่ Pi): 40,000 key ต่างกันใช้ 0.12 วินาที และเหลือ 10,000 key (เดิม 119 วินาทีที่ 30,000 key ตามรีวิว)
- **M-B IPv6**: key ของ rate limit และ backoff เป็น /64 สำหรับ IPv6 (เช่น `2001:db8:1:2::/64`), IPv4 ต่อที่อยู่, IPv4-mapped IPv6 ถือเป็น IPv4 เพราะผู้ใช้บ้านได้ /64 ทั้งก้อน key ต่อที่อยู่เต็มทำให้ผู้โจมตีรายเดียวมี key ไม่จำกัด ข้อจำกัดที่เหลือ: ผู้โจมตีที่มีหลาย /64 หรือหลาย IPv4 ยังกระจายได้ (พึ่งรหัสผ่านยาว 10+ ตัวอักษร, ต้นทุน argon2 และเพดานการ hash พร้อมกัน)
- **M-C audit_log และ state login ที่โต**: retention job ลบ audit ตามกติกา 3 ข้อ (ค่าตั้งผ่าน env) 1) แถว `auth.login_failed` เก็บล่าสุดไม่เกิน `VIMPAC_AUDIT_LOGIN_FAILED_MAX_ROWS` (10,000) แยกจากแถวอื่น ดังนั้นการยิง login ผิดลบได้เฉพาะแถวประเภทเดียวกันและไม่เบียด audit ของคำสั่งที่มีผลต่อเครื่อง 2) ลบตามอายุเกิน `VIMPAC_AUDIT_RETENTION_DAYS` (365) เฉพาะแถวที่ `time_synced=1` (เวลาที่ไม่ sync อาจผิด) และไม่ลบ 1,000 แถวล่าสุดเสมอ 3) เพดานรวม `VIMPAC_AUDIT_MAX_ROWS` (100,000) เก็บแถวใหม่สุด ค่าเริ่มต้นกว้างตั้งใจ (ขนาดจริงบน Pi ยังไม่ได้วัด) CLAUDE.md ต้องการ audit ของคำสั่งที่มีผลต่อเครื่อง จึงไม่มีการลบแบบเร็วหรือตามประเภทอื่น state `loginfail:` ใน settings: นอกจากลบที่ว่างเกิน 1 ชม. ยังเก็บไม่เกิน `VIMPAC_LOGINFAIL_MAX_KEYS` (5,000) ตัวล่าสุด ข้อจำกัด: การโตระหว่างรอบ retention (ทุก 1 ชม.) ถูกจำกัดด้วย rate limit ต่อ /64 และเพดาน argon2; ผู้โจมตีที่ยิงเกิน 5,000 key ในหนึ่งชั่วโมงอาจล้าง state backoff ของคนอื่นได้ (ยอมรับ)
- **M-D argon2**: พารามิเตอร์ pin ไว้ตรงกับค่าเริ่มต้นของ argon2-cffi 25.x (time_cost 3, memory 64 MiB, parallelism 4) ไม่ลดค่า ยังไม่มีผลวัดบน Pi (รายการใน docs/hardware-checklist.md) การ hash/verify พร้อมกันจำกัดที่ 2 (`VIMPAC_HASH_CONCURRENCY`) จึงใช้หน่วยความจำ argon2 สูงสุดราว 128 MiB (ยังไม่ยืนยันบน Pi); ถ้าคิวเต็มเกิน 3 วินาที (`VIMPAC_HASH_WAIT_SECONDS`) ตอบ 429 `rate_limited` พร้อม Retry-After (ไม่เพิ่ม status code ใหม่, ไม่นับเป็น login ล้มเหลว, body ไม่แยกผู้ใช้จริงกับปลอม) ผลข้างเคียง: ผู้โจมตีที่ทำให้ช่องเต็มทำให้เจ้าของ login ไม่ได้ชั่วคราว ถูกจำกัดโดย rate limit ต่อ /64
- **set-password กับ login ที่กำลังทำงาน**: ใน transaction เขียนของ login ตรวจว่า `password_hash` ที่เก็บอยู่ยังเท่ากับค่าที่ verify ไว้ (hash มี salt ใหม่ทุกครั้งที่เปลี่ยนรหัส จึงทำหน้าที่เป็น epoch) ถ้าไม่ตรงจะไม่สร้าง session (ตอบ 401 ไม่นับเป็นล้มเหลว) เพราะ transaction เขียนเรียงลำดับกัน จึงเป็นอย่างใดอย่างหนึ่ง: login commit ก่อนแล้ว set-password ลบ session หรือ set-password ก่อนแล้ว login ถูกปฏิเสธ ผลข้างเคียงเล็กน้อย: login ซ้อนของผู้ใช้เดียวกันขณะ migrate scrypt เป็น argon2 อาจถูกปฏิเสธหนึ่งครั้ง (ลองใหม่ได้)
- **baseline stop**: ไม่ build ใน write transaction แล้ว (อ่าน, build, แล้ว transaction สั้นที่ตรวจว่า baseline ยัง collecting) ใช้ claim ใน memory กัน stop ซ้อน build ซ้ำ (ตอบ 409 `not_collecting`)
- **DetectorSettings request**: ปฏิเสธ field ที่ไม่รู้จัก (422) ยกเว้น `model_name`/`model_version` ที่ readOnly ซึ่งรับแล้วเมิน ตรงกับข้อความในสัญญาอยู่แล้ว ไม่ต้องแก้สัญญา
- ที่อื่นเล็กน้อย: fallback origin จาก `DEVICE_ID` เป็นตัวพิมพ์เล็ก; `manage.py` อ่าน config ใน try และแสดงข้อความสั้นแทน traceback; 403/429 ที่ middleware สร้างมี `Cache-Control: no-store`
- Schema ถูกแพ็กเป็น `app/repositories/schema.sql` เพราะ image ไม่มี contracts/; test ตรวจว่าตรงกับ contracts/db-schema.sql
- ส่วนที่ sensor/analysis/model จะเสียบ ใช้ Protocol ใน `app/interfaces.py` พร้อม null implementation
- Wi-Fi: API ส่งเฉพาะ `STATUS` ผ่าน unix socket; scan/connect ตอบ 501 ตามสัญญา MVP

## ผลที่ตามมา
- ผู้ใช้เดิมที่มี hash แบบ scrypt ไม่ต้องรีเซ็ตรหัสผ่าน
