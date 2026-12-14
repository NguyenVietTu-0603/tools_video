# Server — xưởng ẩn

Trang `/admin` dùng tài khoản/mật khẩu quản trị riêng. Lần đầu mở trang sẽ tạo tài khoản admin. Quản lý key ở hai mục:

- **Key client**: tạo key ngẫu nhiên (chỉ hiện một lần), gắn với một key Kling, đổi key được gắn hoặc thu hồi.
- **Key API bên thứ ba**: thêm/sửa/tắt nhiều key Kling. Tắt một key sẽ gỡ key đó khỏi các client đang gắn.

Key và usage lưu trong SQLite tại `server/data/admin.sqlite3`. Mật khẩu admin được hash; key API Kling lưu dạng bản rõ để server gọi dịch vụ. Hãy bảo vệ file này và các bản sao lưu. Usage đếm các lần request/response API, kể cả retry; phí hiển thị mặc định là 300đ cho mỗi video tạo thành công, thay cho quote Kling và không phải đối soát hóa đơn nhà cung cấp. Giá này áp dụng cho job thành công sau khi cập nhật; số liệu cũ không tự tính lại.

Các giá trị `STUDIO_TOKEN` và `KLING_API_KEY` cũ trong `.env` được nhập vào hệ thống khi khởi tạo database để giữ tương thích. Key client gửi từ tool tiếp tục dùng Bearer token.

```bat
serve.bat
```

Quản lý: http://127.0.0.1:8787/admin  

API tool: xem `HUONG-DAN.md` ở thư mục gốc. Contract: `POST /v1/runs`, `GET /v1/runs/{id}`, `GET /v1/runs/{id}/files/{name}`.

## Gemini creative assistant

Set `GEMINI_API_KEY` and optionally `GEMINI_MODEL` in `server/.env`. The key stays on the server and is sent to Google in the `x-goog-api-key` header. The model default is `gemini-3.8-flash`. Restart the server after changing `.env`.

The versioned starter prompt is `server/ai_master_prompt.txt`; it is read for each request. Authenticated client-key endpoints:

- `POST /v1/assistant/ideas`
- `POST /v1/assistant/storyboard`
- `POST /v1/assistant/production/concepts`
- `POST /v1/assistant/production/script`
- `POST /v1/assistant/production/script/edit`
- `POST /v1/assistant/production/script/optimize`
- `POST /v1/assistant/production/reference/analyze`
- `POST /v1/assistant/production/reference/synthesize`
- `POST /v1/assistant/production/bible/{characters|environments|visual_style}/generate`
- `POST /v1/assistant/production/bible/{characters|environments}/item/regenerate`

The existing `ai_video` workflow continues to save plans locally and creates a separate transition-video project when the user applies a storyboard. Production data and version history remain in the desktop project's `production.json`; Gemini API keys are never sent to or stored in production projects.

Reference analysis sends one JPEG, PNG, or WebP image per `generateContent` request using an inline `inline_data` part. BMP references are converted to JPEG by the desktop app. The app caps the converted image at 10 MiB and 40 megapixels (original BMP files are capped at 50 MiB); these are conservative app limits, not Google's maximums. It hashes the prepared image and skips repeat analysis when the source has not changed. Synthesis and Bible generation send stored structured analysis, not the image again. Google documents inline image input with a 20 MB total request limit and recommends the Files API for larger/reused uploads; M3 intentionally avoids remote file uploads. Usage token counts are saved per analysis/synthesis/Bible version; the server does not estimate a bill because model, account tier, and current pricing can vary.

To manually test a real Gemini request, set `GEMINI_API_KEY` and (optionally) `GEMINI_MODEL` in `server/.env`, restart the server, configure the desktop app's server URL/client key, open a Production Project with an approved script, add a JPEG/PNG/WebP reference, and run **Phân tích ảnh chưa xử lý**. This sends a billable request to Google. Automated tests mock Gemini and verify the multimodal request/response contract; they do not call the live API.

References: [Gemini image understanding](https://ai.google.dev/gemini-api/docs/image-understanding), [GenerateContent API](https://ai.google.dev/api/generate-content), [Gemini 3.8 Flash model and pricing](https://aistudio.google.com/docs/models/gemini-3.8-flash).
