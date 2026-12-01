# 0009 โหมด LAN/hotspot: เข้าเว็บที่ http://vimpac.local โดยไม่ใช้โดเมนและ tunnel

สถานะ: ทำตามคำขอของผู้ใช้ (2026-12-01) ผู้ใช้ควรทบทวนข้อแลกเปลี่ยนด้านความปลอดภัยด้านล่างก่อนใช้จริง

## บริบท
ผู้ใช้ต้องการเสียบปลั๊ก Pi แล้วเข้าเว็บด้วยลิงก์เดียวเสมอ ไม่ว่า Pi จะต่อ Wi-Fi ที่รู้จักหรือปล่อย hotspot เอง และไม่อยากซื้อโดเมน
ระบบเดิมเปิดพอร์ตสู่ LAN (Flask :5000) และมี hotspot `Pi5-Control`

## ทางเลือก
1. Cloudflare Tunnel + โดเมน: ใช้ได้เมื่อมีอินเทอร์เน็ตเท่านั้น ไม่ตอบโจทย์ hotspot ที่ไม่มีเน็ต และต้องซื้อโดเมน
2. IP ตรง: เปลี่ยนตามเครือข่าย จำไม่ได้
3. mDNS `vimpac.local` (avahi) + DNS ของ hotspot ชี้ `vimpac.local` เป็น 10.42.0.1 + พอร์ต 80 (เลือก)

## การตัดสินใจ
- hostname `vimpac`, avahi ประกาศ `vimpac.local` บนเครือข่ายใดก็ตาม; ใน hotspot ใช้ dnsmasq ของ NetworkManager (`address=/vimpac.local/10.42.0.1`)
- hotspot เป็น NetworkManager profile `VIMPAC-Hotspot` (AP, `ipv4.method shared`, 10.42.0.1/24) priority -10 ต่ำกว่า Wi-Fi ที่จำไว้ทุกอัน
- compose override `docker-compose.lan.yml`: publish `80:8000`, `VIMPAC_ALLOWED_ORIGINS` ตรงกับลิงก์เหล่านี้ (exact match ตาม ADR 0004), `VIMPAC_COOKIE_SECURE=false`
- ไม่เปลี่ยนไฟล์ compose หลัก: โหมด tunnel (named/quick) ยังใช้ `127.0.0.1:8000` และ cookie Secure ตามเดิม

## ผลที่ตามมา / ความเสี่ยง (ต้องรับทราบ)
- ใช้ HTTP ธรรมดา: ใครอยู่ใน Wi-Fi หรือ hotspot เดียวกันดักรหัสผ่านและ cookie ได้ ด่านแรกคือรหัส WPA2 ของ hotspot และของ Wi-Fi โรงงาน
  จึงต้องตั้งรหัส hotspot ที่ยาวและไม่แชร์เกินจำเป็น และไม่ควรใช้โหมดนี้ร่วมกับ tunnel บน container เดียวกัน (cookie ไม่มี Secure)
- ยังมี login backoff, rate limit, Origin check และ audit log ครบ (ไม่เปลี่ยน)
- มีบทบาทผู้ใช้แล้ว (`user`, `super_admin`): เก็บข้อมูลฝึก, สแกน/เปลี่ยน Wi-Fi, เปิด-ปิด hotspot และดูรายชื่อ Wi-Fi ที่บันทึกไว้ต้องเป็น super_admin
  ผู้ใช้คนแรกที่สร้างผ่าน `manage.py` เป็น super_admin ผู้ใช้ที่สร้างผ่านเว็บ (`POST /users`) เป็น `user` เสมอ
- ลดความเสี่ยงของ HTTP ได้บางส่วน: `setup-pi.sh` สุ่มรหัส hotspot 16 ตัวให้เมื่อกด Enter (ผู้ใช้ไม่ต้องคิดรหัสเอง)
  ทางแก้จริงคือ HTTPS ในวง LAN (ใบรับรองที่เบราว์เซอร์ไม่เชื่อถือ = ขึ้นคำเตือนทุกครั้ง) ยังไม่ทำ ต้องให้ผู้ใช้ตัดสิน
- Pi 5 ใช้ wlan0 เป็น client หรือ AP ได้ครั้งละอย่าง: ขณะปล่อย hotspot Pi ไม่ได้ต่อเน็ตจาก Wi-Fi
- ถ้า Wi-Fi ที่จำไว้ปรากฏทีหลังตอนบูต Pi อาจค้างที่ hotspot จนกว่าจะรีบูต (พฤติกรรมของ NetworkManager ต้องยืนยันบน Pi จริง)
