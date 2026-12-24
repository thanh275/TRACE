# Từ báo giá đến quyết định

[Trang đầu](../README.md) · [Chẩn đoán](TROUBLESHOOTING.md)

```mermaid
flowchart LR
  M[MT5 Demo] --> R[TraceReader]
  M --> C[TraceCalendar]
  R --> E[Engine trên Mac]
  C --> E
  E --> S[(Lịch sử và sổ ảo)]
  S --> E
  E <--> A[AI được chọn]
  E --> U[Giao diện TRACE]
  E --> D{Khung đã duyệt và đủ điều kiện?}
  D -->|Chưa| S
  D -->|Có| G[TraceGuard]
  G -->|Kiểm tra đạt| M
  G -->|Phản hồi| E
```

## Các thành phần

| Thư mục | Vai trò |
| --- | --- |
| [mac](../apps/mt5/mac) | Ứng dụng Swift, WebKit, Chuỗi khóa và kết nối nhà cung cấp |
| [ui](../apps/mt5/ui) | Giao diện đa ngôn ngữ, trạng thái kết nối, duyệt quyền và báo cáo |
| [engine](../apps/mt5/engine) | Python xử lý dữ liệu, nghiên cứu, chấm điểm, quản lý quyền và đối chiếu |
| [terminal](../apps/mt5/terminal) | MQL5 đọc dữ liệu, lịch và kiểm tra yêu cầu Demo tại MT5 |
| [tests/mt5](../tests/mt5) | Dữ liệu giả, kiểm thử cầu nối, chiến lược, EA và giao diện |
| [scripts](../scripts) | Dựng, biên dịch và kiểm tra ứng dụng trên Mac |

Các thư mục apps/desktop, apps/m3, crates, contracts và research lưu công cụ cùng mã của các giai đoạn trước. Bản MT5 dùng lại biểu tượng và Info.plist trong apps/desktop. Không cần bật nguồn cũ để khởi động bản MT5.

## Ranh giới quyết định

1. MT5 trao đổi tệp cục bộ với TRACE. Phải xác minh nguồn, thời gian, nến và trạng thái EA trước khi xét lệnh.
2. Mỗi khung có thể tiếp tục nghiên cứu dù không được phép mở lệnh. Nến phút vẫn cần cho các khung lớn. Số tick đã đọc không phải số lần hỏi mô hình.
3. TRACE lưu công thức, quyết định và kết quả. Những bài học được đưa vào ngữ cảnh khi phù hợp. Cơ chế này không tự huấn luyện lại trọng số mô hình.
4. Khi đã duyệt Demo, một đề xuất của AI vẫn phải qua giới hạn khối lượng, mức bảo vệ, tin tức, độ mới và biến động giá. TraceGuard kiểm tra lại ngay tại MT5. Từ chối không tạo ra kết quả khớp lệnh.
5. Sổ mô phỏng và kết quả Demo được giữ riêng. Số token đầu vào bằng 0 chỉ cho biết yêu cầu đã kết thúc. Tiến trình Ollama có thể vẫn giữ mô hình dùng chung.
