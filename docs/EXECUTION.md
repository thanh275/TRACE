# Demo execution and reconnect checks

**English** · [Tiếng Việt](#tiếng-việt)

The adaptive check requires TraceGuard 23.16, 23.17, 23.18 or 23.21 and an approved automatic sizing session on Trial14. Existing manual orders and older EA protocols keep their original checks. This update never authorizes a new timeframe or account.

### Manual exits in 2321

Update TRACE and TraceGuard together while the Demo account is flat and has no pending requests. Back up the old EA. Copy the compiled `TraceGuard.ex5` from the app bundle’s `Contents/Resources/terminal` to `MQL5/Experts`. Refresh Navigator and reload that EA on the existing XAUUSD chart. Keep the original Demo settings. TraceReader 23.20 stays in place.

On Trial14 hedging, TRACE matches a [desktop, mobile or web exit](https://www.mql5.com/en/docs/constants/tradingconstants/dealproperties) to its own opening by session and position ID. It checks direction and volume. A partial manual exit excludes the whole position from Demo history, AI review and performance statistics. The remainder stays protected. A full exit allows fresh signals once the Reader and EA agree and the normal checks pass.

MT5 history, local execution evidence, account equity and loss limits still reflect the trade. Independent simulations continue. A close by another EA, a reversal or missing evidence can still block new orders. For a legacy ownership lock followed by a missing-exit timeout, automatic recovery requires matching incident records, a complete single exit, fresh quotes, a flat account and confirmation from TraceGuard.

### Independent orders in 2318

On an Exness-MT5Trial14 hedging Demo account, TraceGuard 23.18 can open and manage one TRACE position alongside independent positions or pending orders. Even an emergency close targets only verified TRACE tickets. Other trades still affect account equity, daily limits, drawdown and free margin. If another EA uses the TRACE magic number, ownership can be ambiguous. Netting accounts keep the restriction because [MT5 combines trades on a symbol](https://www.mql5.com/en/docs/trading/positionselect).

During a broker stop or target execution, the order ticket may change. TRACE waits for settlement and matches the position identifier. A previous ownership lock can clear only after both sides reconcile a complete, matching SL/TP close while the account is empty. Other safety locks remain in force.

### After an MT5 disconnect in 2317

MT5 reconnects to its server. TRACE keeps requesting fresh data and checks the account, EA session, fills and two advancing quotes. A reconnect invalidates pending analysis. An old request cannot be reused to open a position.

With an open position, keep MT5 and TraceGuard running. TRACE waits for the position to close under its existing rules. For a single fully reconciled Trial14 trade, TRACE checks the entire holding period against closed M1 bars, including bid and ask ticks. It requests missing ticks from TraceReader while flat. It checks the balance, peak, daily limit and drawdown before asking TraceGuard 23.17 to clear the interruption. This operation cannot place an order. Both sides must agree before a new signal can be considered.

A missing record, a partial fill, uncertain ownership or a second safety lock can require review. A gap cannot clear an emergency stop. An owner exception is specific to one incident and never creates a replacement tick. If the terminal is closed or logged out, restore the same Demo session in MT5 first.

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

[English ↑](#demo-execution-and-reconnect-checks)

Kiểm tra giá linh hoạt áp dụng cho TraceGuard 23.16, 23.17, 23.18 hoặc 23.21 và phiên Trial14 đã duyệt tính lot tự động. Lệnh thủ công và giao thức EA cũ giữ cơ chế trước đây. Bản cập nhật không mở thêm khung hay tài khoản.

### Đóng tay trên 2321

Cập nhật cả TRACE và TraceGuard khi tài khoản Demo trống và không còn yêu cầu chờ. Sao lưu EA cũ. Chép `TraceGuard.ex5` đã biên dịch từ `Contents/Resources/terminal` trong ứng dụng vào `MQL5/Experts`. Làm mới Navigator và nạp lại EA trên biểu đồ XAUUSD đang dùng. Giữ cấu hình Demo cũ và TraceReader 23.20.

Trên Trial14 hedging, TRACE nhận diện thao tác [đóng từ máy tính, điện thoại hoặc web](https://www.mql5.com/en/docs/constants/tradingconstants/dealproperties) bằng cách đối chiếu phiên, mã vị thế, chiều và khối lượng với lượt mở. Chỉ cần đóng tay một phần, TRACE loại cả vị thế khỏi lịch sử Demo, phân tích AI và thống kê hiệu quả. Phần còn lại vẫn được bảo vệ. Khi đóng hết, TRACE có thể xét tín hiệu mới sau khi bộ đọc và EA xác nhận khớp và các điều kiện khác đều đạt.

MT5 và sổ kỹ thuật cục bộ vẫn giữ bằng chứng khớp lệnh. Vốn và giới hạn lỗ vẫn tính theo tài khoản. Mô phỏng độc lập tiếp tục chạy. Nếu EA khác đóng lệnh, vị thế đảo chiều hoặc thiếu bằng chứng, TRACE có thể khóa mở mới. Với khóa nhận diện cũ kèm lỗi hết thời gian chờ lượt đóng, TRACE chỉ tự phục hồi khi hai bản ghi sự cố khớp, có một lượt đóng đủ khối lượng, báo giá mới, tài khoản trống và TraceGuard xác nhận.

### Lệnh độc lập trên 2318

Trên tài khoản Demo Exness-MT5Trial14 dạng hedging, TraceGuard 23.18 có thể mở và quản lý một vị thế TRACE khi có vị thế hoặc lệnh chờ độc lập. Kể cả lúc dừng khẩn cấp, EA chỉ xử lý lệnh đã xác minh của TRACE. Lệnh khác vẫn ảnh hưởng đến vốn, trần lỗ ngày, mức giảm từ đỉnh và ký quỹ còn trống. Nếu EA khác dùng trùng mã nhận diện TRACE, cần đối chiếu quyền quản lý. Tài khoản netting vẫn giữ hạn chế vì [MT5 gộp vị thế cùng mã](https://www.mql5.com/en/docs/trading/positionselect).

Khi máy chủ thực hiện SL hoặc TP, mã lệnh có thể thay đổi. TRACE chờ khớp xong và đối chiếu mã vị thế. Khóa nhận diện cũ chỉ được gỡ khi tài khoản trống và hai bên xác minh được đầy đủ lượt mở và đóng bằng SL/TP. Các khóa an toàn khác vẫn có hiệu lực.

### Sau khi MT5 mất kết nối trên 2317

MT5 tự kết nối lại với máy chủ. TRACE tiếp tục yêu cầu dữ liệu mới, đối chiếu tài khoản, phiên EA, lịch sử khớp và hai báo giá liên tiếp có thời gian tăng. Khi phát hiện gián đoạn, TRACE bỏ phân tích đang chờ. Yêu cầu cũ không được dùng lại để mở vị thế.

Nếu còn vị thế, hãy để MT5 và TraceGuard chạy. TRACE chờ vị thế đóng theo quy tắc đã có. Với một giao dịch Trial14 khớp đầy đủ, TRACE kiểm tra toàn bộ thời gian giữ lệnh bằng nến M1 đã đóng và tick hai chiều. Khi tài khoản trống, TRACE yêu cầu TraceReader đọc bù tick còn thiếu. Sau khi kiểm tra số dư, đỉnh vốn, trần ngày và mức giảm vốn, TRACE mới yêu cầu TraceGuard 23.17 gỡ riêng khóa gián đoạn. Thao tác này không gửi lệnh. Hai bên phải đồng thuận trước khi xét tín hiệu mới.

Nếu thiếu dữ liệu, khớp một phần, chưa rõ chủ sở hữu hoặc còn khóa khác, có thể cần kiểm tra riêng. Việc khôi phục kết nối không gỡ dừng khẩn cấp. Ngoại lệ do chủ máy cho phép chỉ áp dụng cho một sự cố và không tạo tick thay thế. Nếu đã đóng MT5 hoặc đăng xuất, cần mở lại đúng phiên Demo trong MT5.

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
