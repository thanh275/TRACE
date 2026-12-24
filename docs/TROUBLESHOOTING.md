# Chẩn đoán TRACE

| Hiện tượng | Kiểm tra trước |
| --- | --- |
| Chờ dữ liệu | Trong MT5 kiểm tra đăng nhập Demo, mã XAUUSD, kết nối và trạng thái TraceReader. Xem thời gian tick cuối. |
| Có dữ liệu nhưng Demo chờ | Kiểm tra TraceCalendar, đúng một TraceGuard, phiên được duyệt, quyền EA và lý do trong **Xem tình trạng**. |
| Có khóa dữ liệu hoặc dừng khẩn cấp | Dùng **Điều tra sự cố**. Giữ nguyên sổ, phiên và tệp đối chiếu. Không xóa dữ liệu để mở khóa. |
| Đã duyệt nhưng không vào lệnh | Tách các trường hợp chờ nến, điểm thấp, AI đứng ngoài, hết hiệu lực, ngân sách, lịch tin và phản hồi của EA. |
| Không thấy mô hình cục bộ | Kiểm tra Ollama đang chạy và mô hình đã được cài. Không gửi khóa API vào ô trò chuyện. |

## Phân biệt spread, biến động giá và trượt giá

Theo [MT5](https://www.metatrader5.com/en/terminal/help/trading/general_concept), mua dùng Ask, bán dùng Bid. Đối chiếu cùng mã, cùng phiên và cùng phía của báo giá.

- **Spread** bằng Ask trừ Bid tại cùng một thời điểm.
- **Giá đổi trước khi gửi** bằng giá EA kiểm tra trừ giá TRACE tham chiếu. [TraceGuard](../apps/mt5/terminal/TraceGuard.mq5) có thể từ chối khi trị tuyệt đối vượt giới hạn, kể cả nếu giá mới có lợi.
- **Trượt giá khớp bất lợi** tính bằng giá khớp trừ giá yêu cầu với lệnh mua, hoặc giá yêu cầu trừ giá khớp với lệnh bán. Muốn tách phần do sàn phải biết giá thực sự gửi tới sàn. Không có khớp thì không có số đo này.

Mở **Giao dịch → chi tiết → Phản hồi từ EA**. Ghi lại giá tham chiếu, giá tại EA, mã lý do, thời điểm và giá khớp nếu có. Với EA cũ, mã 0 kèm thiếu giao dịch không đủ để gán lỗi cho sàn. Tick gần nhất chỉ là dữ liệu để dựng lại tình huống.

## Độ trễ

Trong MT5 xem Journal và tìm lần kết nối có thông tin ping. [TERMINAL_PING_LAST](https://www.mql5.com/en/docs/constants/environment_state/terminalstatus) dùng micro giây, chia 1.000 để ra ms. So sánh với tuổi báo giá và thời gian nhận phản hồi EA. Các khoảng này có thể chồng lên nhau. Không cộng hoặc trừ để suy ra độ trễ máy chủ. Không cần gửi lệnh để đo mạng.
