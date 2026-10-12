# BẢN NHÁP — Điều khoản sử dụng & Chính sách dữ liệu của NEU-Ally (trợ lý tư vấn NEU)

> **BẢN NHÁP, CHỜ PHÁP CHẾ / BAN CNTT ĐẠI HỌC KINH TẾ QUỐC DÂN DUYỆT.** Soạn ngày 08/10/2026 theo quyết định Q6, Q7 (`docs/MEM_quyet_dinh_20261006.md`).
> Khi chưa được duyệt: chỉ dùng **tài khoản thử nội bộ**, KHÔNG mở đăng ký cho sinh viên thật; chưa có HTTPS thì chỉ thử qua SSH tunnel (Q9).
> Căn cứ cần pháp chế rà: Nghị định 13/2023/NĐ-CP về bảo vệ dữ liệu cá nhân (và văn bản thay thế/hướng dẫn nếu có), quy định nội bộ của Trường.
> Bản hiển thị cho người dùng: `frontend_dev/chinh-sach-du-lieu.html` (cùng nội dung) — sửa văn bản thì sửa cả hai.
> Phiên bản đồng ý lưu trong tài khoản: `consent_version = "v1-nhap"` (`general_config.json → auth`). Khi bản chính thức được duyệt: đổi
> phiên bản, người dùng cũ phải đồng ý lại.

## 1. Điều khoản sử dụng {#dieu-khoan}
1. NEU-Ally là hệ thống **thử nghiệm** hỗ trợ thông tin tuyển sinh, học tập, quy chế của Trường. Câu trả lời có thể chưa chính xác;
   thông tin chính thức là văn bản và kênh công bố của Trường (neu.edu.vn).
2. Tài khoản chỉ dành cho email của Trường (`@st.neu.edu.vn`, `@neu.edu.vn`). Mỗi người tự giữ mật khẩu; không chia sẻ tài khoản.
3. Không nhập vào khung chat: mã số sinh viên, số CCCD, số điện thoại, địa chỉ, thông tin sức khỏe, tài chính hay thông tin của người khác.
4. Không dùng hệ thống để dò tìm thông tin cá nhân của cán bộ, giảng viên, sinh viên; hệ thống từ chối các yêu cầu này.
5. Trường có thể tạm khóa tài khoản có dấu hiệu lạm dụng (dò mật khẩu, gửi yêu cầu tự động hàng loạt).

## 2. Chính sách dữ liệu {#du-lieu}
### 2.1 Dữ liệu được lưu
| Dữ liệu | Khi nào | Mục đích | Thời hạn |
|---|---|---|---|
| Email trường, tên hiển thị (tùy chọn), mật khẩu dạng **băm scrypt** (không lưu mật khẩu gốc) | Khi đăng ký | Đăng nhập | Đến khi bạn xóa tài khoản |
| Thời điểm và phiên bản đồng ý điều khoản / chính sách | Khi đăng ký | Chứng minh sự đồng ý | Đến khi bạn xóa tài khoản |
| Nội dung hội thoại: câu hỏi, câu hỏi đã được hệ thống hiểu lại ("Hiểu câu hỏi là: …"), câu trả lời, nguồn tham khảo, phản hồi "không hài lòng" của bạn | Khi bạn đã đăng nhập và hỏi | Mở lại lịch sử; nhớ ngữ cảnh câu hỏi nối tiếp | **180 ngày** kể từ lần cập nhật cuối của cuộc trò chuyện, hoặc đến khi bạn xóa |
| Trạng thái ngữ cảnh ngắn gọn (ngành / giảng viên / năm đang hỏi) | Trong cuộc trò chuyện | Hiểu câu nối tiếp ("còn năm 2024 thì sao?") | Cùng cuộc trò chuyện |
| Hồ sơ cá nhân hóa (tùy chọn): tên gọi, năm nhập học (suy ra khóa), ngành đang học, chủ đề quan tâm | Chỉ khi bạn BẬT đồng ý cá nhân hóa và tự điền (hoặc bấm "Lưu vào hồ sơ" khi hệ thống gợi ý) | Hiểu câu như "học phí khóa em", "điểm chuẩn ngành em"; xưng hô; gợi ý câu hỏi. KHÔNG làm thay đổi số liệu trả lời | Đến khi bạn xóa hồ sơ, tắt đồng ý (hồ sơ bị xóa ngay) hoặc xóa tài khoản |
| Bộ nhớ hội thoại ngắn: tối đa 12 câu hỏi gần nhất, đoạn đầu câu trả lời, câu trả lời gần nhất; khi phiên dài có thể kèm 1 đoạn tóm tắt chủ đề | Trong cuộc trò chuyện (người đăng nhập) | Hiểu câu nối tiếp khó ("so với năm ngoái?", "ngành em hỏi lúc nãy", "tóm tắt lại") | Cùng cuộc trò chuyện (lưu kèm cuộc trò chuyện, xóa khi bạn xóa cuộc trò chuyện) |
| Phiên đăng nhập (mã làm mới, chỉ lưu dạng băm) | Khi đăng nhập | Giữ đăng nhập | **14 ngày**, hoặc đến khi đăng xuất |
| Nhật ký bảo mật: đăng nhập, đăng nhập sai, khóa tạm, xuất / xóa dữ liệu (chỉ mã tài khoản, địa chỉ IP dạng băm; không nội dung chat) | Khi có sự kiện | An toàn hệ thống | **180 ngày** |

**Không lưu:** mã số sinh viên, ngày sinh, số điện thoại, địa chỉ, CCCD, điểm học tập, thông tin sức khỏe, tôn giáo.
**Khách (không đăng nhập):** máy chủ không lưu nội dung hội thoại; ngữ cảnh ngắn giữ trong bộ nhớ tạm tối đa 15 phút; lịch sử
hiển thị chỉ nằm trên trình duyệt của bạn. Câu hỏi (không kèm danh tính) có thể được ghi vào thống kê "câu hỏi thường gặp" để cải thiện
câu trả lời — áp dụng cho cả khách và người đăng nhập; với người đăng nhập chỉ ghi mã tài khoản, không ghi email.

### 2.2 Ai được xem
- Chỉ bạn xem được lịch sử hội thoại của mình.
- Quản trị viên xem **danh sách tài khoản** (email, tên hiển thị, vai trò, trạng thái, ngày tạo) để phân quyền và khóa tài khoản
  vi phạm, cùng **số liệu tổng hợp** (số tài khoản, số tin nhắn theo ngày, độ trễ…); **không** đọc nội dung hội thoại (Q15).
  Mọi thao tác phân quyền / khóa được ghi nhật ký.
- Không chia sẻ dữ liệu cho bên thứ ba. Mô hình ngôn ngữ chạy trên máy chủ nội bộ của Trường.

### 2.3 Quyền của bạn
- **Xem / mở lại** lịch sử; **đổi tên, xóa từng cuộc trò chuyện** hoặc **xóa toàn bộ lịch sử** bất kỳ lúc nào.
- **Tải dữ liệu của tôi** (tệp JSON: tài khoản, đồng ý, hội thoại, nhật ký bảo mật của chính bạn).
- **Xóa tài khoản** (nhập lại mật khẩu): xóa tài khoản, hội thoại, phiên đăng nhập; nhật ký bảo mật chỉ còn mã tài khoản đã xóa
  và tự hết hạn sau 180 ngày.
- **Đăng xuất mọi nơi** nếu nghi lộ mật khẩu.
- **Hồ sơ của tôi** (menu tài khoản): bật / tắt đồng ý cá nhân hóa, sửa hoặc xóa hồ sơ bất kỳ lúc nào; tắt đồng ý = xóa hồ sơ.

### 2.4 Bảo vệ dữ liệu
Mật khẩu băm scrypt; phiên đăng nhập ngắn (15 phút) + mã làm mới xoay vòng, dùng lại mã cũ thì thu hồi toàn bộ phiên; khóa tạm 15 phút
sau 5 lần nhập sai; giới hạn số lần thử. Dữ liệu lưu trên máy chủ của Trường. **Trước khi mở cho sinh viên thật phải có HTTPS** (Q9).

### 2.5 Liên hệ
[Chờ Trường điền: đơn vị chịu trách nhiệm xử lý dữ liệu, email liên hệ, quy trình khiếu nại.]
