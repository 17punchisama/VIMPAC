# 0005 — ตัวเลือกในโครง API รุ่นแรก

สถานะ: ใช้งาน

## บริบท
ต้องมี `python -m app.main` ที่ทำงานได้ โดยไม่เพิ่ม dependency นอกรายการใน docs/architecture/mvp.md และเรื่อง CSRF ทำตาม ADR 0004 ทางเลือก 1 (ดู docs/requests.md R2)

## การตัดสินใจ
- Hash รหัสผ่านด้วย argon2id (argon2-cffi, อนุมัติแล้ว) รูปแบบ PHC `$argon2id$...`; hash `scrypt$...` จากรุ่นก่อนหน้ายังตรวจได้และถูก rehash เมื่อ login สำเร็จ
- ผู้ใช้แรกสร้างผ่าน CLI `python -m app.manage create-user` (รหัสผ่านจาก prompt) ไม่มีรหัสผ่านเริ่มต้นและไม่มี endpoint สมัครแบบเปิด
- ปิด `/docs`, `/redoc`, `/openapi.json` เพราะทุก endpoint ต้องผ่าน authentication
- Login backoff (แทน lockout 15 นาที): หลังล้มเหลวติดกัน 5 ครั้ง ต่อคู่ (username, client IP ที่ resolve แล้ว) ครั้งถัดไปต้องรอ 1s, 2s, 4s ... สูงสุด 5 นาที; รีเซ็ตเมื่อ login สำเร็จ; ความพยายามระหว่างรอถูกปฏิเสธโดยไม่นับเพิ่ม (ผู้โจมตียืดเวลารอไม่ได้) ตอบ 401 body เดียวกับรหัสผิด (ไม่ใช้ 429, กัน enumerate); 429 มาจาก rate limit ต่อ IP เท่านั้น
- ไม่มี ceiling ต่อ username ข้าม IP: ทุกค่าที่ตั้งได้จะทำให้ผู้โจมตีล็อกเจ้าของได้ จึงพึ่ง backoff ต่อคู่ + rate limit ต่อ IP + รหัสผ่านอย่างน้อย 10 ตัวอักษร (ข้อจำกัด: โจมตีกระจายหลาย IP เดาได้ตาม rate ต่อคู่)
- สถานะ failure เก็บในตาราง `settings` (คีย์ `loginfail:<hash username>:<ip>`) ไม่เปลี่ยน schema และให้ CLI ล้างได้; ข้อมูลเก่าเกิน 1 ชม. ถูกลบโดย retention job; scrypt/argon2 verify ทำนอก write transaction
- ล้มเหลวถูกบันทึก audit รวมเป็นแถวเดียวต่อ (username, IP) ต่อหน้าต่าง 5 นาที (นับใน detail, ไม่มีรหัสผ่าน)
- CLI เจ้าของเครื่อง (รันบน Pi เท่านั้น): `python -m app.manage unlock|revoke-sessions|set-password <username>` ทุกคำสั่งเขียน audit
- Rate limit และ session อยู่ใน memory/SQLite ของ process เดียว (rate limit รีเซ็ตเมื่อรีสตาร์ท)
- Schema ถูกแพ็กเป็น `app/repositories/schema.sql` เพราะ image ไม่มี contracts/; test ตรวจว่าตรงกับ contracts/db-schema.sql
- ส่วนที่ sensor/analysis/model จะเสียบ ใช้ Protocol ใน `app/interfaces.py` พร้อม null implementation
- Wi-Fi: API ส่งเฉพาะ `STATUS` ผ่าน unix socket; scan/connect ตอบ 501 ตามสัญญา MVP

## ผลที่ตามมา
- ผู้ใช้เดิมที่มี hash แบบ scrypt ไม่ต้องรีเซ็ตรหัสผ่าน
