# 0008 — API เสิร์ฟ dashboard (static) และข้อยกเว้นเรื่อง authentication

สถานะ: เสนอ (รอผู้ใช้ยืนยันข้อยกเว้นด้านความปลอดภัย)

## บริบท
ต้องการ URL เดียวที่ให้ทั้ง UI และ API ผ่าน tunnel แต่ CLAUDE.md กำหนดว่าทุกหน้าและ endpoint ต้องผ่าน authentication ในขณะที่หน้า login ต้องโหลดได้ก่อนมี session

## การตัดสินใจ
- ไฟล์ build ของเว็บ (`index.html` และ `assets/*` ที่มี hash) อยู่ในโฟลเดอร์ที่ env `VIMPAC_WEB_DIR` ชี้ (ใน image คือ `/app/web`) ถ้าไม่ตั้งค่า หรือโฟลเดอร์ไม่มี `index.html` การเสิร์ฟ static ปิด (API ทำงานปกติ ไม่มี error)
- **ข้อยกเว้นที่ตั้งใจ (ขอให้ผู้ใช้ยืนยัน):** bundle static เป็นสิ่งเดียวที่เข้าถึงได้โดยไม่มี session (นอกจาก `POST /api/v1/auth/login` และ `GET /api/v1/health`) เพราะ bundle ไม่มีข้อมูลและไม่มี secret ทุก endpoint ข้อมูลใต้ `/api/v1` และ `/api/v1/live` ยังต้อง login
- ในโค้ด: route catch-all เดียว (`STATIC_ROUTE_PATH` ใน `app/web_static.py`) ลงทะเบียนเฉพาะเมื่อเปิด static; test `test_every_http_route_requires_auth_except_allowlist` มี allowlist ที่ระบุชัด ถ้ามี route อื่นตอบโดยไม่มี cookie test จะล้ม
- เสิร์ฟเฉพาะไฟล์ปกติภายใน `VIMPAC_WEB_DIR`: ปฏิเสธ `..`, `.`, ไฟล์ขึ้นต้นด้วยจุด, backslash, `:`, NUL, อักขระควบคุม, path สัมบูรณ์; resolve symlink แล้วต้องยังอยู่ในโฟลเดอร์ (ไม่เช่นนั้น 404); ไม่มี directory listing; รับเฉพาะ GET/HEAD (วิธีอื่น 405) ส่วน Origin check ของ ADR 0004 ยังทำงานก่อนเสมอ
- `/api/*` และ `/live*` ไม่ถูกบัง และไม่ fallback เป็น HTML (path API ที่ไม่รู้จักยังตอบ JSON 404 ทุก method)
- SPA fallback: path ที่ไม่ใช่ไฟล์และไม่มีนามสกุล และไม่อยู่ใต้ `assets/` ตอบ `index.html` (dashboard ใช้ hash routing จึงเป็นเพียงชั้นกันพลาด); ไฟล์ที่หายไปตอบ 404
- Header: static มี `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'` (ตรวจกับ bundle ที่ build แล้ว: ไม่มี inline script/style, ไม่มี data:/URL ภายนอก ที่ต้องโหลด) ทุก response มี `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`; API มี CSP `default-src 'none'; frame-ancestors 'none'`
- Cache: `assets/*` เป็น `public, max-age=31536000, immutable`; `index.html` และไฟล์อื่น `no-cache`; API `no-store`
- ไม่เพิ่ม dependency (ใช้ `FileResponse` ของ starlette)

## ข้อจำกัด
- Vite ตั้ง `base: './'` จึงอ้าง asset แบบ relative: หน้าที่ path ลึก (เช่น `/a/b`) ที่ได้ index.html จาก fallback จะโหลด `./assets/...` ผิดที่ ใช้ได้เฉพาะที่ `/` (hash routing) ถ้าจะรองรับ path ลึกให้ frontend เปลี่ยน `base` เป็น `/`
- static ผ่าน rate limit ต่อ IP เดียวกับ API (240 คำขอ/นาที) key เป็น IPv4 ต่อที่อยู่หรือ IPv6 ต่อ /64 และตัว limiter จำกัดจำนวน key (10,000, ลบตัวที่ใช้ล่าสุดนานที่สุด) ดู ADR 0005; ตอบ 429/403 ของ middleware มี `Cache-Control: no-store`
