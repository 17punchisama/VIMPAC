# VIMPAC
ระบบตรวจจับความผิดปกติจากการสั่นของเครื่องจักร บน Raspberry Pi 5 + MPU6050 (I2C) พร้อม Web Dashboard โปรเจกต์จบมหาวิทยาลัย
สถาปัตยกรรม: docs/architecture/mvp.md หน้าจอ: docs/design/wireframe.md

## ข้อจำกัดที่ต้องยึด
- ฮาร์ดแวร์ final ห้ามออกแบบให้ต้องเพิ่มหรือเปลี่ยนอุปกรณ์ (ไม่เพิ่ม RTC, ไม่เพิ่มปุ่ม, ไม่เพิ่ม LAN)
- MPU6050 มีขีดจำกัด: accelerometer สูงสุดราว 1 kHz และ bandwidth ราว 260 Hz (ตรวจกับดาต้าชีต) ให้บันทึกเป็นข้อจำกัดของระบบ อย่าพยายามชดเชยด้วยเทคนิคที่ทำให้ผลเกินจริง
- Pi ไม่มี RTC: เวลาของ sample คำนวณจากลำดับ sample ÷ sample rate ไม่ใช้เวลาระบบ และต้อง flag ข้อมูลที่เวลายังไม่ sync
- Local first: การอ่าน sensor, การวิเคราะห์, การทำนาย และประวัติ ต้องทำงานได้โดยไม่มีอินเทอร์เน็ต
- Cloudflare API token ห้ามอยู่บน Pi ห้ามอยู่ใน Git ห้ามอยู่ใน context ของ agent บน Pi ใช้เฉพาะ tunnel token ของเครื่องนั้นใน .env
- Dashboard ถูกเปิดสู่อินเทอร์เน็ตผ่าน tunnel: ทุกหน้าและ endpoint ต้องผ่าน authentication มี rate limit และ audit log ของคำสั่งที่มีผลต่อเครื่อง
- ห้าม privileged container, ห้าม mount docker socket หรือ /, ห้ามให้ API รัน shell command อิสระ การควบคุม Wi-Fi อยู่บน host (systemd + nmcli) ไม่ใช่ใน container
- ห้าม log หรือคืน Wi-Fi password หรือ token ผ่าน API
- MVP ไม่มี central server, username registry หรือ provisioning-agent บน Pi (เป็น future work) tools/provision-device.py รันบนเครื่องพัฒนาเท่านั้น

## ภาษาและสไตล์
- code, comment, commit message เป็นภาษาอังกฤษ (conventional commits) ข้อความใน UI และ docs/decisions เป็นภาษาไทย
- Python 3.11+, type hints, formatter/linter ตามที่ Makefile กำหนด
- หน้าเว็บทำงานได้บนมือถือและจอใหญ่ ปุ่มแตะได้ไม่เล็กกว่า 44px สถานะต้องแยกด้วยข้อความ ไม่พึ่งสีอย่างเดียว

## เจ้าของโฟลเดอร์ (sub agent)
sensor-signal   : apps/api/app/sensor, apps/api/app/analysis, apps/api/tests/fixtures
ml-anomaly      : ml/, apps/api/app/models, contracts/features.md (ร่วมกับ sensor-signal)
backend-api     : apps/api (ยกเว้นสองโฟลเดอร์ด้านบน), contracts/openapi.yaml, contracts/db-schema.sql
frontend-web    : apps/web
infra-devops    : infrastructure/, scripts/, tools/, apps/api/Dockerfile, Makefile
reviewer        : อ่านได้ทุกอย่าง แก้ไม่ได้ เขียนรายงานเท่านั้น (docs/reviews/)

## วิธีทำงาน
- สัญญาก่อนโค้ด: แก้ไฟล์ใน contracts/ ก่อน แยก commit และบอกผู้ใช้ทุกครั้งที่เปลี่ยน
- agent แก้เฉพาะโฟลเดอร์ของตัวเอง ถ้าต้องแก้ของคนอื่นให้เขียนขอใน docs/requests.md แทนการแก้เอง
- commit เล็ก ชัด ทำบน branch ใช้ชื่อ feat/<agent>-<งาน> และห้าม push
- ไม่มีอุปกรณ์จริงให้ทดสอบ: ใช้ไฟล์จาก apps/api/tests/fixtures (บันทึกจาก MPU6050 จริง) และ mock เท่านั้น
- สิ่งที่ต้องยืนยันบน Pi จริง (device path, address, sample rate จริง, การใช้ RAM) ให้เขียนลง docs/hardware-checklist.md ห้ามเดา
- ทุกการตัดสินใจสำคัญบันทึกที่ docs/decisions/NNNN-ชื่อ.md (บริบท, ทางเลือก, เหตุผล)

## เมื่อไรถึงจะเรียกว่าเสร็จ
- make test ผ่าน และมี test ของส่วนที่แก้
- ไม่มี secret ใน diff (make check-secrets)
- สัญญาใน contracts/ ตรงกับโค้ด
- reviewer agent ตรวจแล้วไม่มีข้อพบระดับ high

## ต้องถามผู้ใช้ก่อน
- เปลี่ยนสัญญา feature หรือรูปแบบโมเดล, เพิ่ม dependency ใหม่, แก้สิ่งที่มีผลต่อความปลอดภัย
