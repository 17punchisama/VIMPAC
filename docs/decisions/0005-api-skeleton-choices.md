# 0005 — ตัวเลือกในโครง API รุ่นแรก

สถานะ: ใช้ชั่วคราว (รอผู้ใช้อนุมัติ dependency, ดู docs/requests.md R1)

## บริบท
ต้องมี `python -m app.main` ที่ทำงานได้ โดยไม่เพิ่ม dependency นอกรายการใน docs/architecture/mvp.md และเรื่อง CSRF ทำตาม ADR 0004 ทางเลือก 1 (ดู docs/requests.md R2)

## การตัดสินใจ
- Hash รหัสผ่านด้วย `hashlib.scrypt` (stdlib) แทน argon2/bcrypt จนกว่าจะอนุมัติ library; รูปแบบ `scrypt$n$r$p$salt$hash`
- ผู้ใช้แรกสร้างผ่าน CLI `python -m app.manage create-user` (รหัสผ่านจาก prompt) ไม่มีรหัสผ่านเริ่มต้นและไม่มี endpoint สมัครแบบเปิด
- ปิด `/docs`, `/redoc`, `/openapi.json` เพราะทุก endpoint ต้องผ่าน authentication
- บัญชีที่ถูก lockout ตอบ 401 เหมือนรหัสผิด (กัน enumerate); 429 มาจาก rate limit ต่อ IP เท่านั้น
- Rate limit และ session อยู่ใน memory/SQLite ของ process เดียว (rate limit รีเซ็ตเมื่อรีสตาร์ท)
- Schema ถูกแพ็กเป็น `app/repositories/schema.sql` เพราะ image ไม่มี contracts/; test ตรวจว่าตรงกับ contracts/db-schema.sql
- ส่วนที่ sensor/analysis/model จะเสียบ ใช้ Protocol ใน `app/interfaces.py` พร้อม null implementation
- Wi-Fi: API ส่งเฉพาะ `STATUS` ผ่าน unix socket; scan/connect ตอบ 501 ตามสัญญา MVP

## ผลที่ตามมา
- เปลี่ยน hash เป็น argon2/bcrypt ได้โดยเพิ่มการ verify แบบ prefix และ rehash ตอน login
