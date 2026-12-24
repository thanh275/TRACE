# Đóng góp cho TRACE

Đề nghị mô tả lỗi bằng dữ liệu giả và chỉ ra hành vi mong đợi. Với thay đổi liên quan giao dịch, giải thích cách duy trì quyền Demo theo khung, kiểm tra phiên, dừng khẩn cấp và chống gửi lặp.

## Kiểm tra tại máy

Từ thư mục gốc, dùng Node.js và Python đi kèm Xcode Command Line Tools cho các kiểm tra nhanh

```sh
node --check apps/mt5/ui/app.js
/usr/bin/python3 -ISB tests/mt5/run.py 2314
git diff --check
```

Trên Mac Apple Silicon có MT5 và MetaEditor, kiểm tra toàn bộ bằng `/bin/bash scripts/verify-mt5.sh`. Bản QA chạy với dữ liệu cách ly, cần phiên đồ họa đang mở. Không dùng thông tin tài khoản hay khóa thật trong kiểm thử. Quy trình tự động trên GitHub chỉ kiểm tra cú pháp và một số kiểm thử độc lập, không kiểm tra broker.

## Gửi thay đổi

- Tạo nhánh từ main. Giữ mỗi yêu cầu hợp nhất tập trung vào một mục tiêu.
- Ghi lệnh kiểm thử, kết quả và phần chưa thử. Thêm kiểm thử tái hiện lỗi khi sửa hành vi.
- Kiểm tra danh sách tệp và nội dung đã chọn bằng `git diff --cached`. Không đưa bản dựng, dữ liệu thị trường riêng, lịch sử AI hoặc cấu hình vào Git.
- Chỉ gửi nội dung anh có quyền phân phối theo [Apache 2.0](LICENSE). Đọc [hướng dẫn bảo mật](SECURITY.md) khi phát hiện thông tin nhạy cảm.
