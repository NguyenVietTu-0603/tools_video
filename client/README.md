# Client — VideoForge AI

Ứng dụng desktop Windows để quản lý dự án video AI. Giao diện React/TypeScript chạy trong WebView2; Python tiếp tục xử lý project, file cục bộ và giao tiếp với server. Client chỉ lưu URL server và key client, không giữ key nhà cung cấp.

## Chạy và đóng gói

- Cài Python 3.10+ và Node.js 20+ trên máy phát triển.
- Chạy `run.bat` để build frontend và mở client desktop.
- Chạy `build.bat` để tạo `dist\StudioChuoiShot-Setup.exe`.
- Máy Windows cần Microsoft Edge WebView2 Runtime. Người dùng cuối không cần cài Python hoặc Node.js khi dùng bộ cài.

`ui\` chứa frontend React + TypeScript + Vite. Các component dùng Tailwind CSS và mẫu shadcn/ui; icon dùng Lucide; chuyển động dùng Motion. `studio\web_bridge.py` cung cấp cầu nối giới hạn giữa giao diện và các chức năng Python.

Hướng dẫn đủ: `../HUONG-DAN.md`
