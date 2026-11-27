# Hardware checklist (ต้องยืนยันบน Pi จริง — ห้ามเดา)

ที่มา: docs/architecture/mvp.md §11 ค่าที่ยังไม่ยืนยันทั้งหมดเป็น TBD

| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| Raspberry Pi OS รุ่นและ version | TBD | [ ] |
| RAM และสื่อบันทึก (SD/SSD) | TBD | [ ] |
| I2C address ของ MPU6050 (`i2cdetect -y 1`) | TBD | [ ] |
| Device path (`/dev/i2c-1`) | TBD (docker-compose ใส่ไว้ชั่วคราว) | [ ] |
| sample rate และ jitter จริงผ่าน FIFO | TBD | [ ] |
| การใช้ RAM/CPU ขณะรัน | TBD | [ ] |
| Wi-Fi จัดการด้วย NetworkManager หรือระบบอื่น | TBD | [ ] |
| ชนิด Wi-Fi ของโรงงาน (WPA2-Personal/Enterprise/captive portal) | TBD | [ ] |
| Cloudflare Tunnel ออกจากเครือข่ายโรงงานได้หรือไม่ | TBD | [ ] |
| วิธีสร้างความผิดปกติจำลองที่ปลอดภัย | TBD | [ ] |
| โดเมน vimpac.site และ API token (เครื่องพัฒนาเท่านั้น) | TBD | [ ] |
| วิธีคืนค่า hotspot/เข้าถึงเครื่องเมื่อ Wi-Fi เชื่อมไม่ได้ | TBD | [ ] |
