# Demo entry checks in 2316

**English** · [Tiếng Việt](#tiếng-việt)

The adaptive check requires TraceGuard 23.16 and an approved automatic sizing session on Trial14. Existing manual orders and older EA protocols keep their original checks. This update never authorizes a new timeframe or account.

### Reading a decision

Open **Trades**, select a Demo entry and expand the quote limits, EA response and timing sections. The MT5 connection tile shows the last available ping. Use the language menu to the left of the status badge to change the main controls. The app stores the selection on this Mac. Detailed explanations may still appear in Vietnamese.

| Measurement | Interpretation |
| --- | --- |
| Spread | Ask minus bid at one instant |
| Quote drift | EA check price minus planned price, multiplied by +1 for buys or −1 for sells. Negative is better. |
| Entry slippage | Weighted entry fill price minus planned price, with the same direction convention. A rejection without a fill has no entry slippage. |
| AI | Elapsed time from scheduling the review to receiving its result |
| MT5 ping | Last terminal ping in microseconds divided by 1,000, shown in ms |
| EA / OrderSend | Time checking the request inside the EA and time inside the send call, separately |
| First response / reconciliation | Elapsed since TRACE finished writing the intention. These intervals overlap and include mailbox polling. |

See [MT5 terminal properties](https://www.mql5.com/en/docs/constants/environment_state/terminalstatus) and [OrderSend](https://www.mql5.com/en/docs/trading/ordersend). An accepted request can precede the fill. Missing measurements are shown as a dash.

### Decision boundaries

1. Recheck the latest scoped quote, signal lifetime, fees, spread and the original AI price window. Recompute stop and target distances on the symbol grid, then check reward/risk, lot, margin and the original budget. The stop cannot move further away from its original protective level.
2. Sample up to 5,000 recent ticks over 15 seconds. Compare same-side prices separated by one to two ping intervals. With at least eight samples, a recent tick and a usable ping, the favorable allowance can rise to the 90th percentile of absolute changes plus half the spread, subject to ATR and remaining signal room. Otherwise use the original tolerance within the signal window. Adverse drift never receives a higher limit.
3. The EA checks spread, geometry, risk, margin, authorization and expiry again. If the quote changes during final preparation, one more full preflight is possible before the first send. A second change stops the attempt. TRACE never retries an uncertain send.
4. Only completed shadow simulations known at decision time can contribute lessons about rejected or cancelled entries. A later fill disqualifies that case. These samples never count as Demo profit or a new approval.

## Tiếng Việt

Kiểm tra giá linh hoạt áp dụng cho TraceGuard 23.16 và phiên Trial14 đã duyệt tính lot tự động. Lệnh thủ công và giao thức EA cũ giữ cơ chế trước đây. Bản cập nhật không mở thêm khung hay tài khoản.

### Đọc chi tiết lệnh

Vào **Giao dịch**, chọn lệnh Demo rồi mở **Giới hạn khi kiểm tra giá**, **Phản hồi từ EA** và **Thời gian quan sát trên Mac**. Ô MT5 hiện ping gần nhất nếu có. Nút ngôn ngữ bên trái trạng thái lưu lựa chọn trên Mac. Một số diễn giải chuyên sâu vẫn dùng tiếng Việt.

| Số đo | Cách hiểu |
| --- | --- |
| Spread | Giá bán ra của sàn trừ giá mua vào cùng thời điểm |
| Chênh giá khi EA kiểm tra | Giá EA kiểm tra trừ giá dự kiến, nhân +1 khi mua và −1 khi bán. Số âm là có lợi. |
| Trượt giá vào | Dùng giá khớp bình quân theo khối lượng, cùng quy ước dấu. Lệnh bị từ chối chưa khớp không có số trượt giá thực tế. |
| AI | Thời gian từ khi lên lịch xét tín hiệu đến khi nhận kết quả |
| Ping MT5 | Ping gần nhất của terminal, đổi từ microgiây sang mili giây bằng cách chia 1.000 |
| EA và OrderSend | Thời gian kiểm tra bên trong EA và thời gian gọi gửi lệnh, đo riêng |
| Phản hồi đầu và đối chiếu xong | Cùng tính từ lúc TRACE ghi xong yêu cầu, gồm cả thời gian đợi đọc. Hai khoảng này chồng nhau. |

Xem [thuộc tính terminal](https://www.mql5.com/en/docs/constants/environment_state/terminalstatus) và [OrderSend](https://www.mql5.com/en/docs/trading/ordersend). MT5 có thể nhận yêu cầu trước khi khớp. Dấu gạch ngang biểu thị thiếu số đo.

### Điều kiện áp dụng

1. Kiểm tra lại báo giá đúng phiên, thời hạn tín hiệu, phí, spread và phạm vi giá AI đã xét. Tính lại TP/SL theo bước giá, kiểm tra RR, lot, ký quỹ và ngân sách ban đầu. Không nới mức cắt lỗ gốc.
2. Lấy tối đa 5.000 tick trong 15 giây. So sánh giá cùng phía cách nhau từ một đến hai khoảng ping. Khi đủ tám mẫu, có tick gần đây và ping hợp lệ, biên có lợi có thể tăng theo phân vị 90 của biến động tuyệt đối cộng nửa spread, trong giới hạn ATR và phần còn lại của vùng tín hiệu. Khi thiếu dữ liệu, giữ ngưỡng cũ trong phạm vi tín hiệu. Không tăng ngưỡng bất lợi.
3. EA kiểm tra lại spread, TP/SL, rủi ro, ký quỹ, quyền và thời hạn. Nếu giá đổi khi chuẩn bị gửi, EA được kiểm tra lại một lần trước khi gửi lần đầu. Giá lại đổi thì dừng. TRACE không gửi lại khi chưa rõ kết quả.
4. Chỉ các mô phỏng đã đóng và đã biết kết quả tại thời điểm ra quyết định mới được dùng để học từ lần bị từ chối hoặc hủy. Nếu phát hiện đã khớp thì loại mẫu. Các mẫu này không cộng vào lợi nhuận Demo hay cấp quyền giao dịch.
