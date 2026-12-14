# Hướng dẫn dùng thực tế

Hai thư mục độc lập:

- `client` — cửa sổ desktop gửi cho khách (sau này đóng gói Setup.exe).
- `server` — máy chủ của bạn: giữ key, gọi dịch vụ tạo ảnh/video, giao diện quản lý.

Khách không cần Python. Bạn cần Python 3.10+ trên **máy chạy server**.

---

## 1. Máy chủ (bạn)

1. Cài [Python](https://www.python.org/downloads/) (tick Add to PATH) và [ffmpeg](https://ffmpeg.org/) nếu muốn ghép `full.mp4`.
2. Double-click `server\serve.bat`. Mở http://127.0.0.1:8787/admin
3. Lần đầu, tạo tài khoản quản trị với mật khẩu tối thiểu 12 ký tự.
4. Vào tab **Key API bên thứ ba**, thêm một hoặc nhiều key Kling. Key được lưu trên server trong `server\data\admin.sqlite3`.
5. Vào tab **Key client**, tạo key cho từng máy/khách và chọn key API Kling muốn gắn. Sao chép key client ngay khi tạo; server chỉ lưu hash nên không thể xem lại. Có thể đổi key Kling được gắn hoặc thu hồi key client tại đây.
6. Nếu dùng trợ lý AI và chưa có `server\.env`, sao chép `server\.env.example` thành `server\.env`; nếu đã có thì chỉ thêm/cập nhật `GEMINI_API_KEY` và `GEMINI_MODEL`, không ghi đè các cấu hình khác. Khóa Gemini chỉ nằm trên server; không gửi khóa vào client hoặc chat. Master Prompt có thể chỉnh trong `server\ai_master_prompt.txt`. Khởi động lại server sau khi đổi cấu hình.
7. Tool: nút **Kết nối máy chủ** — URL (vd. `https://api-ten-mien-cua-ban`) + key client vừa tạo. Lưu `%APPDATA%\StudioChuoiShot\settings.json`.

Tắt server: đóng cửa sổ `serve.bat`. File lượt nằm `server/data/runs/`.

Các request/response đếm số lần gọi và nhận phản hồi từ API Kling, gồm cả lần retry. Phí mặc định được tính là **300đ cho mỗi video tạo thành công**; không lấy quote Kling làm phí hiển thị và đây không phải đối soát hóa đơn nhà cung cấp. Mức giá áp dụng từ khi cập nhật, lịch sử cũ không tự tính lại. Mật khẩu admin được lưu dạng hash; key API Kling được lưu dạng bản rõ trong SQLite để server có thể sử dụng. Hãy giới hạn quyền truy cập máy chủ và bảo vệ/backup `server\data\admin.sqlite3`.

Nếu đã có `STUDIO_TOKEN` và `KLING_API_KEY` trong `server\.env`, lần chạy mới sẽ nhập chúng làm key client/key API hiện có để không làm hỏng client cũ. Sau đó quản lý key tại `/admin`; các key mới không ghi vào `.env`.

Muốn máy khác trong LAN gọi được: đổi `--host 127.0.0.1` trong `serve.bat` thành `0.0.0.0` và mở firewall cổng 8787. Không làm vậy nếu chưa có TLS / mạng tin cậy — token + key nằm trên máy này.

---

## 2. Tool desktop (máy bạn thử, hoặc khách sau khi có Setup)

Thư mục `client`:

```bat
cd client
run.bat
```

Trên máy phát triển, `run.bat` cần Python 3.10+ và Node.js 20+; script build giao diện React trước khi mở ứng dụng. Cấu hình client tới `http://127.0.0.1:8787` (cùng máy) hoặc `http://IP-MAY-CHU:8787`. Client gửi lượt tới server bằng key client; key API bên thứ ba chỉ được lưu và dùng ở server.

Đóng gói gửi khách (máy Windows của bạn):

```bat
cd client
build.bat
```

File giao khách: `client\dist\StudioChuoiShot-Setup.exe`. Khách cài một lần, mở từ Start Menu. Họ không cần Python/Node.js và không nhập key nhà cung cấp. Windows cần Microsoft Edge WebView2 Runtime để chạy giao diện nhúng.

### Trợ lý AI lập kế hoạch

1. Tạo dự án workflow **Video qua trợ lý AI**, nhập chủ đề và thông số, rồi bấm **Đề xuất 3 ý tưởng**.
2. Chọn ý tưởng, chỉnh kịch bản, lập storyboard, rồi xem/sửa prompt và continuity bible.
3. **Tạo dự án sản xuất** tạo một dự án **Video chuyển cảnh** mới để dùng workflow hiện có. Ảnh đầu shot 1 và ảnh cuối mỗi shot dùng prompt đã duyệt; ảnh đầu các shot sau tự nối từ ảnh cuối shot trước.

Ý tưởng, storyboard, prompt tìm ảnh và prompt tạo ảnh/video được Gemini lập; ứng dụng chưa tự tìm hoặc tải ảnh tham chiếu từ Internet. Bản kế hoạch được lưu trên máy khách trong `ai_plan.json`. Chủ đề và kịch bản được gửi qua server tới Google Gemini; không lưu nội dung prompt ở database server. Việc ghi nhận token/chi phí Gemini trong bảng quản trị chưa có trong MVP.

---

## 3. Một lượt thật

1. `server\serve.bat` đang chạy; `/admin` đã có tài khoản admin, một key client đang hoạt động đã gắn với một key Kling đủ số dư.
2. `client\run.bat` (cần `pip install -r requirements.txt` nếu vừa thêm httpx). Kết nối máy chủ: URL + key client → Lưu.
3. Tạo dự án và chọn workflow:
   - **Video chuyển cảnh**: chọn số shot cố định khi tạo dự án; từ shot 2, ảnh đầu tự lấy ảnh cuối shot trước.
   - **Video đơn**: một video cho mỗi lượt.
   - **Video đơn song song**: chọn số video khi tạo dự án; mỗi khung video có nút chạy riêng và gửi một lượt độc lập, nên có thể chạy đồng thời.
4. Với Video đơn hoặc Video đơn song song, chọn một chế độ lúc tạo dự án: prompt; ảnh tham chiếu + prompt; ảnh đầu/cuối + prompt video; hoặc ảnh đầu/cuối + prompt chỉnh riêng từng ảnh + prompt video. Điền input tương ứng rồi chạy. Chế độ và số lượng không đổi sau khi tạo dự án.
5. Tool gửi `POST /v1/runs`, theo dõi trạng thái và tải ảnh/video về thư mục dự án. Chế độ ảnh đầu/cuối cần model có SKU hỗ trợ ảnh cuối trong bảng giá máy chủ.
6. Theo dõi `/admin` nếu lỗi. Khách chỉ thấy câu trung tính.
7. Tiếp tục lượt dở: chọn thư mục có `job.json` (có `run_id`).

---

## 4. Sản xuất YouTube bằng AI

Workflow **Sản xuất YouTube bằng AI** đi từ ý tưởng tới gói hậu kỳ (bundle cho CapCut) trong một project. Toàn bộ trạng thái lưu trong `production.json` của project, nên có thể đóng ứng dụng và tiếp tục sau.

### 4.1 Cấu trúc giai đoạn

Mỗi project đi qua các giai đoạn theo đúng thứ tự. Giai đoạn trước phải **được duyệt** thì giai đoạn sau mới mở khóa.

| # | Giai đoạn | Nội dung |
|---|-----------|----------|
| 1 | Thiết lập dự án | Chủ đề, ngôn ngữ, mô tả, khán giả, nền tảng, thời lượng, tỉ lệ khung hình, phong cách, giọng điệu, ảnh tham khảo |
| 2 | Phát triển ý tưởng | AI đề xuất nhiều concept; chọn một concept để làm kịch bản |
| 3 | Phát triển kịch bản | Tạo/nhập kịch bản theo section, sửa bằng lệnh AI (viết lại, mở rộng, rút ngắn…) |
| 4 | Phân tích tham chiếu | Phân tích ảnh tham khảo để rút ra hướng nghệ thuật |
| 5 | Visual Bible | Character/Environment/Visual Style Bible, Master Visual Prompt |
| 6 | Lập kế hoạch phân cảnh | Kịch bản + Visual Bible → Scene/Shot; mỗi Shot là một video độc lập |
| 7 | Tạo storyboard | Tạo ảnh storyboard cho từng Shot (Kling Image) |
| 8 | Chuẩn bị tài nguyên | Start/End Frame, ảnh tham chiếu, prompt cuối cùng, model, thời lượng |
| 9 | Tạo video | Đưa từng Shot vào hàng đợi tạo video, có resume và chống tạo trùng |
| 10 | Lồng tiếng & âm thanh | Voice-over ElevenLabs từ kịch bản, nhạc nền, hiệu ứng |
| 11 | Phụ đề & timeline | Ghép video + voice + phụ đề theo thứ tự thực tế; sửa phụ đề hoặc import SRT |
| 12 | Xuất bản | Tạo bundle `manifest.json`, `timeline.json`, `subtitles.srt` + media |

### 4.2 Trạng thái giai đoạn

Mỗi giai đoạn hiển thị một trạng thái: **Chưa bắt đầu**, **Đang xử lý**, **Chờ duyệt**, **Đã duyệt**, **Thất bại** hoặc **Cần xem lại**. Giai đoạn chỉ chuyển tiếp khi bạn bấm duyệt; ứng dụng không tự nhảy bước chỉ vì AI đã tạo xong nội dung.

### 4.3 Thao tác theo giai đoạn

1. **Thiết lập dự án** — Điền thông tin video, thêm ảnh tham khảo, bấm **Duyệt Project Setup**.
2. **Phát triển ý tưởng** — Bấm tạo concept, chọn một concept, rồi duyệt.
3. **Phát triển kịch bản** — Tạo kịch bản từ concept, chỉnh từng section bằng AI hoặc tay, duyệt khi hài lòng.
4. **Phân tích tham chiếu → Visual Bible** — Chạy phân tích, chỉnh các trường nghệ thuật, duyệt.
5. **Lập kế hoạch phân cảnh** — Tạo Scene/Shot bằng AI (hoặc thêm thủ công), sửa/reorder/nhân bản/xóa, tạo lại riêng một Shot bằng AI, khôi phục phiên bản cũ, rồi duyệt.
6. **Tạo storyboard** — Với từng Shot bấm **Tạo ảnh Kling**, hoặc **Thêm ảnh** để dùng ảnh có sẵn. Có thể chọn giữa nhiều phiên bản ảnh. Khi ảnh phù hợp, có thể bấm **Dùng làm Start Frame** (chỉ sau khi xác nhận). Duyệt khi mọi Shot có ảnh.
7. **Chuẩn bị tài nguyên** — Thêm Start Frame (bắt buộc), End Frame, tham chiếu nhân vật/bối cảnh; nhập prompt cuối cùng và thời lượng. Hệ thống kiểm tra kích thước/định dạng ảnh. Duyệt khi mọi Shot sẵn sàng.
8. **Tạo video** — Bấm **Tạo tất cả** hoặc tạo từng Shot. Đặt số video chạy song song. Shot đang chạy có thể **Hủy**; Shot lỗi có **Thử lại**. Nếu ứng dụng bị đóng giữa chừng, job được đánh dấu gián đoạn và có thể resume khi mở lại. Duyệt khi tất cả Shot thành công.
9. **Lồng tiếng & âm thanh** — Chọn giọng đọc (và tham số), bấm **Tạo đoạn voice từ kịch bản**, rồi tạo audio từng đoạn. Thêm nhạc nền / hiệu ứng nếu cần. Duyệt khi mọi đoạn voice đã có audio.
10. **Phụ đề & timeline** — Bấm **Tạo timeline** (dựa trên video output thực tế), **Tạo phụ đề từ kịch bản**, sửa thời điểm/nội dung từng phụ đề hoặc import SRT. Duyệt timeline.
11. **Xuất bản** — Nhập tên gói (tùy chọn), bấm **Xuất bundle**, rồi **Kiểm tra** để xác minh đủ file. Bundle nằm trong thư mục `exports/` của project và có thể import vào CapCut (timeline + SRT + media).

### 4.4 Lưu ý

- Storyboard Reference **không đồng nhất** với Start Frame/End Frame; chỉ dùng làm Start Frame khi bạn chủ động xác nhận và ảnh phù hợp.
- Mọi thao tác tạo ảnh/video/voice đều có thể lỗi và được đánh dấu rõ trên Shot/đoạn tương ứng; dữ liệu cũ không bị xóa, có thể thử lại hoặc khôi phục phiên bản trước.
- Khóa API (Kling, Gemini, ElevenLabs) chỉ nằm trên server trong `server\.env`; client không giữ khóa nhà cung cấp.
- Chưa có bước render video hoàn chỉnh (ghép thành một file): giai đoạn 11–12 tạo timeline, phụ đề và bundle để dựng ở CapCut hoặc công cụ khác.

---

## 5. Việc chưa làm

- Chưa HTTPS public, chưa nhiều user/Postgres.
- Bản Setup chưa ký số (SmartScreen có thể hỏi Run anyway).
