# VIMPAC

ระบบตรวจจับความผิดปกติจากการสั่นของเครื่องจักรโรงงาน บน Raspberry Pi 5 + MPU6050 (I2C) พร้อม Web Dashboard (โปรเจกต์จบมหาวิทยาลัย)
Pi หนึ่งตัวต่อเครื่องจักรหนึ่งเครื่อง ทำงาน local first; เปิดสู่อินเทอร์เน็ตผ่าน Cloudflare Tunnel พร้อม authentication

## สถานะ
| ส่วน | สถานะ |
|---|---|
| สัญญา (`contracts/`) | ครบ: openapi, db-schema, features |
| API (`apps/api`) | รันได้: auth, rate limit, audit, endpoint ตามสัญญา, เสิร์ฟหน้าเว็บ ทดสอบด้วย mock เท่านั้น |
| sensor + analysis (`apps/api/app/sensor`, `analysis`) | เขียนและทดสอบแล้วบน bus จำลอง **ยังไม่ได้ต่อเข้ากับ API** (API ใช้ตัวว่างใน `app/interfaces.py`) |
| Dashboard (`apps/web`) | รันได้บน mock data; ต่อ backend จริงได้ผ่าน `npm run dev:real` |
| เก็บข้อมูลฝึกโมเดลผ่านเว็บ (`/collect/*`, `app/collect`) | เขียนและทดสอบด้วย recorder จำลองแล้ว **ยังไม่ได้ทดสอบกับเซนเซอร์จริง** |
| วัดสด + ผลทำนาย (`/measure/*`, `app/live`, `app/models`, `ml/models`) | เขียนและทดสอบด้วย bus/นาฬิกาจำลองและโมเดลจริงแล้ว **ยังไม่ได้ทดสอบบน Pi**; รองรับ 4 คลาสแล้ว (`docs/ml-training.md`) แต่โมเดลที่ติดมายังเป็น 2 คลาสจนกว่าจะเทรนด้วยข้อมูลจริง |
| Wi-Fi / hotspot จากเว็บ (`/network/*`, `infrastructure/host`) | เขียนแล้ว **ยังไม่เคยรันบน Pi** |
| บทบาทผู้ใช้ (`user`, `super_admin`) | ใช้งานได้ ทดสอบอัตโนมัติแล้ว |
| ตัวตรวจความผิดปกติ / โมเดล (`ml/`) | ยังไม่เริ่ม |
| ทดสอบบน Pi + MPU6050 จริง | ยังไม่เคย (ดู `docs/hardware-checklist.md`) |

ข้อมูลทั้งหมดที่เห็นในหน้า dashboard ตอนนี้เป็นข้อมูลจำลอง ไม่ใช่ข้อมูลจากเซนเซอร์จริง

## เอกสาร
- **ตั้งค่า Pi หลัง git clone (hotspot, `vimpac.local`, autorun): `docs/pi-setup.md`**
- สถาปัตยกรรม: `docs/architecture/mvp.md` · หน้าจอ: `docs/design/wireframe.md`
- ข้อตกลงการทำงาน: `CLAUDE.md` · การตัดสินใจ: `docs/decisions/`
- สิ่งที่ต้องยืนยันบน Pi: `docs/hardware-checklist.md` · รายงานตรวจสอบ: `docs/reviews/`
- Docker, quick tunnel, บริการฝั่ง host: `infrastructure/README.md`, `infrastructure/host/README.md`

## โครง repo
```text
apps/api/        FastAPI + sensor + analysis + SQLite
apps/web/        dashboard (React + Vite + TypeScript, build เป็น static)
ml/              ฝึกโมเดลบนคอมพิวเตอร์, export ONNX
contracts/       openapi.yaml, features.md, db-schema.sql
tools/           provision-device.py (เครื่องพัฒนาเท่านั้น)
infrastructure/  docker-compose*.yml, host/ (systemd, nmcli, I2C)
scripts/         check-secrets.sh, quick-tunnel.sh และ test ของสคริปต์
docs/            architecture, design, decisions, reviews
```

## สิ่งที่ต้องมี
- Python 3.11+ และ Node.js (build/test ฝั่งเว็บ; Pi ไม่ต้องมี Node เพราะ image build เว็บไว้แล้ว)
- Docker (+ Compose 2.24 ขึ้นไป) ถ้าจะรันแบบ container
- bash (Git Bash บน Windows) สำหรับสคริปต์ใน `scripts/` และ `make test`

คำสั่งด้านล่างเป็น bash ถ้าใช้ PowerShell ให้ตั้งตัวแปรด้วย `$env:ชื่อ="ค่า"` แทน `ชื่อ=ค่า คำสั่ง`

## วิธีรันตอนพัฒนา (ไม่ต้อง build Docker)

### A. เฉพาะหน้าเว็บ บนข้อมูลจำลอง (เร็วที่สุด)
```bash
cd apps/web
npm ci
npm run dev        # เปิด http://localhost:5173  ล็อกอิน demo / demo1234 (ใช้ได้เฉพาะโหมด mock)
```
มีตัวเลือกสถานการณ์มุมซ้ายล่าง หรือใส่ `/?scenario=anomaly` (ค่าที่ใช้ได้: normal, watch, anomaly, offline, no_data, time_unsynced)

### B. หน้าเว็บ + API จริง (dev loop เต็ม)
เทอร์มินัล 1 — API:
```bash
cd apps/api
pip install -r requirements-dev.txt
mkdir -p data
VIMPAC_DB_PATH=./data/dev.db \
VIMPAC_HOST=127.0.0.1 \
VIMPAC_ALLOWED_ORIGINS=http://localhost:5173 \
VIMPAC_COOKIE_SECURE=false \
python -m app.main                       # ฟังที่ http://127.0.0.1:8000
```
เทอร์มินัล 2 — สร้างผู้ใช้คนแรก (ถามรหัสผ่านแบบซ่อน ต้องรันในเทอร์มินัลจริง ไม่ใช่ช่องที่ไม่มี TTY):
```bash
cd apps/api
VIMPAC_DB_PATH=./data/dev.db python -m app.manage create-user <ชื่อ>
```
เทอร์มินัล 3 — เว็บ:
```bash
cd apps/web
npm run dev:real                         # http://localhost:5173 ส่ง /api ไป http://localhost:8000
```
- `VIMPAC_COOKIE_SECURE=false` ใช้เฉพาะตอนพัฒนาบน http ในเครื่อง ห้ามใช้ตอนเปิดสู่อินเทอร์เน็ต
- ต้องตั้ง `VIMPAC_ALLOWED_ORIGINS` ให้ตรงกับ origin ที่เบราว์เซอร์ใช้เป๊ะ ๆ ไม่งั้นทุกคำขอที่เปลี่ยนสถานะ (รวมล็อกอิน) ตอบ 403 `forbidden_origin` (ADR 0004)
- ชื่อผู้ใช้ 3–32 ตัว (ตัวอักษร ตัวเลข `.` `_` `-`) รหัสผ่าน 10–128 ตัว
- ตอนนี้ยังไม่มีข้อมูลเซนเซอร์ใน API (ใช้ตัวว่าง) หน้า Live และคะแนนจึงยังว่างในโหมดนี้

### C. API เสิร์ฟหน้าเว็บที่ build แล้ว (URL เดียว)
```bash
cd apps/web && npm ci && npm run build        # ได้ apps/web/dist
cd ../api
VIMPAC_WEB_DIR=../web/dist \
VIMPAC_DB_PATH=./data/dev.db VIMPAC_HOST=127.0.0.1 \
VIMPAC_ALLOWED_ORIGINS=http://localhost:8000 VIMPAC_COOKIE_SECURE=false \
python -m app.main                            # เปิด http://localhost:8000
```
ไฟล์หน้าเว็บ (index.html และ assets) เสิร์ฟโดยไม่ต้องล็อกอินโดยตั้งใจ เพราะหน้า login ต้องโหลดได้ก่อน ที่เหลือใต้ `/api/v1` ต้องมี session (ดู `docs/decisions/0008-serve-web-from-api.md`)

## วิธีรันแบบ Docker บนเครื่อง dev (ไม่มีเซนเซอร์)
compose ผูกอุปกรณ์ `/dev/i2c-1` ของ Pi จึงต้องใช้ไฟล์ override `docker-compose.no-sensor.yml` บนเครื่องที่ไม่มีอุปกรณ์นั้น (ใช้กับ dev/demo เท่านั้น ห้ามใช้บน Pi) ไฟล์หลักต้องการตัวแปร `CLOUDFLARED_TUNNEL_TOKEN` เสมอ แม้ไม่ได้เปิด tunnel ให้ใส่ค่าชั่วคราวที่ไม่ใช่ secret:
```bash
export CLOUDFLARED_TUNNEL_TOKEN=unused-placeholder
F="-f infrastructure/docker-compose.yml -f infrastructure/docker-compose.no-sensor.yml"
docker compose $F build app
docker compose $F up -d app                   # ฟังที่ 127.0.0.1:8000 เท่านั้น
docker exec -it infrastructure-app-1 python -m app.manage create-user <ชื่อ>
docker compose $F down                        # เพิ่ม -v ถ้าจะลบข้อมูล (ผู้ใช้ ฐานข้อมูล)
```
- ถ้า `docker exec -it` ขึ้นว่า "not a TTY" ให้รันใน PowerShell/เทอร์มินัลปกติ
- container เป็น read-only และไม่ผูกซอร์ส ต้อง `build` ใหม่ทุกครั้งที่แก้โค้ด
- คำสั่งจัดการบัญชีอื่น: `python -m app.manage unlock|revoke-sessions|set-password <ชื่อ>`
- เข้าผ่าน `http://127.0.0.1:8000` จะล็อกอินไม่ได้ในค่าเริ่มต้น เพราะ cookie เป็น Secure และ origin ต้องตั้งก่อน (ดูหัวข้อปัญหาที่พบบ่อย)

## เปิดดูผ่านอินเทอร์เน็ตชั่วคราว (quick tunnel)
ให้ URL แบบ `https://<คำสุ่ม>.trycloudflare.com` ไม่ต้องมี domain หรือบัญชี Cloudflare:
```bash
# ต้องสร้างผู้ใช้ก่อน (ขั้นตอนด้านบน)  จากนั้น:
VIMPAC_NO_SENSOR=1 make quick-tunnel-up      # เปิด + พิมพ์ URL (ติดต่อ Cloudflare)
VIMPAC_NO_SENSOR=1 bash scripts/quick-tunnel.sh url    # พิมพ์ URL ซ้ำ
VIMPAC_NO_SENSOR=1 make quick-tunnel-down    # ปิด
```
คำเตือน: เป็นการเปิดระบบสู่อินเทอร์เน็ตจริง ไม่มี Cloudflare Access ด่านเดียวคือรหัสผ่าน ใช้เฉพาะตอนมีคนดูแล รหัสผ่านยาวสุ่ม 12 ตัวขึ้นไป และปิดเมื่อเลิกใช้ (`docs/reviews/2026-11-28-integration-review.md`) URL เปลี่ยนทุกครั้งที่เริ่มใหม่ และยังไม่เคยยืนยันว่า WebSocket หน้า Live ผ่าน quick tunnel ได้

## ทดสอบและตรวจคุณภาพ
```bash
make test              # unittest ของ tools, test ของสคริปต์, pytest (apps/api), vitest (apps/web ถ้ามี node_modules)
make lint              # ruff check + ruff format --check (apps/api)
make check-secrets     # สแกนหา secret ใน working tree
make compose-config    # ตรวจ compose ด้วยค่าปลอม ไม่ใช้เครือข่าย
make build-arm64       # build image arm64 (ต้องมี buildx; ผ่าน QEMU บนเครื่องที่ไม่ใช่ arm64 จึงช้า)
```
ถ้าเครื่องไม่มี `make` (เช่น Windows) รันคำสั่งข้างในแต่ละ target ตามที่เขียนใน `Makefile` ตรง ๆ ได้

## เริ่มใช้งานบน Pi แบบง่ายที่สุด (เก็บข้อมูล → เทรน → ทำนาย)
ภาพรวม: **Pi เก็บข้อมูล → เครื่องคอมเทรนโมเดล → ส่งโมเดลกลับไป Pi** (ส่วนที่ยังไม่ได้ลองบน Pi จริงอยู่ท้ายหัวข้อ)

### ขั้นที่ 1 ติดตั้งบน Pi (ทำครั้งเดียว)
```bash
git clone https://github.com/17punchisama/VIMPAC.git
cd VIMPAC/apps/api
python3 -m venv .venv
source .venv/bin/activate
pip install numpy smbus2
bash ../../infrastructure/host/enable-i2c.sh     # เปิด I2C แล้วรีบูตถ้าสคริปต์บอกให้รีบูต
```
ต้องหยุดโปรแกรมเก่า (`webapp.py`) ก่อนเก็บข้อมูลทุกครั้ง เพราะสองโปรแกรมอ่านเซนเซอร์ตัวเดียวกันพร้อมกันไม่ได้ ดูชื่อ service ด้วย `systemctl list-units --type=service | grep -i webapp` แล้ว `sudo systemctl stop <ชื่อ>` เก็บเสร็จค่อย `start` คืน

### ขั้นที่ 2 เก็บข้อมูลบน Pi
```bash
cd ~/VIMPAC/prototype
source ../apps/api/.venv/bin/activate

# 1) ตั้งค่า noise ของเซนเซอร์ (ปิดมอเตอร์ วางเซนเซอร์นิ่ง ๆ) ทำครั้งเดียวต่อการติดตั้ง
python collect_data.py --label noise --duration 30 --yes

# 2) เก็บข้อมูลจริง เปลี่ยน --label ตามสภาพเครื่อง (normal = ปกติ ส่วนอย่างอื่น = ผิดปกติ)
python collect_data.py --label normal    --duration 30 --out run1.csv --yes
python collect_data.py --label unbalance --duration 30 --out run1.csv --yes
```
- สคริปต์ให้วางเซนเซอร์นิ่ง 3 วินาทีก่อนเริ่ม (calibrate) แล้วบันทึกตามเวลาที่ตั้ง ข้อมูลต่อท้ายไฟล์ `.csv` เดิมเสมอ
- ถ้าขึ้น `[REJECTED]` แปลว่าข้อมูลไม่ดีพอจึงไม่บันทึก ให้ลองใหม่ หรือลอง `--fifo` หรือตั้ง I2C เป็น 400 kHz ตามข้อความที่แสดง
- เก็บให้ครบหลายรอบต่อแต่ละสภาพ (อย่างน้อย 5–10 รอบ ต่างวัน ต่างโหลด) ยิ่งหลากหลายโมเดลยิ่งเชื่อถือได้
- ไฟล์ `<ชื่อ>.csv.meta.jsonl` เก็บคุณภาพของแต่ละรอบ (rate จริง, อ่านพลาดกี่ครั้ง) ใช้เช็คย้อนหลังได้

### ขั้นที่ 3 เทรนบนเครื่องคอม (ไม่ใช่บน Pi)
```bash
scp <user>@<ip ของ Pi>:~/VIMPAC/prototype/*.csv ./data/      # ดึงข้อมูลมา
cd prototype
pip install numpy pandas scipy scikit-learn xgboost torch onnx onnxruntime onnxmltools
python train_all.py ./data --all      # เทรน XGBoost + 1D-CNN พร้อมกัน ได้ models/xgboost.onnx และ models/cnn1d.onnx
```
ดูตารางผลทดสอบที่พิมพ์ออกมา (เทสต์ด้วย recording ที่โมเดลไม่เคยเห็น) ถ้าแต่ละคลาสมี recording น้อยกว่า 2 รอบ สคริปต์จะเตือนว่าทดสอบไม่ได้

### ขั้นที่ 4 ทำนาย
```bash
python predict_onnx.py <ไฟล์หรือโฟลเดอร์ csv> --models models
```
จะได้ผลของ XGBoost และ 1D-CNN แยกกัน พร้อมบอกว่าตรงกันหรือไม่ และค่า RMS ของแต่ละแกน ไฟล์ `*.onnx` ไม่อยู่ใน Git ต้อง `scp` โมเดลไปไว้บน Pi เอง

### สิ่งที่ยังไม่ได้ทำ / ยังไม่ได้ลองบน Pi จริง
- ตัวเว็บ (`apps/api`) ยังไม่ได้ต่อกับเซนเซอร์และโมเดล: หน้า Live ยังว่าง จึง**ยังไม่ควรปิด `webapp.py` ถาวร**
- โหมด `--fifo`, rate จริงของเซนเซอร์ และค่า I2C ยังไม่เคยยืนยัน: ให้จดผลที่ได้ลง `docs/hardware-checklist.md`
- ขั้นตอนข้างต้นเขียนจากโค้ดใน repo ยังไม่ได้ทดสอบกับเซนเซอร์จริง

## บน Raspberry Pi
ยังไม่เคยลองบน Pi จริง ขั้นตอนต่อไปนี้มาจากไฟล์ใน repo ไม่ใช่ผลที่ทดสอบแล้ว
1. เตรียมเครื่อง: เปิด I2C (`infrastructure/host/enable-i2c.sh`) และติดตั้งบริการฝั่ง host ตาม `infrastructure/host/README.md` (ตัวควบคุม Wi-Fi ผ่าน systemd + nmcli และ rule สำหรับ `/run/vimpac`)
2. provision บน **เครื่องพัฒนา** (ไม่ใช่บน Pi): `tools/provision-device.py` ใช้ Cloudflare API token สร้าง tunnel และเขียน `.env` ของเครื่องนั้น (ค่าเริ่มต้นเป็น dry-run) Cloudflare API token ห้ามอยู่บน Pi ห้ามอยู่ใน Git บน Pi ใช้เฉพาะ tunnel token ใน `.env` (`cp .env.example .env` แล้วกรอกค่าบนอุปกรณ์ ห้าม commit)
3. สร้าง image: build ตรงบน Pi (`docker compose -f infrastructure/docker-compose.yml build app`) หรือ build arm64 บนเครื่องพัฒนาแล้วส่งไป Pi (`docker save | ssh <pi> docker load`)
4. รัน: `docker compose --env-file .env -f infrastructure/docker-compose.yml up -d` แล้วสร้างผู้ใช้ด้วย `docker compose ... exec app python -m app.manage create-user <ชื่อ>`
5. ค่าที่ต้องยืนยันบน Pi จริง (I2C address, sample rate จริง, RAM/เวลาของ argon2, สิทธิ์ socket ฯลฯ) อยู่ใน `docs/hardware-checklist.md` ห้ามเดา

## ตัวแปรสภาพแวดล้อมหลักของ API
| ตัวแปร | ความหมาย | ค่าเริ่มต้น |
|---|---|---|
| `VIMPAC_DB_PATH` | ที่เก็บ SQLite | `/data/vimpac.db` |
| `VIMPAC_HOST` / `VIMPAC_PORT` | ที่อยู่/พอร์ตที่ฟัง | `0.0.0.0` / `8000` |
| `VIMPAC_ALLOWED_ORIGINS` | origin ที่อนุญาต (คั่นด้วย `,` ตรงตัว ไม่มี wildcard) ถ้าว่างแต่ตั้ง `DEVICE_ID` จะใช้ `https://<DEVICE_ID>.vimpac.site` ถ้าไม่มีเลยจะปฏิเสธทุกคำขอที่เปลี่ยนสถานะ | ว่าง |
| `VIMPAC_COOKIE_SECURE` | `false` เฉพาะตอนพัฒนาบน http | `true` |
| `VIMPAC_WEB_DIR` | โฟลเดอร์หน้าเว็บที่ build แล้ว (ว่าง = ไม่เสิร์ฟ) | ว่าง (`/app/web` ใน image) |
| `VIMPAC_TRUSTED_PROXIES` | CIDR ของ proxy ที่เชื่อ `CF-Connecting-IP` (ว่าง = ไม่เชื่อใคร) | ว่าง (compose ตั้ง `10.89.77.0/24`) |
| `VIMPAC_TIME_SYNCED` | เวลาเครื่องตรงหรือไม่ (Pi ไม่มี RTC) | `false` |
| `VIMPAC_HASH_CONCURRENCY` | จำนวนงาน argon2 พร้อมกันสูงสุด (ใช้ RAM ราว 64 MiB ต่อครั้ง) | `2` |
ตัวแปรเกี่ยวกับ rate limit, backoff, retention และ audit ดูทั้งหมดใน `apps/api/app/core/config.py`

## ปัญหาที่พบบ่อย
- **ล็อกอินแล้ว 403 `forbidden_origin`**: `VIMPAC_ALLOWED_ORIGINS` ไม่ตรงกับ origin ที่เบราว์เซอร์ใช้ (ตรวจ scheme และพอร์ตด้วย เช่น `http://localhost:5173` ไม่เท่ากับ `http://localhost:8000`)
- **ล็อกอินบน http แล้วไม่เข้า/ไม่ติด session**: cookie เป็น Secure ตั้ง `VIMPAC_COOKIE_SECURE=false` เฉพาะตอนพัฒนาในเครื่อง
- **ล็อกอินไม่ผ่าน (401)**: รหัสผ่านไม่ตรง ตั้งใหม่ด้วย `python -m app.manage set-password <ชื่อ>` (ปิดแป้นพิมพ์ภาษาไทยก่อนพิมพ์) ล็อกอินผิดซ้ำจะถูกหน่วงเวลาเพิ่มเป็นลำดับ ปลดด้วย `unlock <ชื่อ>`
- **429 `rate_limited`**: ส่งคำขอถี่เกิน หรือมีล็อกอินรอคิวคำนวณรหัสผ่านอยู่ รอตามค่า `Retry-After`
- **`docker compose` ฟ้องว่า `CLOUDFLARED_TUNNEL_TOKEN` ขาด**: ใส่ค่าชั่วคราวตามหัวข้อ Docker บนเครื่อง dev
- **`error gathering device information ... /dev/i2c-1`**: เครื่องไม่มีอุปกรณ์ I2C ให้ใช้ไฟล์ override `docker-compose.no-sensor.yml`
