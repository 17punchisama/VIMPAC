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

## เพิ่มจาก infra (3.6) — ต้องทดสอบบน Pi จริง
| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| Image ARM64 build และรันบน Pi 5 ได้ (`make build-arm64`) | ยังไม่ได้ทดสอบ | [ ] |
| gid ของกลุ่ม i2c บน host (สำหรับ `group_add` ใน compose) | TBD | [ ] |
| container uid/gid 10001 เขียน volume `/data` และอ่าน `/dev/i2c-1` ได้ | TBD | [ ] |
| NetworkManager ใช้ interface ชื่ออะไร (handler ใช้ `wlan0`) | TBD | [ ] |
| `nmcli --ask` อ่านรหัสผ่านจาก stdin ได้ในเวอร์ชันบน Pi | TBD | [ ] |
| socket `/run/vimpac/wifi.sock` เข้าถึงได้จาก container (สิทธิ์กลุ่ม vimpac) | TBD | [ ] |
| `read_only: true` + tmpfs `/tmp` ไม่ทำให้แอปพัง | TBD | [ ] |
| การเปิดพอร์ต 8000 สู่ LAN (compose `ports`) ตามที่ผู้ใช้ต้องการ | TBD (ผู้ใช้ตัดสิน) | [ ] |
| `provision-device.py --apply` กับ Cloudflare API จริง (endpoint ถูกต้อง) | ยังไม่เคยรัน | [ ] |
| `/run/vimpac` เป็น `root:vimpac 0750` หลัง boot (`ls -ld /run/vimpac`, ผ่าน `vimpac-tmpfiles.conf`) และ uid 10001 เชื่อม socket ได้ | ยังไม่ได้ทดสอบ | [ ] |
| compose `ports` ผูก `127.0.0.1:8000` แล้ว (เข้า LAN ไม่ได้โดยตั้งใจ) ถ้าต้องการ LAN ให้ผู้ใช้ตัดสินหลัง ADR 0004 | ผูก loopback แล้ว | [ ] |
| `cloudflare/cloudflared:2026.11.2` มี image arm64 และรันบน Pi 5 ได้ (ตรวจ manifest แล้ว ยังไม่ได้รัน) | ยังไม่ได้ทดสอบบน Pi | [ ] |
| `docker buildx build --platform linux/arm64 apps/api` สำเร็จบน Docker Desktop (QEMU) | สำเร็จ 2026-11-28 (ยังไม่ได้รัน container arm64) | [ ] |
| Quick tunnel (`make quick-tunnel-up`): cloudflared พิมพ์ URL `https://<words>.trycloudflare.com` ในรูปแบบที่ `scripts/quick-tunnel.sh` อ่านได้, `read_only: true` ใช้ได้, WebSocket/live view ผ่าน quick tunnel ได้หรือไม่, ชื่อตัวแปร `VIMPAC_ALLOWED_ORIGINS` ตรงกับโค้ดแอป | ยังไม่ได้ทดสอบ (ยังไม่เคยติดต่อ Cloudflare) | [ ] |
