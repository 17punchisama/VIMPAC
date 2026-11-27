# VIMPAC

ระบบตรวจจับความผิดปกติจากการสั่นของเครื่องจักรโรงงาน บน Raspberry Pi 5 + MPU6050 (I2C) พร้อม Web Dashboard (โปรเจกต์จบมหาวิทยาลัย)
Pi หนึ่งตัวต่อเครื่องจักรหนึ่งเครื่อง ทำงาน local first; เปิดสู่อินเทอร์เน็ตผ่าน Cloudflare Tunnel พร้อม authentication

สถานะ: **โครงตั้งต้นเท่านั้น ยังไม่มีโค้ด**

## เอกสาร
- สถาปัตยกรรม: docs/architecture/mvp.md
- หน้าจอ: docs/design/wireframe.md
- ข้อตกลงการทำงาน: CLAUDE.md
- สิ่งที่ต้องยืนยันบน Pi: docs/hardware-checklist.md

## โครง repo
```text
apps/api/        FastAPI + sensor + analysis + SQLite
apps/web/        dashboard (static)
ml/              ฝึกโมเดลบนคอมพิวเตอร์, export ONNX
contracts/       openapi.yaml, features.md, db-schema.sql
tools/           provision-device.py (เครื่องพัฒนาเท่านั้น)
infrastructure/  docker-compose.yml, host/ (systemd, nmcli, I2C)
scripts/         check-secrets.sh, backup.sh (อนาคต)
docs/            architecture, design, decisions
```

## วิธีรัน (อนาคต)
```text
cp .env.example .env     # กรอกค่าบนอุปกรณ์เท่านั้น ห้าม commit
make dev | make test | make lint | make build-arm64 | make check-secrets
docker compose -f infrastructure/docker-compose.yml up -d
```
ตอนนี้ target ใน Makefile เป็น placeholder (ยกเว้น check-secrets)
