# Triển khai server & phát client cho mọi người

Server là FastAPI + SQLite. Client là ứng dụng desktop Windows (pywebview + React).
Kế hoạch đã chốt: deploy server lên **PaaS**, quản lý người dùng bằng **key client tạo tay ở `/admin`**, phát client qua **bộ cài Setup.exe**.

> **Miễn phí thật sự:** các PaaS (Render/Railway/Fly.io) đều có giới hạn free làm hỏng quy trình chạy nền dài (server ngủ, không có ổ đĩa bền). Muốn $0 mà server chạy liên tục và giữ dữ liệu, dùng **Oracle Cloud Always Free** — xem **mục 6**. Render free (mục 5) chỉ hợp để thử giao diện, không để sản xuất.

---

## 1. Deploy server lên PaaS

Các file đã có sẵn trong `server/`: `Dockerfile`, `docker-compose.yml`, `.dockerignore`.
Hướng dẫn chi tiết theo từng bước cho Render ở **mục 5**, cho Oracle Cloud (free) ở **mục 6**.

Cần một dịch vụ chạy được **container + volume bền** (Render, Railway, Fly.io, VPS có Docker…).
Không dùng nền tảng serverless thuần vì các job tạo video chạy nền rất lâu.

### Biến môi trường đặt trên nền tảng

| Biến | Ghi chú |
|------|---------|
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Trợ lý AI |
| `ELEVENLABS_API_KEY`, `ELEVENLABS_MODEL` | Lồng tiếng |
| `KLING_BASE_URL`, `KLING_API_KEY` | Key Kling đầu tiên (nhập vào DB lần chạy đầu) |
| `STUDIO_TOKEN` | Key client mặc định ban đầu |
| `PUBLIC_URL` | vd. `https://api.ten-mien-cua-ban` — để cookie admin dùng `Secure` |
| `STUDIO_HOST` | `0.0.0.0` |
| `STUDIO_DATA_DIR` | `/app/data/runs` |

### Volume

Mount một volume bền vào **`/app/data`**. Thư mục này chứa `admin.sqlite3` (key + usage) và các lượt chạy.
Mất volume = mất key client và lịch sử.

### Cổng

Container lắng nghe `8787`. Nền tảng sẽ cấp tên miền HTTPS công khai cho cổng này.

### Kiểm tra sau khi deploy

Mở `https://<ten-mien>/health` → phải trả `{"ok": true, ...}`.
Mở `https://<ten-mien>/admin` → tạo tài khoản admin (mật khẩu ≥ 12 ký tự), thêm key Kling, tạo key client.

### Chạy bằng Docker cục bộ (thử trước khi deploy)

```bat
cd server
copy .env.example .env
:: điền key vào .env
docker compose up -d --build
```

---

## 2. Cấp quyền cho người dùng

Vì chọn quản lý bằng key tay:

1. Vào `https://<ten-mien>/admin` → tab **Key API bên thứ ba**: thêm key Kling.
2. Tab **Key client**: tạo một key cho mỗi người dùng, gắn với key Kling.
3. Sao chép key client ngay (chỉ hiện một lần) rồi gửi riêng cho từng người.
4. Theo dõi usage / thu hồi key ở cùng trang khi cần.

---

## 3. Phát client cho mọi người

Người dùng chỉ cần bộ cài, không cần Python/Node.js.

### Build bộ cài

Trên máy Windows phát triển:

```bat
cd client
build.bat
```

Kết quả: `client\dist\StudioChuoiShot-Setup.exe`.

Yêu cầu máy build: Python 3.10+, Node.js 20+; Inno Setup 6 (script tự cài qua winget nếu thiếu).

### Phát cho người dùng

- Tải file Setup lên Google Drive / GitHub Releases / trang tải của bạn.
- Gửi link + hướng dẫn: cài Setup → mở app → **Kết nối máy chủ** với URL `https://<ten-mien>` và key client của họ.
- Máy người dùng cần Microsoft Edge WebView2 Runtime (Windows 10/11 thường có sẵn).

### Lưu ý khi phát hành

- Setup hiện **chưa ký số** nên SmartScreen có thể hỏi "Run anyway". Muốn hết cảnh báo phải mua chứng chỉ code-signing.
- Mỗi người dùng cần key client riêng; không chia sẻ chung một key.

---

## 5. Hướng dẫn từng bước (Render)

### Bước 0 — Đưa code lên GitHub

Thư mục hiện tại chưa phải git repo. Chạy một lần trong `C:\tools_videoAI_viettu`:

```bat
git init
git add .
git commit -m "Initial commit"
```

Tạo repo trống trên GitHub (không đẩy kèm README), rồi:

```bat
git remote add origin https://github.com/<tai-khoan>/<ten-repo>.git
git branch -M main
git push -u origin main
```

Kiểm tra `.gitignore` **không** đẩy lên: `.env`, `data/`, `*.sqlite3`, `.venv`, `node_modules`, `dist` của client. File `.gitignore` hiện tại đã loại `.venv`, `.env`, `server/data/`, `node_modules` và `dist` nên không có gì nhạy cảm bị đẩy lên.

### Bước 1 — Tạo Web Service trên Render

1. Đăng nhập https://dashboard.render.com → **New** → **Web Service**.
2. Chọn **Build and deploy from a Git repository** → nối GitHub → chọn repo vừa tạo.
3. Cấu hình:
   - **Root Directory**: `server`
   - **Language / Environment**: `Docker`
   - **Dockerfile Path**: `server/Dockerfile` (hoặc `Dockerfile` tính từ root `server`)
   - **Region**: Singapore (gần Việt Nam nhất)
   - **Instance Type**: gói rẻ nhất đủ chạy (Starter trở lên; gói Free sẽ ngủ sau vài phút và **mất dữ liệu tạm**)
4. **Create Web Service**.

Render sẽ build image và cấp cho bạn một địa chỉ dạng `https://<ten>.onrender.com`.

### Bước 2 — Thêm biến môi trường

Trong service → tab **Environment** → **Add Environment Variable**:

| Key | Value |
|-----|-------|
| `GEMINI_API_KEY` | key Gemini của bạn |
| `GEMINI_MODEL` | `gemini-3.8-flash` |
| `ELEVENLABS_API_KEY` | key ElevenLabs |
| `ELEVENLABS_MODEL` | `eleven_multilingual_v2` |
| `KLING_BASE_URL` | `https://klinggiare.com` |
| `KLING_API_KEY` | key Kling đầu tiên |
| `STUDIO_TOKEN` | một chuỗi bí mật (key client mặc định) |
| `PUBLIC_URL` | `https://<ten>.onrender.com` |
| `STUDIO_DATA_DIR` | `/app/data/runs` |

`STUDIO_HOST` và `STUDIO_PORT` đã có sẵn trong Dockerfile (`0.0.0.0`, `8787`).
Lưu lại → Render tự build và deploy lại.

### Bước 3 — Gắn ổ đĩa bền (Persistent Disk)

1. Service → **Disks** → **Add Disk**.
2. **Name**: `studio-data`, **Mount Path**: `/app/data`, **Size**: 1 GB là đủ lúc đầu.
3. Lưu → Render deploy lại.

Không có bước này, mỗi lần deploy lại key client và lịch sử sẽ **mất sạch**.

### Bước 4 — Kiểm tra server

- Mở `https://<ten>.onrender.com/health` → phải thấy `{"ok": true, ...}`.
- Nếu build lỗi, xem tab **Logs**.

### Bước 5 — Tạo tài khoản admin và key

1. Mở `https://<ten>.onrender.com/admin`.
2. Tạo tài khoản admin (mật khẩu tối thiểu 12 ký tự). Hãy lưu mật khẩu an toàn.
3. Tab **Key API bên thứ ba** → thêm key Kling (nếu chưa tự nhập từ `.env`).
4. Tab **Key client** → **Tạo key** cho từng người dùng, chọn key Kling đi kèm.
5. Sao chép key client ngay (chỉ hiện một lần) và gửi riêng cho từng người.

### Bước 6 — Phát client

1. Build (nếu chưa): `cd client` → `build.bat` → `client\dist\StudioChuoiShot-Setup.exe`.
2. Tải file lên Google Drive (chia sẻ "Bất kỳ ai có link") hoặc **GitHub Releases**.
3. Gửi cho người dùng kèm hướng dẫn:
   - Tải và chạy Setup (SmartScreen: **More info → Run anyway** vì chưa ký số).
   - Mở app → **Kết nối máy chủ** → URL `https://<ten>.onrender.com` + key client riêng của họ → **Lưu**.

### Bước 7 — Cập nhật về sau

- Code mới: `git push` → Render tự build/deploy lại.
- Client mới: build lại và phát bản Setup mới (chưa có tự động cập nhật).

### Sự cố thường gặp

| Hiện tượng | Nguyên nhân / cách xử lý |
|------------|--------------------------|
| `/health` trả `ready: false` | Chưa có key client/kling hoạt động trong `/admin` |
| Mất key sau khi deploy lại | Chưa gắn Persistent Disk vào `/app/data` |
| Client báo không kết nối được | Sai URL (phải có `https://`), hoặc server đang ngủ (gói Free) |
| Video tạo mãi không xong | Gói Free ngủ giữa chừng; nâng gói hoặc chạy trên VPS |
| Lỗi 401 khi gọi API | Key client sai hoặc đã bị thu hồi ở `/admin` |

---

## 6. Deploy server miễn phí: Oracle Cloud Always Free

Đây là cách $0 thật sự: một VM luôn bật, có ổ đĩa bền, không bị ngủ. Bạn tự cài Linux/Docker.

### Ưu đãi miễn phí (Arm Ampere A1)

- Tương đương **2 OCPU + 12 GB RAM** (VM.Standard.A1.Flex), có thể chia nhiều máy.
- **200 GB** dung lượng boot + block volume, **10 TB** dữ liệu ra mỗi tháng.
- Không giới hạn thời gian (Always Free), nhưng Oracle có thể thu hồi máy "idle" (7 ngày CPU/network thấp dưới 20%).

### Bước 1 — Tạo tài khoản và VM

1. Đăng ký https://cloud.oracle.com (chọn **home region** gần Việt Nam, vd. Singapore; không đổi được sau này).
2. Menu → **Compute** → **Instances** → **Create instance**.
3. Image: **Ubuntu 22.04** (Arm).
4. Shape: **Ampere → VM.Standard.A1.Flex**, đặt 2 OCPU, 12 GB RAM (hoặc ít hơn nếu hết chỗ).
5. Tải **SSH private key** về máy, giữ cẩn thận.
6. Create → chờ máy lên, ghi lại **Public IP**.

### Bước 2 — Mở cổng (Security List)

VNet của VM → **Security Lists** → **Default Security List** → **Add Ingress Rules**:
- Cho **22** (SSH) từ IP của bạn.
- Cho **80** và **443** từ `0.0.0.0/0` (để dùng HTTPS).

### Bước 3 — Kết nối SSH và cài Docker

```bat
ssh -i duong-dan-key.key ubuntu@PUBLIC_IP
```

Trên máy VM:

```bash
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
sudo usermod -aG docker $USER
exit
```

Kết nối lại (để nhận quyền docker).

### Bước 4 — Lấy code và chạy server

```bash
git clone https://github.com/<tai-khoan>/<ten-repo>.git
cd <ten-repo>/server
cp .env.example .env
nano .env      # điền GEMINI_API_KEY, ELEVENLABS_API_KEY, KLING_API_KEY, STUDIO_TOKEN, PUBLIC_URL
docker compose up -d --build
```

Dữ liệu nằm ở `server/data` (đã mount vào `/app/data`) nên deploy lại không mất key.

### Bước 5 — HTTPS miễn phí bằng Caddy

Cần một tên miền (hoặc subdomain) trỏ A record về Public IP. Trên VM:

```bash
sudo apt install -y caddy
sudo tee /etc/caddy/Caddyfile >/dev/null <<'EOF'
api.ten-mien-cua-ban {
    reverse_proxy 127.0.0.1:8787
}
EOF
sudo systemctl restart caddy
```

Caddy tự xin chứng chỉ Let's Encrypt. Đặt `PUBLIC_URL=https://api.ten-mien-cua-ban` trong `.env` rồi `docker compose up -d`.

### Bước 6 — Kiểm tra và cấp quyền

- Mở `https://api.ten-mien-cua-ban/health` → `{"ok": true, ...}`.
- Mở `https://api.ten-mien-cua-ban/admin` → tạo admin, thêm key Kling, tạo key client.
- Gửi cho người dùng URL + key client như **Bước 6** ở mục 5.

### Mẹo giữ máy không bị thu hồi do idle

Chạy service thật hoặc cron nhẹ để CPU/network không tụt dưới ngưỡng 7 ngày (server đang xử lý video thật đã đủ tải).

### So sánh nhanh

| | Oracle Always Free | Render Free | Railway Free |
|---|---|---|---|
| Luôn bật | ✅ | ❌ ngủ sau 15 phút | ❌ ngủ sau 5–10 phút |
| Ổ đĩa bền | ✅ 200 GB | ❌ (free) | 0.5 GB |
| HTTPS | Tự làm (Caddy) | ✅ sẵn | ✅ sẵn |
| Công sức | Cao hơn (tự quản Linux) | Thấp | Thấp |

