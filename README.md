![TRACE • XAUUSD research for macOS](docs/images/trace.svg)

# TRACE

**English** · [Tiếng Việt](#tiếng-việt)

**TRACE is a macOS research workspace for XAUUSD.** It reads quotes from MetaTrader 5, tests strategies against historical data and records the outcome of each decision. The language menu switches core controls between Vietnamese, English, Spanish, Simplified Chinese and Japanese. Some detailed messages remain in Vietnamese. You can monitor all five timeframes and choose which ones may send orders to a Demo account.

[Setup in English](docs/EN.md) · [Installation](docs/INSTALL.md) · [Architecture](docs/ARCHITECTURE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) · [Changelog](CHANGELOG.md) · [Apache 2.0](LICENSE)

> **Demo orders only.** Build 2321 supports XAUUSD trading on USD-denominated Exness MT5 Demo accounts. Direct learning is available only on Exness-MT5Trial14. Simulations and Demo results do not predict future returns. External AI services may charge for usage.

![AI activity dashboard in an isolated test session](docs/images/activity.png)

*Each timeframe has its own status. Demo order entry is off in this test session.*

**New in 2321** · Closing a TRACE position manually on Trial14 hedging excludes it from AI results. TRACE checks the fill before resuming. [Manual exits and upgrades](docs/EXECUTION.md#manual-exits-in-2321)

**New in 2320** · TraceReader 23.20 follows the active MT5 login. Real accounts and unsupported Demo accounts show a read-only summary. Switching accounts never transfers trading permissions. [Upgrade and switch accounts](docs/EN.md#switching-mt5-accounts)

**New in 2319** · Before restoring an approved Demo session after an M1 tick count changes, TRACE saves the original candle and checks two fresh reads of MT5 history. [Recovery checks](CHANGELOG.md)

**New in 2318** · Independent orders on Trial14 hedging can coexist with one TRACE position. [Ownership and account limits](docs/EXECUTION.md)

**Reconnect in 2317** · After MT5 reconnects, TRACE discards stale signals. If a position was open during the interruption, TRACE waits for it to close and checks the trade history with TraceGuard 23.17 before considering a new entry. [When trading can resume](docs/EXECUTION.md)

## Quick start

Use an Apple Silicon Mac running macOS 13 or later with Xcode Command Line Tools, Node.js and [MT5 for Mac](https://www.metatrader5.com/en/terminal/help/start_advanced/install_mac). Open MT5 and sign in to a Demo account. Then run the following commands in Terminal.

```sh
git clone https://github.com/thanh27592/TRACE.git
cd TRACE
./TRACE.command
```

On first launch, TRACE builds the app and runs its tests. Follow the [MT5 setup guide](docs/EN.md#quick-start) to check services, data and AI before enabling Demo orders. Never run two instances of TRACE against the same account at the same time.

## Choose what each timeframe can do

| Task | Research only | Demo approved |
| --- | --- | --- |
| Read ticks and build M1, M5, M15, M30 and H1 bars | Yes | Yes |
| Analyze signals, test formulas and simulate trades | When AI and data are available | Same as research |
| Send new orders through TraceGuard | Off | Only on approved timeframes after all checks pass |
| Record outcomes | Simulation ledger | Demo fills recorded separately |

Run **Ollama** locally, sign in to **ChatGPT**, or use an **OpenAI, Claude, DeepSeek or Gemini** API key. [Compare provider options and costs in Vietnamese](docs/INSTALL.md#chọn-ai).

## Support TRACE

If TRACE helps your research, you can support its development through [Ko-fi](https://ko-fi.com/thanh2705) · [Donate.io.vn](https://donate.io.vn/nguyen-phuoc-thanh).

## For developers

The current app lives in [apps/mt5](apps/mt5). The [architecture guide](docs/ARCHITECTURE.md) describes the current app and earlier research code. Before submitting changes, read the [contribution guide](CONTRIBUTING.md), [security policy](SECURITY.md) and [code of conduct](CODE_OF_CONDUCT.md).

TRACE source code is licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for third-party acknowledgments. The repository excludes account data, private market history, AI models and MT5 software.

---

## Tiếng Việt

[English ↑](#trace)

**Phòng nghiên cứu XAUUSD trên macOS.** Nút ngôn ngữ chuyển các mục chính giữa tiếng Việt, Anh, Tây Ban Nha, Trung giản thể và Nhật. Một số thông báo chi tiết vẫn dùng tiếng Việt. TRACE đọc báo giá từ MetaTrader 5, thử công thức trên dữ liệu lịch sử và ghi nhận kết quả từng quyết định. Bạn có thể theo dõi cả năm khung thời gian và chọn riêng khung được phép gửi lệnh đến tài khoản Demo.

[Cài đặt](docs/INSTALL.md) · [Cách hoạt động](docs/ARCHITECTURE.md) · [Chẩn đoán](docs/TROUBLESHOOTING.md) · [Thay đổi](CHANGELOG.md) · [Apache 2.0](LICENSE)

**Điểm mới của 2321** · Khi anh đóng tay vị thế TRACE trên Trial14 hedging, TRACE loại lệnh đó khỏi kết quả AI và đối chiếu khớp lệnh trước khi tiếp tục. [Đóng tay và nâng cấp](docs/EXECUTION.md#đóng-tay-trên-2321)

**Điểm mới của 2320** · TraceReader 23.20 tự nhận tài khoản đang đăng nhập MT5. Với tài khoản Real và Demo ngoài phạm vi hỗ trợ, TRACE chỉ hiển thị thông tin. Quyền giao dịch không chuyển theo tài khoản. [Cập nhật và đổi tài khoản](docs/INSTALL.md#đổi-tài-khoản-mt5)

**Điểm mới của 2319** · Khi số tick của nến M1 thay đổi, TRACE lưu nến gốc và đối chiếu hai lần đọc lịch sử MT5 trước khi khôi phục phiên Demo đã được phép. [Các bước kiểm tra](CHANGELOG.md)

**Điểm mới của 2318** · Trên Trial14 hedging, TRACE vẫn mở và giữ một vị thế riêng khi có lệnh ngoài độc lập. [Quyền quản lý và giới hạn vốn](docs/EXECUTION.md#tiếng-việt)

**Kết nối lại trên 2317** · Khi MT5 kết nối lại, TRACE bỏ tín hiệu cũ. Nếu có vị thế lúc mất kết nối, TRACE chờ vị thế đóng và đối chiếu lịch sử với TraceGuard 23.17 trước khi xét lệnh mới. [Điều kiện để tiếp tục giao dịch](docs/EXECUTION.md#tiếng-việt)

> **Chỉ dùng tiền ảo.** Bản 2321 hỗ trợ giao dịch XAUUSD trên Exness MT5 Demo USD. Chế độ học trực tiếp giới hạn ở Exness-MT5Trial14. Kết quả mô phỏng và Demo không dự báo lợi nhuận. Dịch vụ AI bên ngoài có thể phát sinh chi phí.

![Màn hình Hoạt động AI trên dữ liệu kiểm thử cách ly](docs/images/activity.png)

*Ảnh từ bản kiểm thử cách ly. Mỗi khung có trạng thái riêng. Ô Vào lệnh Demo đang tắt.*

### Bắt đầu

Chuẩn bị Mac Apple Silicon chạy macOS 13 trở lên, Xcode Command Line Tools, Node.js và [MT5 cho Mac](https://www.metatrader5.com/en/terminal/help/start_advanced/install_mac). Mở MT5 một lần và đăng nhập tài khoản Demo. Sau đó chạy các lệnh sau trong Terminal.

```sh
git clone https://github.com/thanh27592/TRACE.git
cd TRACE
./TRACE.command
```

Lần đầu TRACE dựng ứng dụng và chạy kiểm thử. Làm theo [hướng dẫn MT5](docs/INSTALL.md) để kiểm tra dịch vụ, dữ liệu và AI trước khi cho phép giao dịch. Không dùng cùng một tài khoản để chạy đồng thời hai bản TRACE.

### Chọn phạm vi hoạt động

| Tác vụ | Khi chỉ nghiên cứu | Khi đã duyệt Demo |
| --- | --- | --- |
| Đọc tick, ghép nến M1, M5, M15, M30 và H1 | Có | Có |
| Phân tích tín hiệu, nghiên cứu công thức, ghi sổ ảo | Khi AI và dữ liệu sẵn sàng | Như khi nghiên cứu |
| Gửi lệnh mở mới qua TraceGuard | Tắt | Chỉ khung được duyệt, khi đủ điều kiện |
| Ghi kết quả | Sổ mô phỏng | Tách riêng kết quả khớp Demo |

Có thể chạy **Ollama** trên máy, đăng nhập **ChatGPT** hoặc dùng khóa API của **OpenAI, Claude, DeepSeek, Gemini**. [So sánh cách kết nối và chi phí](docs/INSTALL.md#chọn-ai).

### Ủng hộ TRACE

Nếu TRACE hữu ích cho việc nghiên cứu của bạn, bạn có thể ủng hộ dự án qua [Ko-fi](https://ko-fi.com/thanh2705) · [Donate.io.vn](https://donate.io.vn/nguyen-phuoc-thanh).

### Dành cho người phát triển

Mã đang dùng nằm trong [apps/mt5](apps/mt5). Xem [kiến trúc](docs/ARCHITECTURE.md) để phân biệt ứng dụng hiện tại và mã nghiên cứu trước đây. Đọc [cách kiểm thử và đóng góp](CONTRIBUTING.md#tiếng-việt), [bảo mật](SECURITY.md#tiếng-việt) và [quy tắc cộng đồng](CODE_OF_CONDUCT.md#tiếng-việt) trước khi gửi thay đổi.

Mã nguồn TRACE dùng [Apache License 2.0](LICENSE). [NOTICE](NOTICE) ghi nhận thành phần bên thứ ba. Kho mã không kèm dữ liệu tài khoản, lịch sử thị trường riêng, mô hình AI hay phần mềm MT5.
