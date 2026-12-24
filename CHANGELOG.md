# Changelog · Lịch sử thay đổi

## 2317 · 24/12/2026

**English**

- TRACE discards entry requests from before an MT5 disconnect. It checks the session and waits for fresh quotes.
- TraceGuard 23.17 can clear a connection lock after a single completed Demo trade when both sides verify the history and risk limits. Missing evidence can still require review. Emergency stops remain in effect. [Recovery checks](docs/EXECUTION.md)

**Tiếng Việt**

- TRACE bỏ yêu cầu mở lệnh có từ trước lúc MT5 mất kết nối, kiểm tra đúng phiên và chờ báo giá mới.
- TraceGuard 23.17 có thể gỡ khóa kết nối sau khi một lệnh Demo đóng và hai bên xác minh lịch sử cùng các giới hạn rủi ro. Thiếu bằng chứng vẫn có thể cần kiểm tra riêng. Dừng khẩn cấp vẫn có hiệu lực. [Điều kiện khôi phục](docs/EXECUTION.md#tiếng-việt)

## 2316 · 24/12/2026

- TraceGuard 23.16 checks price direction, permits one full recheck before sending and reports MT5 timings. See [execution details](docs/EXECUTION.md).
- Reconcile protective exits without an order ticket only when the deal, position history and original Demo decision match.
- Added five languages for core controls and feedback from settled simulated misses.
- TraceGuard 23.16 phân biệt giá có lợi và bất lợi, cho phép kiểm tra lại một lần trước khi gửi và ghi thời gian MT5. Xem [chi tiết](docs/EXECUTION.md#tiếng-việt).
- Đối chiếu lần đóng bảo vệ thiếu mã lệnh khi khớp mã giao dịch, lịch sử vị thế và quyết định Demo gốc.
- Thêm năm ngôn ngữ cho các điều khiển chính và bổ sung bài học từ mô phỏng đã kết thúc khi lệnh bị từ chối.

## 2315 · 24/12/2026

- Tách lựa chọn Ollama, đăng nhập ChatGPT và khóa API OpenAI, Claude, DeepSeek, Gemini.
- Theo dõi ngân sách và quyền chia sẻ riêng theo dịch vụ.
- Bổ sung tài liệu cài đặt, kiểm thử, bảo mật và giấy phép cho bản mã nguồn đầu tiên trên GitHub.

## 2314 · 24/12/2026

- TraceGuard 23.14 phản hồi lý do từ chối và giá đã kiểm tra khi có dữ liệu.
- Hỗ trợ chuẩn bị thành phần MT5 còn thiếu trên máy mới. Đối chiếu diễn giải của AI với số mẫu thực tế.

## 2313 · 24/12/2026

- Tách phạm vi nghiên cứu và quyền vào lệnh. Khung bỏ chọn Demo vẫn có thể phân tích, thử công thức, mô phỏng và ghi bài học.
