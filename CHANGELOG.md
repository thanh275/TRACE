# Changelog · Lịch sử thay đổi

## 2321 · 24/12/2026

**English**

- TRACE and TraceGuard 23.21 reconcile manual exits on Trial14 hedging. The affected position is excluded from Demo trade history and AI learning. Partial closes keep protection on the remaining volume.
- [Upgrade both components](docs/EXECUTION.md#manual-exits-in-2321). Account risk checks remain active. Real accounts stay read-only.

**Tiếng Việt**

- TRACE và TraceGuard 23.21 đối chiếu lượt đóng tay trên Trial14 hedging và loại vị thế đó khỏi lịch sử giao dịch Demo cùng dữ liệu học AI. Nếu đóng một phần, khối lượng còn lại vẫn được bảo vệ.
- [Cập nhật cả hai thành phần](docs/EXECUTION.md#đóng-tay-trên-2321). Giữ kiểm tra rủi ro toàn tài khoản. Tài khoản Real vẫn chỉ đọc.

## 2320 · 24/12/2026

**English**

- TraceReader 23.20 detects MT5 Demo and Real logins across brokers. A read-only summary stays separate from the approved Demo account. The reader now identifies the account in its ready signal so TRACE can reject mismatched snapshots.
- Upgrade TRACE and TraceReader together. TraceGuard 23.18 is unchanged. No real-money execution.

**Tiếng Việt**

- TraceReader 23.20 nhận diện tài khoản MT5 Demo và Real ở các sàn. Bảng chỉ đọc tách khỏi phiên Demo đã duyệt. Tín hiệu sẵn sàng có mã nhận diện để TRACE loại dữ liệu sai tài khoản.
- Cập nhật đồng thời TRACE và TraceReader. Giữ TraceGuard 23.18. Không đặt lệnh tiền thật.

## 2319 · 24/12/2026

**English**

- An approved Demo recovery can verify a revised M1 tick count against two fresh, identical MT5 history pages. TRACE saves the original bar, checks every stored tick and waits for TraceGuard to confirm the protective close. The standard build includes no incident approval.

**Tiếng Việt**

- Khi có quyền khôi phục đúng sự cố, TRACE kiểm tra số tick M1 thay đổi bằng hai lần đọc lịch sử MT5 độc lập và giống nhau. TRACE lưu nến gốc, đối chiếu từng tick đã có và chờ TraceGuard xác nhận lệnh đóng bằng SL/TP. Bản dựng mặc định không kèm quyền gỡ khóa.

## 2318 · 24/12/2026

**English**

- TraceGuard 23.18 separates independent Trial14 hedging orders from TRACE trades and identifies protective exits by position. [Limits and recovery](docs/EXECUTION.md)

**Tiếng Việt**

- TraceGuard 23.18 tách lệnh độc lập trên Trial14 hedging khỏi lệnh TRACE và nhận diện SL/TP theo mã vị thế. [Giới hạn và khôi phục](docs/EXECUTION.md#tiếng-việt)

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
