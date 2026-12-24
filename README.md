![TRACE • XAUUSD research for macOS](docs/images/trace.svg)

# TRACE

**Phòng nghiên cứu XAUUSD trên macOS.** TRACE đọc báo giá từ MetaTrader 5, thử công thức trên dữ liệu lịch sử và ghi nhận kết quả từng quyết định. Anh có thể theo dõi cả năm khung thời gian và chọn riêng khung được phép gửi lệnh đến tài khoản Demo.

[English](docs/EN.md) · [Cài đặt](docs/INSTALL.md) · [Cách hoạt động](docs/ARCHITECTURE.md) · [Chẩn đoán](docs/TROUBLESHOOTING.md) · [Thay đổi](CHANGELOG.md) · [Apache 2.0](LICENSE)

> **Chỉ dùng tiền ảo.** Bản 2315 hỗ trợ XAUUSD trên Exness MT5 Demo USD. Chế độ học trực tiếp giới hạn ở Exness-MT5Trial14. Kết quả mô phỏng và Demo không dự báo lợi nhuận. Dịch vụ AI bên ngoài có thể phát sinh chi phí.

![Màn hình Hoạt động AI trên dữ liệu kiểm thử cách ly](docs/images/activity.png)

*Ảnh từ bản kiểm thử cách ly. Mỗi khung có trạng thái riêng. Ô Vào lệnh Demo đang tắt.*

## Bắt đầu

Chuẩn bị Mac Apple Silicon chạy macOS 13 trở lên, Xcode Command Line Tools, Node.js và [MT5 cho Mac](https://www.metatrader5.com/en/terminal/help/start_advanced/install_mac). Mở MT5 một lần và đăng nhập tài khoản Demo. Sau đó chạy trong Terminal

```sh
git clone https://github.com/thanh27592/TRACE.git
cd TRACE
./TRACE.command
```

Lần đầu TRACE dựng ứng dụng và chạy kiểm thử. Làm theo [hướng dẫn MT5](docs/INSTALL.md) để kiểm tra dịch vụ, dữ liệu và AI trước khi cho phép giao dịch. Không dùng cùng một tài khoản để chạy đồng thời hai bản TRACE.

## Chọn phạm vi hoạt động

| Tác vụ | Khi chỉ nghiên cứu | Khi đã duyệt Demo |
| --- | --- | --- |
| Đọc tick, ghép nến M1, M5, M15, M30 và H1 | Có | Có |
| Phân tích tín hiệu, nghiên cứu công thức, ghi sổ ảo | Khi AI và dữ liệu sẵn sàng | Như khi nghiên cứu |
| Gửi lệnh mở mới qua TraceGuard | Tắt | Chỉ khung được duyệt, khi đủ điều kiện |
| Ghi kết quả | Sổ mô phỏng | Tách riêng kết quả khớp Demo |

Có thể chạy **Ollama** trên máy, đăng nhập **ChatGPT** hoặc dùng khóa API của **OpenAI, Claude, DeepSeek, Gemini**. [So sánh cách kết nối và chi phí](docs/INSTALL.md#chọn-ai).

## Dành cho người phát triển

Mã đang dùng nằm trong [apps/mt5](apps/mt5). Xem [kiến trúc](docs/ARCHITECTURE.md) để phân biệt ứng dụng hiện tại và mã nghiên cứu trước đây. Đọc [cách kiểm thử và đóng góp](CONTRIBUTING.md), [bảo mật](SECURITY.md) và [quy tắc cộng đồng](CODE_OF_CONDUCT.md) trước khi gửi thay đổi.

Mã nguồn TRACE dùng [Apache License 2.0](LICENSE). [NOTICE](NOTICE) ghi nhận thành phần bên thứ ba. Kho mã không kèm dữ liệu tài khoản, lịch sử thị trường riêng, mô hình AI hay phần mềm MT5.
