# ตั้งค่า Pi หลัง git clone (ใช้ระบบนี้แทนระบบเก่า)

เป้าหมาย: เสียบปลั๊ก Pi แล้วเปิด **`http://vimpac.local`** ได้ทุกครั้ง ไม่ว่า Pi จะต่อ Wi-Fi โรงงาน/บ้านอยู่ หรือไม่เจอ Wi-Fi แล้วปล่อย hotspot เอง
ไม่ต้องซื้อโดเมน ไม่ต้องใช้ Cloudflare (ดู `docs/decisions/0009-lan-hotspot-mode.md`)

สิ่งที่ไม่ใช้อีกแล้ว: `webapp.py` (Flask พอร์ต 5000), `rawtocsv.py`, venv `project` ของระบบเก่า
การเก็บข้อมูลฝึกโมเดลทำผ่านหน้า **Data collection** ของเว็บใหม่ (ไฟล์อยู่ใน volume `/data/collect` ของ container)

## ลำดับที่ทำครั้งเดียว (SSH เข้า Pi)

### 1. ดึงโค้ด
```bash
sudo apt update && sudo apt install -y git make
git clone <URL ของ repo นี้> ~/VIMPAC && cd ~/VIMPAC
```
(ถ้า repo มี subfolder ให้ `cd` เข้าโฟลเดอร์ที่มี `Makefile` และ `infrastructure/`)

### 2. ติดตั้ง Docker (ข้ามถ้ามีแล้วและ `docker compose version` ได้ v2.24.4 ขึ้นไป)
```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER      # แล้ว logout/login SSH ใหม่หนึ่งครั้ง
docker compose version
```

### 3. หยุดระบบเก่าไม่ให้ autostart ชนเซนเซอร์
หาวิธี autostart เดิมของ `webapp.py` แล้วปิด (อย่างใดอย่างหนึ่ง):
```bash
systemctl list-units --type=service | grep -i -E "webapp|vibration|pi5"   # ถ้าเป็น systemd: sudo systemctl disable --now <ชื่อ>
crontab -l | grep -i webapp                                                # ถ้าเป็น cron @reboot: crontab -e แล้วลบบรรทัดนั้น
grep -n -i webapp ~/.bashrc /etc/rc.local 2>/dev/null                      # หรือ rc.local / .bashrc
```
ถ้าระบบเก่าและระบบใหม่อ่านเซนเซอร์พร้อมกัน MPU-6050 จะถูกแย่งกันอ่านและข้อมูลเพี้ยน

### 4. ตั้งค่าตัว Pi (hotspot สำรอง, ชื่อ vimpac.local, I2C, บริการ Wi-Fi ฝั่ง host)
```bash
sudo bash infrastructure/host/setup-pi.sh
```
สคริปต์จะถามชื่อและรหัสผ่าน hotspot (รหัส 8–63 ตัว ไม่แสดงบนจอ เก็บในไฟล์ NetworkManager ที่อ่านได้เฉพาะ root)
**แนะนำ: กด Enter ตรงช่องรหัสผ่านให้สคริปต์สุ่มรหัสแข็งแรง 16 ตัวให้** (แสดงครั้งเดียว จดไว้) เพราะเว็บใช้ HTTP รหัส hotspot คือด่านแรก
สคริปต์ **ไม่เปิด hotspot ทันที** เพื่อไม่ให้ SSH ที่ต่อผ่าน Wi-Fi หลุด รันซ้ำได้ปลอดภัย

หมายเหตุ: hostname จะเปลี่ยนเป็น `vimpac` (เดิม `pi5vibration`) ครั้งต่อไป SSH ด้วย `ssh <user>@vimpac.local`

### 5. สร้างและเริ่มระบบ
```bash
bash scripts/lan.sh up                 # build image บน Pi (ครั้งแรกหลายนาที) แล้วรันแบบ restart: unless-stopped
bash scripts/lan.sh create-user <ชื่อ> # ถามรหัสผ่านแบบซ่อน (10–128 ตัว) ต้องรันใน terminal จริง
bash scripts/lan.sh create-user <ชื่อ2> --role user   # คนทั่วไป: วัดสดและดูประวัติได้ แต่เก็บข้อมูลฝึก/จัดการ Wi-Fi ไม่ได้
bash scripts/lan.sh status
```
`restart: unless-stopped` + Docker ที่เปิดตอนบูต = ทุกครั้งที่เสียบปลั๊ก แอปขึ้นเอง ไม่ต้องมี service เพิ่ม

**บทบาท (role):** ผู้ใช้คนแรกที่สร้างเป็น `super_admin` คนถัด ๆ ไปเป็น `user` ถ้าไม่ระบุ `--role`
`super_admin` ทำได้: เก็บข้อมูลฝึกโมเดล, สแกน/เปลี่ยน Wi-Fi, เปิด-ปิด hotspot, ดูรายชื่อ Wi-Fi ที่บันทึกไว้, จัดการผู้ใช้ และดู Activity log (เมนู Settings)
`user` ทำได้: วัดสด, บันทึกผล, ดูประวัติ ดูสถานะเครือข่าย  เปลี่ยนบทบาท: `bash scripts/lan.sh manage set-role <ชื่อ> <user|super_admin>`

### 6. เก็บค่า Wi-Fi ของที่ที่จะใช้งาน
วิธีที่ง่ายที่สุด: เข้าเว็บ (ผ่านเครือข่ายหรือ hotspot ที่ใช้อยู่) → เมนู **Network** → กรอกชื่อและรหัส Wi-Fi → **Connect**
หรือผ่าน SSH:
```bash
sudo nmcli device wifi connect "<ชื่อ Wi-Fi>" password "<รหัส>" ifname wlan0
```
Wi-Fi ที่เคยต่อแล้วจะถูกจำไว้ ลำดับ: **Wi-Fi ที่จำไว้ (priority 0) → hotspot ของ Pi (priority -10)**
ตอนสั่งเปลี่ยนเครือข่ายจากเว็บ หน้าจออาจหลุดชั่วคราว (Pi ทำงานต่อหลังตอบกลับ ~1 วินาที) ให้ต่อเครือข่ายเดียวกับ Pi แล้วเปิด `http://vimpac.local` ใหม่
ถ้าเชื่อมไม่สำเร็จ Pi จะกลับไปปล่อย hotspot เอง

### 7. รีบูตหนึ่งครั้งแล้วตรวจ
```bash
sudo reboot
```
หลังบูต 1–2 นาที เปิด `http://vimpac.local` จากมือถือ/คอมที่อยู่วงเดียวกัน แล้วล็อกอินด้วยผู้ใช้ที่สร้างไว้

## การใช้งานประจำวัน
| สถานการณ์ | ทำอย่างไร | ลิงก์ |
|---|---|---|
| Pi เจอ Wi-Fi ที่จำไว้ | เสียบปลั๊ก รอ 1–2 นาที ต่อ Wi-Fi เดียวกับ Pi | `http://vimpac.local` |
| Pi ไม่เจอ Wi-Fi ที่จำไว้ | เสียบปลั๊ก รอ 1–2 นาที ต่อ hotspot ที่ตั้งชื่อไว้ | `http://vimpac.local` (หรือ `http://10.42.0.1`) |

ถ้า `vimpac.local` เปิดไม่ได้บนเครื่องใดเครื่องหนึ่ง (Android บางรุ่นบน Wi-Fi ปกติ) ใช้ IP แทน: ดูจากหน้าแอดมินของเราเตอร์ หรือ `ssh` เข้า Pi แล้ว `hostname -I`
และเพิ่ม origin นั้นใน `.env`: `VIMPAC_LAN_ORIGINS=http://vimpac.local,http://10.42.0.1,http://192.168.1.50` แล้ว `bash scripts/lan.sh up`

## ตั้งชื่อ hotspot ให้เป็น `Vimpac`
ถ้า Pi ยังปล่อย hotspot ชื่อ `Pi5-Control` แปลว่าโปรไฟล์ของระบบเก่ายัง autoconnect อยู่ ส่วนหน้าเว็บควบคุมเฉพาะโปรไฟล์ `VIMPAC-Hotspot`
ทำบน Pi ผ่านจอ-คีย์บอร์ด หรือ SSH ที่ **ไม่ได้** วิ่งผ่าน hotspot (คำสั่งอาจตัดการเชื่อมต่อ):
```bash
nmcli -f NAME,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,ACTIVE connection show   # ดูว่ามีโปรไฟล์อะไร
sudo bash infrastructure/host/setup-pi.sh                                    # สร้าง VIMPAC-Hotspot ถ้ายังไม่มี (กด Enter ตรงชื่อ = Vimpac)
sudo nmcli connection modify VIMPAC-Hotspot 802-11-wireless.ssid Vimpac      # ถ้ามีโปรไฟล์อยู่แล้วแต่ชื่ออื่น
sudo nmcli connection modify Pi5-Control connection.autoconnect no           # ปิด hotspot เก่าไม่ให้ขึ้นเอง (ยังไม่ลบ)
sudo reboot
```
ชื่อ SSID แยกตัวพิมพ์เล็ก-ใหญ่ หลังรีบูต ถ้า Pi ไม่เจอ Wi-Fi ที่จำไว้ จะปล่อย `Vimpac` (รหัสคือรหัสของโปรไฟล์ `VIMPAC-Hotspot`)

## ผู้ใช้และหน้า Settings
เมนู **Settings**: ทุกคนเปลี่ยนรหัสผ่านตัวเองและดูข้อมูลเครื่องได้ `super_admin` เพิ่ม/ลบผู้ใช้ เปลี่ยนบทบาท ตั้งรหัสใหม่ให้คนอื่น และดู Activity log ได้
ผู้ใช้ `super_admin` คนแรกยังต้องสร้างด้วย `bash scripts/lan.sh create-user <ชื่อ>`

## Calibration (เฉพาะ super_admin)
เมนู **Calibration** รวม noise profile ของ GY-521 และการอ่านเซนเซอร์อ้างอิง Hansford HS-AM040 ผ่าน Arduino เพื่อเทียบความแม่น ต้องต่อวงจรและเปิดใช้ตาม `docs/hs-reference-setup.md` (เป็นอุปกรณ์สอบเทียบชั่วคราว ไม่ใช่ส่วนของระบบจริง)

## เก็บข้อมูลฝึกโมเดล
1. เข้าเว็บ → เมนู **Data collection**
2. เลือกป้ายและระยะเวลา (5–600 วินาที) กด **Start** ตอน **มอเตอร์ยังปิด** และเซ็นเซอร์ติดแน่นนิ่ง (ระบบปรับแกนตามแรงโน้มถ่วง ~3 วินาที)
3. เปิดมอเตอร์ให้คงที่ แล้วกด **Record**
4. ครบเวลา ระบบตรวจคุณภาพ (อ่านพลาด/ข้อมูลขาดเกินเกณฑ์ = ไม่บันทึกไฟล์) แล้วเพิ่มลงไฟล์ CSV
5. noise profile (บันทึกตอนเครื่องดับเพื่อลดสัญญาณรบกวนของเซนเซอร์) ย้ายไปเมนู **Calibration** แล้ว ทำครั้งเดียวหลังติดเซ็นเซอร์ ก่อนเก็บข้อมูลจริง โปรไฟล์ใช้กับการเก็บข้อมูลและการวัดสดอัตโนมัติ
6. ปุ่ม **Download all (.zip)** ได้ CSV ทุกไฟล์ + `.meta.jsonl` (rate จริง, coverage, RMS) นำไปใช้กับ `prototype/train_all.py` ต่อ

ใต้ฟอร์มมี **Recent graph preview** (ค่า Min/Max/Average/RMS, กราฟ Time domain ตลอดช่วงที่บันทึก, FFT ถึง 200 Hz และสรุปความถี่ที่มีพีคเกิน threshold ที่ตั้งเอง ของรอบล่าสุด) ในตาราง **Recent files** ติ๊กเลือกแล้วกด **Delete selected** ได้
การลบเป็นรายรอบการบันทึก: ไฟล์ CSV ที่มีหลายรอบจะเหลือรอบอื่นไว้ ลบแล้วกู้คืนไม่ได้

รูปแบบ CSV เหมือนเดิม: `timestamp,vx_mms,vy_mms,vz_mms,sample_id,label` (label ตัวพิมพ์เล็ก เช่น `normal`, `unbalance`, `looseness`)
Pi ไม่มี RTC: `clock_plausible` ใน `.meta.jsonl` เป็น `false` เมื่อเวลาเครื่องยังไม่ sync (`recorded_at` ไม่ใช่เวลาจริง)

## อัปเดตโค้ดภายหลัง
```bash
cd ~/VIMPAC && git pull && bash scripts/lan.sh up
```

## แก้ปัญหา
| อาการ | ตรวจ |
|---|---|
| เปิด `vimpac.local` ไม่ได้ | `systemctl status avahi-daemon`; ลอง `http://10.42.0.1` (บน hotspot) หรือ IP ของ Pi |
| ล็อกอินไม่ได้ ขึ้น 403 `forbidden_origin` | ลิงก์ที่ใช้ต้องตรงกับ `VIMPAC_LAN_ORIGINS` เป๊ะ (รวม http และพอร์ต) |
| เก็บข้อมูลแล้วขึ้น "อ่านเซ็นเซอร์ไม่ได้" | `ls /dev/i2c-1`, `i2cdetect -y 1` (ต้องเห็น 68), `grep I2C_GID .env`, ระบบเก่ายังรันอยู่หรือไม่ |
| ขึ้น "เซ็นเซอร์ขยับหรือสั่นตอนเตรียม" | ปิดมอเตอร์ ติดเซ็นเซอร์ให้แน่น แล้วเริ่มใหม่ |
| Pi ไม่ปล่อย hotspot | `nmcli connection show` ต้องมี `VIMPAC-Hotspot`; `sudo nmcli connection up VIMPAC-Hotspot` (ระวัง: ตัด Wi-Fi ที่ใช้อยู่) |
| ดู log แอป | `bash scripts/lan.sh logs` |
| เข้าไม่ได้เลย | ต่อ hotspot ของ Pi แล้ว `ssh <user>@10.42.0.1` หรือต่อจอ-คีย์บอร์ด |

## วัดสดและผลทำนาย
เมนู **Measure & ISO** กรอกข้อมูลเครื่อง (kW, ฐาน, rpm, ความถี่ไฟ) → ระบบปรับแกนตามแรงโน้มถ่วง ~3 วินาที แล้วแสดงกราฟหลังได้สัญญาณพอ (~8–10 วินาทีแรก)
วัดได้ทั้งตอนมอเตอร์เดิน (ไม่ต้องหยุดเครื่อง) ผล RMS/โซน ISO/สเปกตรัม/ยอดที่ 1× 2× 2×ไฟ คำนวณบน Pi และบันทึกประวัติลงฐานข้อมูลในเครื่อง
ถ้าเก็บข้อมูลฝึกอยู่ จะวัดสดไม่ได้ (เซนเซอร์ใช้ร่วมกันไม่ได้) และถ้าเริ่มเก็บข้อมูลระหว่างวัดสด ระบบหยุดวัดสดให้เอง
ถ้าปิดแท็บเบราว์เซอร์ค้างไว้ ระบบหยุดวัดและปล่อยเซนเซอร์เองใน 30 วินาที

**ทำนายสาเหตุด้วย 2 โมเดล:** เมนู **Fault diagnosis** เลือกเครื่องที่เคยวัดแล้วระบบวัดสดและให้ 1D-CNN กับ XGBoost ทำนายพร้อมกัน แสดงว่าสองโมเดลเห็นตรงกันหรือไม่ ตารางเทียบความน่าจะเป็นทีละคลาส แถบความนิ่งของผลทำนาย 30 ครั้งล่าสุด และสิ่งที่ควรตรวจ ผลนี้เป็นสาเหตุที่น่าจะเป็น ไม่ใช่การยืนยัน

**ภาษาหน้าเว็บ:** เมนูและข้อความบนหน้าเว็บเป็นภาษาอังกฤษทั้งหมด (เอกสารนี้ยังเป็นไทย ชื่อเมนูในเอกสารจึงเขียนเป็นอังกฤษตามหน้าจอ)

**โมเดล:** ไฟล์อยู่ที่ `ml/models/` (`meta.json`, `xgboost.onnx`, `cnn1d.onnx`) mount เข้า container แบบอ่านอย่างเดียว โหลดตอนแอปเริ่ม (เปลี่ยนโมเดลแล้วสั่ง `bash scripts/lan.sh restart`)
ระบบรองรับ 4 คลาสครบแล้ว: Normal / Unbalance / Foundation looseness / Others ตั้งแต่ป้ายตอนเก็บข้อมูล ตัวเทรน จนถึงหน้าเว็บ ขั้นตอนเทรนอยู่ใน **`docs/ml-training.md`**
แต่โมเดลที่ติดมากับ repo ตอนนี้ยังเป็นชุดเก่า 2 คลาส (normal/abnormal) หน้าเว็บจึงแสดงได้แค่ Normal หรือ Others จนกว่าจะเก็บข้อมูลจริงครบทุกป้ายแล้วเทรนใหม่
ไม่มีไฟล์โมเดล = หน้าเว็บบอก "ยังไม่มีผลทำนาย" แต่ค่าอื่นยังใช้ได้

## ข้อจำกัดที่ยังไม่ได้ทำ (บอกตรง ๆ)
- **ยังไม่ได้ทดสอบบน Pi จริงเลย** (สคริปต์, hotspot, การเก็บข้อมูล, วัดสด, สลับ Wi-Fi) ต้องไล่ตาม `docs/hardware-checklist.md` ส่วน "โหมด LAN/hotspot" และ "วัดสด"
  โค้ดผ่านเทสต์ด้วย bus จำลอง นาฬิกาจำลอง และไฟล์โมเดลจริงบนคอมพิวเตอร์เท่านั้น
- เว็บใช้ HTTP (ADR 0009) ยังไม่มี HTTPS ในโหมดนี้
- โมเดลที่ติดมาแยกได้แค่ normal/abnormal จนกว่าจะเทรน 4 คลาสด้วยข้อมูลจริง (`docs/ml-training.md`)
- ตัวตรวจความผิดปกติแบบต่อเนื่อง (baseline, events ของ `/machines/...`) ยังไม่ต่อกับเซนเซอร์ และหน้าเว็บเดิมของส่วนนี้ถูกถอดออกแล้ว (API ฝั่ง backend ยังอยู่) ตอนนี้ใช้งานจริงผ่านเมนู Measure & ISO / Fault diagnosis / Data collection / Network
- สลับ Wi-Fi/hotspot จากเว็บใช้ `nmcli` ผ่านบริการฝั่ง host ซึ่งยังไม่เคยรันบน Pi (`nmcli --ask` อ่านรหัสจาก stdin ได้ไหม ต้องยืนยัน)
