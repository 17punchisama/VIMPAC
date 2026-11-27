# VIMPAC — MVP Architecture (Senior Project)

ระบบตรวจจับความผิดปกติจากการสั่นของเครื่องจักรโรงงาน บน Raspberry Pi 5 + MPU6050 (I2C) พร้อม Web Dashboard
(สรุปจากเอกสารฉบับเต็ม: https://claude.ai/artifact/T9eHHVnZXK9P1FHw5id81J)

## 1. ขอบเขตและหลักการ
- ผู้ใช้: วิศวกรในโรงงาน; โปรเจคจบมหาวิทยาลัย ยังไม่ขยายเป็น product
- ฮาร์ดแวร์ final แก้ไม่ได้: Pi 5 + MPU6050 ผ่าน I2C, ใช้ Wi-Fi อย่างเดียว; ซอฟต์แวร์แก้ได้ทั้งหมด (รวมซอฟต์แวร์อ่านค่า)
- ข้อจำกัดฮาร์ดแวร์: MPU6050 accelerometer สูงสุดราว 1 kHz, bandwidth ราว 260 Hz (ตรวจกับดาต้าชีต); Pi ไม่มี RTC
- Local first: อ่าน sensor, วิเคราะห์, ทำนาย, เก็บประวัติ ต้องทำงานได้โดยไม่มีอินเทอร์เน็ต
- ไม่มี Cloudflare API token บน Pi; ใช้เฉพาะ tunnel token ของเครื่องนั้นใน .env
- ทุกอย่างที่เปิดออกอินเทอร์เน็ตต้องผ่าน authentication

### สิ่งที่ตัดออกจาก baseline เดิม
| ส่วนใน baseline | สถานะใน MVP | เหตุผล |
|---|---|---|
| Central Registry + username reservation | ตัด | ใช้ชื่อโดเมนที่ผู้พัฒนากำหนดล่วงหน้า (provision ด้วย script ครั้งเดียว) |
| Superadmin ฝั่ง central | ตัด | ผู้ใช้หลายคนในเครื่องเดียว role เดียวกัน |
| provisioning-agent บน Pi | ตัด | ใช้ tools/provision-device.py รันบนเครื่องผู้พัฒนาเท่านั้น |
| ai-inference เป็น HTTP service | รวม | ฝัง ONNX Runtime ใน process เดียวกับ API |
| network-manager / recovery เป็น container | ย้ายไป host | ใช้ nmcli + systemd บน host; hotspot เป็น stretch goal |
| Next.js SSR | เปลี่ยนเป็น static | ไม่ต้องมี Node ตอนรันบน Pi |

## 2. สถาปัตยกรรมภาพรวม
Pi 1 ตัว + MPU6050 1 ตัว ย้ายไปติดทีละเครื่องจักร (หลาย machine ต่อ Pi, active ได้ทีละเครื่อง; ดู docs/decisions/0002-machines-per-device.md), 2 container:
- `app`: FastAPI + static web + sensor reader + analysis + SQLite (แยกเป็น `sensor-worker` ได้ภายหลังถ้า reader มี jitter)
- `cloudflared`: Cloudflare Tunnel
ผู้ใช้เข้า Dashboard ผ่าน `vimpac.local` (mDNS) หรือผ่าน Cloudflare Tunnel (`<name>.vimpac.site`)

## 3. โครงสร้าง Repository
```text
vimpac/
├── apps/
│   ├── api/ (app/{main.py,api,core,sensor,analysis,models,repositories}, tests/, Dockerfile)
│   └── web/            # dashboard, build เป็น static ให้ api เสิร์ฟ
├── ml/                 # สกริปต์ฝึกโมเดลบนคอมพิวเตอร์: สกัด feature, เทรน, export ONNX
├── tools/provision-device.py   # รันบนเครื่องผู้พัฒนาเท่านั้น
├── infrastructure/ (docker-compose.yml, host/ = systemd, nmcli scripts, ตั้งค่า I2C)
├── config/  docs/decisions/  .env.example  README.md
```
`tools/provision-device.py` ไม่ถูกคัดลอกลง image ของ Pi และไฟล์ที่มี Cloudflare API token ต้องอยู่นอก Git

## 4. Sensor และการประมวลผลสัญญาณ
- อ่าน MPU6050 ผ่าน I2C bus 1 ด้วย FIFO (ไม่ใช้ sleep เพราะ Linux ไม่ real-time และ jitter ทำให้ FFT เพี้ยน)
- เวลาของ sample = ลำดับ ÷ sample rate (ไม่ใช้เวลาระบบ); ตรวจ FIFO overflow และ sample หลุด
- ช่วงวัด ±2/4/8/16 g และ sample rate ตั้งค่าได้ (ค่า register มาจาก config)
- ขั้นตอน: แบ่งหน้าต่างขนาดคงที่ → ตัด DC → window function (Hann) → FFT → สกัด feature ต่อแกน
- Feature: RMS, peak, crest factor, kurtosis, ความถี่เด่น, band energy
- ส่ง feature ไปเก็บและเข้าโมเดล; raw เก็บเฉพาะช่วงที่ผิดปกติ
- reader เป็น process ย่อยใน container เดียวกับ API ส่งผ่าน queue

## 5. Anomaly Detection
- ไม่มีข้อมูลเครื่องเสีย จึงเรียนรู้ "ปกติ" (baseline) แล้ววัดว่าข้อมูลใหม่เบี่ยงเบนแค่ไหน
- ขั้นตอน: ผู้ใช้กดเก็บ baseline ขณะเครื่องทำงานปกติ → คำนวณรูปแบบปกติจาก feature → ข้อมูลใหม่ได้คะแนนความผิดปกติ → ถ้าเกินเกณฑ์ติดต่อกันหลายหน้าต่างจึงแจ้งเตือน (ลดการเตือนผิด) → ผู้ใช้กด "เตือนผิด" ได้ (เก็บเป็น ground truth)
- สองตัวตรวจจับ: Statistical baseline (ค่าเฉลี่ย/ส่วนเบี่ยงเบน รันบน Pi ล้วน) และ ML model (Isolation Forest หรือ autoencoder ฝึกบนคอมพิวเตอร์ → export ONNX → รันบน Pi)
- ความไวต่ำ/กลาง/สูง = เกณฑ์ที่แปลงจากเปอร์เซ็นไทล์ของคะแนนใน baseline
- manifest.json คู่กับ model.onnx: version, checksum, ลำดับและชื่อ feature, ค่า normalization, เกณฑ์เริ่มต้น; ตอนโหลดต้องตรวจ checksum และ feature_order
- ประเมินด้วยความผิดปกติจำลอง (เพิ่มแอมพลิจูด, เพิ่มความถี่แปลก ฯลฯ) วัดอัตราตรวจจับ ความล่าช้า และการเตือนผิดต่อชั่วโมง

## 6. การเก็บข้อมูล
SQLite ใน persistent volume (`/data`), API เป็นผู้เขียนหลัก, เปิด WAL, ตั้ง timeout
| ประเภท | เก็บอย่างไร | retention |
|---|---|---|
| Feature ต่อหน้าต่าง + คะแนน | ทุกหน้าต่าง | ตั้งตาม retention |
| Raw ช่วงผิดปกติ | เฉพาะเหตุการณ์ | จำกัดจำนวนและขนาด ลบอัตโนมัติ |
| Event / error | ทุกเหตุการณ์ | ตาม retention |
| ผู้ใช้, ค่าตั้ง, baseline, เกณฑ์, audit log | เขียนเมื่อแก้ | ไม่ลบอัตโนมัติ |
ระวัง SD card สึก: ไม่เขียน raw ทุก sample, ลด log, ตั้ง retention; เวลาไม่ถูกต้องเมื่อออฟไลน์ → flag "เวลายังไม่ sync" แล้วแก้ย้อนหลังเมื่อ NTP sync
Backup: สคริปต์สำรอง SQLite (`scripts/backup.sh`) ไม่ใช้ cp ขณะกำลังเขียน

## 7. Authentication, Remote Access, ชื่อโดเมน
- ผู้ใช้หลายคน role เดียว; รหัสผ่าน hash (argon2/bcrypt), session อายุสั้น, rate limit + lockout, audit log ของคำสั่งที่มีผลต่ออุปกรณ์
- ไม่มีรหัสผ่านเริ่มต้นที่ hard-code
- ชื่อโดเมนต่ออุปกรณ์: `<name>.vimpac.site` (3–32 ตัว a-z 0-9 -); ชื่อ tunnel `tunnel-<name>`
- `provision-device.py` (บนเครื่องผู้พัฒนา): อ่าน Cloudflare API token จาก env, สร้าง tunnel + DNS แบบ idempotent, เขียน tunnel token + DEVICE_ID ลง .env ของ Pi, บันทึกรายการอุปกรณ์
- `cloudflared` ใช้เฉพาะ tunnel token และชี้ origin ไป http://app:8000 เท่านั้น
- ห้าม log Wi-Fi password หรือ token

## 8. การตั้งค่าเครือข่ายแบบเป็นขั้น
| ขั้น | วิธี | หมายเหตุ |
|---|---|---|
| 1 | ตั้ง Wi-Fi ด้วย `nmcli` บน Pi โดยตรง | พอสำหรับทดสอบและ demo |
| 2 | ใช้ Wi-Fi ของโรงงานจริงหรือ hotspot มือถือ | ต้องทดสอบก่อนวันใช้งานจริง |
| 3 (stretch) | หน้าเว็บสแกนและเปลี่ยน Wi-Fi + hotspot สำรอง | ทำเมื่อส่วนอื่นเสร็จแล้ว |
การควบคุม Wi-Fi อยู่บน host (systemd + nmcli) ไม่ใช่ container; API สั่งผ่าน local socket ไปยัง host service ที่รับเฉพาะคำสั่งที่กำหนด (สแกน, เชื่อม, สถานะ) ไม่ใช้ shell อิสระ
ความเสี่ยงโรงงาน: WPA2-Enterprise (802.1X), captive portal, ฝ่าย IT บล็อก outbound ของ tunnel → ต้องทดสอบบนเครือข่ายจริง; แผนสำรองคือเข้า local ผ่าน IP หรือ `vimpac.local`

## 9. ลำดับการพัฒนา
| ขั้น | งาน | จบเมื่อ |
|---|---|---|
| 1. Sensor | เปิด I2C, อ่าน MPU6050 ผ่าน FIFO, บันทึกไฟล์ | วัด sample rate และ jitter จริงได้ |
| 2. Signal + เก็บข้อมูล + Live | FFT, feature, SQLite, WebSocket | กราฟสดบนเว็บ |
| 3. Anomaly detection | baseline, ตัวตรวจสองแบบ, แจ้งเตือน | ผลเทียบตัวตรวจจากการทดลองจริง |
| 4. Authentication | login หลายผู้ใช้, rate limit, audit log | ทุก endpoint ต้อง login |
| 5. Docker + Remote | compose 2 container, provision-device.py, Tunnel | เข้า Dashboard ผ่านโดเมนได้ |
| 6. Hardening + Wi-Fi | backup, ทดสอบรันยาว, หน้าตั้ง Wi-Fi (stretch) | รันต่อเนื่องได้โดยไม่มีข้อมูลหาย |

## 10. Future Work
Central Registry/Provisioning server, Superadmin, Wi-Fi Setup Wizard เต็มรูป, OTA update + rollback, แยก container (sensor-worker, ai-inference), model update แยกจากแอป, diagnostic bundle, RTC สำหรับเวลาออฟไลน์ และ sensor ที่ bandwidth สูงกว่า

## 11. ต้องตรวจบน Pi จริง
- [ ] Raspberry Pi OS รุ่นและ version
- [ ] RAM และสื่อบันทึก (SD/SSD)
- [ ] I2C address (`i2cdetect -y 1`) และ `/dev/i2c-1`
- [ ] sample rate และ jitter จริงเมื่ออ่านผ่าน FIFO
- [ ] Wi-Fi จัดการด้วย NetworkManager หรือระบบอื่น
- [ ] ชนิด Wi-Fi ของโรงงาน (WPA2-Personal/Enterprise/captive portal)
- [ ] Cloudflare Tunnel ออกจากเครือข่ายโรงงานได้หรือไม่
- [ ] วิธีสร้างความผิดปกติจำลองที่ปลอดภัย
- [ ] โดเมน vimpac.site และ API token (เฉพาะเครื่องพัฒนา)
- [ ] วิธีคืนค่า hotspot/เข้าถึงเครื่องเมื่อ Wi-Fi เชื่อมไม่ได้

> หมายเหตุ: ไฟล์นี้เป็นฉบับสรุปจากเอกสารต้นฉบับ (ไดอะแกรมไม่ได้ถูกส่งออก) ถ้าขัดกับเอกสารต้นฉบับให้ถามผู้ใช้
