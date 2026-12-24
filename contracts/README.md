# Giao thức cục bộ v1

UI TypeScript gửi relay đến Tauri. Host giữ một tiến trình trace-core, tuần tự hóa yêu cầu bằng mutex. Mỗi dòng stdin và stdout là một đối tượng JSON. Không mở cổng mạng. Tệp .ndjson nội bộ dùng tiền tố CRC32 dạng 8 ký tự hex và một dấu cách trước JSON của mỗi dòng.

- Truy vấn đầu tiên dùng `{"v":1,"op":"init"}`. Mọi truy vấn nghiệp vụ sau mang gen là thế hệ trả về gần nhất. Đổi mẫu hoặc đóng mẫu làm mất hiệu lực yêu cầu cũ. Thời điểm at là ms nguyên kể từ origin UTC, time của nến là giây. Lọc known ≤ at rồi xếp theo event và seq.
- open nhận id L, Q hoặc T. home tắt mẫu. view nhận at và basis mid, bid hoặc ask. Mẫu T trả last. inspect nhận time. after trả tối đa mười sự kiện tương lai trong phần riêng. settings nhận prefs. incident nhận rank -1, 0, 1, 2 hoặc 3 cho đã xem, phục hồi, chậm, sai mã và mất luồng.
- pin, delete nhận id. delete và remove_pair yêu cầu confirm bằng true. quota nhận bytes. quit chỉ do host gửi khi thoát. window, metrics, save là tác vụ host. result và test_close chỉ hoạt động trong chế độ kiểm thử.
- Lỗi trả trường error. Mọi sự kiện mô phỏng thuộc mẫu đóng gói. Không có bộ kết nối sàn, AI, đặt lệnh hay cập nhật. WAL lưu chỉ mục một mục mỗi đoạn và mốc phát lại. Từng đoạn được xác minh với mẫu khi mở.

## Lần dựng 3

- Lệnh metrics trả windows, offline, host_rss và core_rss theo byte. Giá trị trống nếu macOS không cấp phép đo. Báo cáo chụp chỉ báo và dữ liệu nến từ cùng một phản hồi init.
- Mỗi yêu cầu view đổi nền ghi nền và mốc trong cùng giao dịch. Khi khởi động, đối chiếu các đoạn trong kho này, cách ly .part, kiểm tra nội dung với bộ mẫu trước khi lập lại chỉ mục cho đoạn hoàn chỉnh. Không tự khôi phục đoạn có dấu xóa.
- remove_pair cập nhật dấu xóa của mọi đoạn liên quan và kết thúc phiên trong một giao dịch trước khi dọn tệp. Dọn lại sau sự cố theo dấu xóa. Bản ghi mở lại chỉ xuất hiện khi người dùng chọn lại mẫu.
- test_sample, test_ready, test_check, test_single, test_last và test_close chỉ phục vụ tự kiểm tra với kho riêng. Không bật cờ fault-injection cho bản phát hành.

## Lần dựng 4

preflight là yêu cầu chỉ đọc của giao thức v1. Truyền gen hiện hành và answers gồm access, fee, retention, symbol, confirmed, evidence, backup và backup_evidence. Chỉ chấp nhận các lựa chọn liệt kê tại crates/domain/src/preflight.rs. Không cho nhập tự do. Phản hồi result có status wait, review_a hoặc review_b, reason và plan tùy chọn. can_connect luôn false và offline luôn true. Không lưu lựa chọn vào SQLite hoặc xuất vào báo cáo phiên. Đây chỉ là đánh giá khai báo, không cấp quyền, đăng ký nguồn hay xác nhận tài khoản.
