# Contributing to TRACE

**English** · [Tiếng Việt](#tiếng-việt)

Use synthetic data to reproduce a bug and explain what you expected to happen. For changes affecting trading, describe how the change preserves per-timeframe Demo permissions, session checks, emergency stops and protection against duplicate orders.

## Run checks locally

From the repository root, run these quick checks with Node.js and the Python interpreter supplied by Xcode Command Line Tools.

```sh
node --check apps/mt5/ui/app.js
/usr/bin/python3 -ISB tests/mt5/run.py 2314
/usr/bin/python3 -ISB tests/mt5/run.py 2317
git diff --check
```

For the full suite, run `/bin/bash scripts/verify-mt5.sh` on an Apple Silicon Mac with MT5 and MetaEditor. The QA app uses isolated fixtures and requires an active graphical session. Keep real credentials and account data out of tests. GitHub Actions checks syntax and runs selected isolated tests on Ubuntu for pushes to main and pull requests. Choose **Actions → Source checks → Run workflow** for the same checks on macOS. Neither run connects to a broker.

## Submit a change

- Create a branch from `main`. Keep each pull request focused on one goal.
- List the commands you ran, the results and anything you could not test. Include a regression test when fixing a bug.
- Review staged files and their contents with `git diff --cached`. Keep builds, private market data, AI conversations and personal settings out of Git.
- Submit only material you have the right to distribute under [Apache 2.0](LICENSE). Follow the [security policy](SECURITY.md) if you discover sensitive information.

---

## Tiếng Việt

[English ↑](#contributing-to-trace)

**Đóng góp cho TRACE**

Đề nghị mô tả lỗi bằng dữ liệu giả và chỉ ra hành vi mong đợi. Với thay đổi liên quan giao dịch, giải thích cách duy trì quyền Demo theo khung, kiểm tra phiên, dừng khẩn cấp và chống gửi lặp.

### Kiểm tra tại máy

Từ thư mục gốc, dùng Node.js và Python đi kèm Xcode Command Line Tools cho các kiểm tra nhanh.

```sh
node --check apps/mt5/ui/app.js
/usr/bin/python3 -ISB tests/mt5/run.py 2314
/usr/bin/python3 -ISB tests/mt5/run.py 2317
git diff --check
```

Trên Mac Apple Silicon có MT5 và MetaEditor, kiểm tra toàn bộ bằng `/bin/bash scripts/verify-mt5.sh`. Bản QA chạy với dữ liệu cách ly, cần phiên đồ họa đang mở. Không dùng thông tin tài khoản hay khóa thật trong kiểm thử. GitHub Actions kiểm tra cú pháp và chạy một số kiểm thử độc lập trên Ubuntu khi đẩy lên main hoặc mở pull request. Chọn **Actions → Source checks → Run workflow** để chạy cùng bộ kiểm tra trên macOS. Cả hai đều không kết nối với sàn.

### Gửi thay đổi

- Tạo nhánh từ `main`. Giữ mỗi yêu cầu hợp nhất tập trung vào một mục tiêu.
- Ghi lệnh kiểm thử, kết quả và phần chưa thử. Thêm kiểm thử tái hiện lỗi khi sửa hành vi.
- Kiểm tra danh sách tệp và nội dung đã chọn bằng `git diff --cached`. Không đưa bản dựng, dữ liệu thị trường riêng, lịch sử AI hoặc cấu hình vào Git.
- Chỉ gửi nội dung bạn có quyền phân phối theo [Apache 2.0](LICENSE). Đọc [hướng dẫn bảo mật](SECURITY.md#tiếng-việt) khi phát hiện thông tin nhạy cảm.
