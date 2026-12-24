# Cài đặt TRACE trên macOS

TRACE nghiên cứu XAUUSD và hỗ trợ giao dịch bằng tiền ảo trên Exness MT5 Demo. Tắt Demo ở một khung vẫn giữ phân tích, nghiên cứu và sổ ảo của khung đó. Không chạy hai bản TRACE cùng quản lý một tài khoản.

## Cài từ mã nguồn

1. Dùng Mac Apple Silicon, macOS 13 trở lên, Xcode Command Line Tools có Swift, Clang và /usr/bin/python3, cùng Node.js. Cài [MetaTrader 5 cho Mac](https://www.metatrader5.com/en/terminal/help/start_advanced/install_mac) trong Applications theo cấu hình Wine mặc định.
2. Mở MT5 để khởi tạo dữ liệu, đăng nhập **Exness Demo USD** trong MT5 và chọn XAUUSD ở Market Watch. Thoát MT5 bình thường nếu muốn TRACE mở MT5 kèm script đọc lịch sử lần đầu. TRACE không lưu mật khẩu MT5.
3. Trong thư mục mã nguồn, chạy `./TRACE.command` hoặc mở tệp này bằng Finder. Lần đầu trình khởi chạy dựng, kiểm thử rồi mở `dist/MT5/TRACE.app`. Nếu đã có ứng dụng, trình khởi chạy dùng bản hiện có. Khi cập nhật nguồn, cần dựng lại bằng `/bin/bash scripts/build-mt5.sh --stage` và chỉ dùng `/bin/bash scripts/build-mt5.sh --install-staged` sau khi đã thoát TRACE và xác minh tài khoản trống, không có yêu cầu chờ.
4. Ở máy mới chưa có phiên giao dịch, TRACE dùng MetaEditor tại máy để biên dịch, kiểm tra và cài tệp còn thiếu vào MQL5. Hai dịch vụ TraceReader, TraceCalendar nằm trong Services và EA TraceGuard nằm trong Experts. Ứng dụng giữ nguyên tệp khác bản nếu phát hiện trùng tên. Không chép cấu hình tài khoản, lịch sử riêng hay quyền giao dịch từ máy cũ.
5. Khi cài mới hoàn toàn và MT5 chưa chạy, TRACE thử mở MT5 với [cấu hình StartUp](https://www.metatrader5.com/en/terminal/help/start_advanced/start) chạy TraceHistory trên XAUUSD M1. Đây là phiên bản script chỉ đọc của TraceReader, dùng cùng khóa để tránh hai bộ đọc. Nó dừng khi TRACE ngừng yêu cầu dữ liệu. TRACE nhận nến M1 đã đóng, tự ghép khung lớn và đọc dần lịch sử khả dụng theo giới hạn của MT5. Đợi số nến và tick tăng để xác nhận. Không suy ra kết nối chỉ từ sự có mặt của tệp EX5.
6. MT5 giữ nguyên cửa sổ đã mở. Để dịch vụ chạy lâu dài, trong **View → Navigator → Services**, chọn Refresh rồi **Add Service → Start** cho từng dịch vụ chưa có phiên. Nếu script đang giữ bộ đọc, hãy thoát TRACE khi tài khoản trống, đợi script dừng trước khi khởi chạy TraceReader. [MT5 ghi nhớ các dịch vụ đã chạy](https://www.metatrader5.com/en/terminal/help/algotrading/trade_robots_indicators). Chỉ gắn một TraceGuard lên biểu đồ XAUUSD khi muốn dùng Demo. Quyền trên MT5, lựa chọn AI, quyền tính lot và phiên Demo thuộc máy đang sử dụng. Không tự cấp quyền từ mã nguồn.

## Đổi tài khoản MT5

Đăng nhập trong MT5. Khi TraceReader 23.20 đang chạy trong cùng terminal, TRACE tự nhận tài khoản Demo hoặc Real. Thẻ chỉ đọc hiển thị máy chủ, mã rút gọn, tiền tệ, số vị thế và số lệnh chờ. Không cần báo giá XAUUSD để nhận diện. TRACE không dùng tài khoản Real làm nguồn nghiên cứu hay gửi lệnh.

![Chế độ chỉ đọc trên dữ liệu tài khoản MT5 giả lập](images/account-monitor.png)

Trước khi đổi, chờ tài khoản Demo trống và TRACE đối chiếu xong các yêu cầu. Quyền Demo gắn với nguồn ban đầu. Khi quay lại, TRACE cần dữ liệu mới và xác nhận khớp từ TraceGuard. Các khóa an toàn và lệnh dừng vẫn có hiệu lực.

**Nâng cấp** · Dựng và cài bản mới theo bước 3. Sao lưu bộ đọc cũ, dừng dịch vụ TraceReader và chép `dist/MT5/TRACE.app/Contents/Resources/terminal/TraceReader.ex5` vào `MQL5/Services` của MT5. Chọn Refresh trong Services, sau đó Start đúng một phiên TraceReader. Chỉ gắn TraceGuard trên tài khoản Demo đã duyệt. Bản công khai không kèm quyền cá nhân.

## Chọn AI

Nút hình địa cầu cạnh trạng thái chuyển ngôn ngữ. Hai ảnh trên GitHub được chụp bằng tiếng Anh trong bản kiểm thử tách biệt, dùng dữ liệu mẫu. Xem [cách kiểm tra giá và đo độ trễ](EXECUTION.md#tiếng-việt).

![Chọn mô hình trong môi trường kiểm thử](images/ai-picker.png)

Trong **Hoạt động AI → Chọn AI**, chọn cách kết nối rồi chọn mô hình. Khi chuyển dịch vụ, đợi TRACE xử lý xong yêu cầu, tạm dừng mở lệnh và kiểm tra tài khoản trống. Đổi AI không cấp thêm quyền Demo. Mỗi ghi chú chia sẻ chỉ dành cho đúng dịch vụ đã chọn.

| Cách dùng | Nơi xác nhận | Cách tính |
| --- | --- | --- |
| Ollama | Chọn model đã cài trên Mac | Chạy cục bộ |
| ChatGPT | Continue with ChatGPT trên trình duyệt, cần tài khoản đủ điều kiện | Hạn mức gói hoặc tín dụng |
| OpenAI API | [OpenAI Platform](https://platform.openai.com/api-keys) · [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) | API, tách khỏi ChatGPT |
| Claude | [Claude Platform](https://platform.claude.com/settings/keys) · [Sonnet 4.6](https://platform.claude.com/docs/en/models/sonnet-4-6/overview) | [API của Anthropic](https://code.claude.com/docs/en/legal-and-compliance) |
| DeepSeek | [DeepSeek Platform](https://platform.deepseek.com/api_keys) · Flash hoặc V4 Pro | [API của DeepSeek](https://api-docs.deepseek.com/api/deepseek-api/) |
| Gemini | [Google AI Studio](https://aistudio.google.com/apikey) · [Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/pricing) | Gemini Developer API. Kiểm tra điều khoản dữ liệu trước khi dùng gói miễn phí |

**Đăng nhập để lấy khóa** mở trang chính thức của hãng. TRACE không đọc phiên web Claude.ai, DeepSeek Chat hay Antigravity. Gemini là một trong các [dịch vụ mà Antigravity SDK hỗ trợ](https://antigravity.google/docs/sdk/authentication/). TRACE gọi Gemini trực tiếp, không chạy tác nhân Antigravity và không dùng hạn mức đăng nhập của Antigravity.

Nhập khóa trong hộp bảo mật macOS, đặt số lượt và ngân sách USD mỗi ngày UTC rồi bấm **Sử dụng** để xem xác nhận. Lưu khóa riêng trong Chuỗi khóa chưa bắt đầu gọi AI. Ước tính dựa trên giá văn bản chuẩn, có thể khác hóa đơn. Khi bật tự kết nối, từng lần gọi bổ sung đều có thể bị tính phí. Hạn mức được theo dõi riêng theo nhà cung cấp trên máy này. Đặt lại bộ đếm hiển thị vẫn giữ các khoản dự phòng.

## Kiểm tra và sao lưu

- Kiểm thử phiên bản MT5 bằng `TRACE_LEGACY_M2=0 /bin/bash scripts/verify.sh` trong thư mục làm việc đầy đủ. Bước kiểm tra hồ sơ nội bộ chỉ chạy khi có thư mục quyết định riêng. Có thể kiểm tra riêng bản dựng và giao diện bằng `/bin/bash scripts/build-mt5.sh --qa` và `/usr/bin/python3 -ISB tests/mt5/native.py`.
- Xem **Giao dịch → chi tiết → Phản hồi từ EA** để phân biệt bước từ chối, giá tại EA và mã trả về. Lệnh trước TraceGuard 23.14 có thể thiếu lý do. Sau khi cập nhật cần xác nhận MT5 đã nạp EA mới.
- Chỉ đưa các tệp đã duyệt trong Git lên kho mã. Không tải lên toàn bộ thư mục, dữ liệu trong Library/Application Support, tệp xác nhận phiên, nhật ký, khóa, tệp EX5 hoặc ứng dụng đã dựng cho máy cá nhân. Sao lưu dữ liệu cục bộ riêng khi TRACE đã thoát an toàn.
