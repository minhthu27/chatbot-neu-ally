# NEU-Ally — Quyết định cho 16 câu hỏi của báo cáo Memory/Auth

Trả lời các câu Q1–Q16 ở mục 8 của `docs/MEM_bao_cao_thiet_ke_20261006.md`. Người dùng (minhthu27) duyệt ngày 06–07/10/2026.
Khi thực hiện, file này là căn cứ. Chỗ nào khác với đề xuất trong báo cáo thì làm theo file này.

| # | Câu hỏi (rút gọn) | Quyết định |
|---|---|---|
| Q1 | Có lên 8018 trước demo 12/10 không? | Trước demo, CHỈ đưa đợt **L0 (đổi model chat sang vLLM)** lên 8018. Đợt này khẩn vì 8018 đang lỗi ở mọi đường có LLM. Module memory làm M0→M3 trên 8923/8924; có thể trình diễn "bản xem trước" qua 8924. Sau demo mới lên 8018, từng đợt một. |
| Q2 | Giải ngữ cảnh cho phiên ẩn danh ở M1? | Có. M1 đặt `guest_policy=legacy`: giữ hành vi dùng lại thực thể như hiện nay nhưng chính xác hơn. Khi bật auth (M2 trở đi) mới chuyển sang `login_required`. |
| Q3 | Khách hỏi câu phụ thuộc ngữ cảnh | Mời đăng nhập, kèm gợi ý "Bạn muốn hỏi: *câu đầy đủ*?" và nút hỏi. Slot của khách giữ trong RAM 15 phút; không lưu văn bản. |
| Q4 | Trường hồ sơ | Gồm 4 trường: `preferred_name`, `entry_year` (suy ra khóa), `program_code`, `interests` (danh mục cố định). KHÔNG lưu MSSV. |
| Q5 | Redis :6379 dùng chung | Không dùng. Dùng cache trong tiến trình, có lock. Chỉ dùng Redis khi chạy nhiều worker, và khi đó phải có DB/ACL riêng. |
| Q6 | Thời hạn lưu | Hội thoại: 180 ngày, người dùng xóa được bất kỳ lúc nào. Refresh token: 14 ngày. Audit: 180 ngày. Khách: không lưu. |
| Q7 | Chính sách dữ liệu và văn bản đồng ý | Claude soạn BẢN NHÁP `docs/MEM_chinh_sach_du_lieu_NHAP.md`, ghi rõ "chờ pháp chế/Ban CNTT duyệt". Khi chưa được duyệt thì chỉ dùng tài khoản thử nội bộ, không mở cho sinh viên thật. |
| Q8 | Miền email được đăng ký | Chỉ `@st.neu.edu.vn` và `@neu.edu.vn`; danh sách miền đặt trong `general_config.json`. `email_verified=false` cho tới M6. Có script để admin tạo tài khoản thử. |
| Q9 | HTTPS | Bắt buộc có HTTPS trước khi mở đăng nhập cho sinh viên thật. Trước đó chỉ thử qua SSH tunnel (đã mã hóa), bằng tài khoản thử. |
| Q10 | PII trong FAQ log/feedback | Người đã đăng nhập: ghi `asker_user_id` thay cho email dạng rõ. Dữ liệu cũ xử lý ở đợt "PII 6 điểm" sau demo. |
| Q11 | Cài thư viện | Có. Chỉ cài vào `~/chatbot_test/.venv` và ghim phiên bản trong `requirements.txt`: `langchain-openai` (L0), `PyJWT` (M2), `pymongo` (M4). |
| Q12 | Mongo | Chưa có thông tin kết nối → **hoãn M4**, dùng JSON store. Không tự tạo user/DB trong mongod. Khi có thông tin: tạo DB và user riêng, quyền `readWrite` chỉ trên `neually_test` và `neually_prod`. |
| Q13 | OTP/SSO của trường | Sẽ hỏi thầy/Ban CNTT (SMTP để gửi OTP, app Azure AD của NEUAI). M6 hoãn; tạm thời chỉ giữ interface `AuthProvider`. |
| Q14 | Chi tiết NEU-Research | Không bắt buộc; người dùng sẽ hỏi thầy sau. |
| Q15 | Admin đọc nội dung chat | Không làm ở bản đầu; admin chỉ xem thống kê tổng hợp. |
| Q16 | Model chat bị mất trên Ollama | Xử lý ở đợt L0: chuyển chat sang vLLM `qwen3.5-35b-a3b-int4` (OpenAI-compatible, `http://10.2.13.58:8037/vllm/v1`, tắt thinking). Embedding giữ Ollama `qwen3-embedding:8b-ctx16k` với khóa riêng; không đổi model embedding. |

Khóa bí mật (`LLM_SECKEY`, `OLLAMA_EMBED_SECKEY`, `MEMORY_JWT_SECRET`) KHÔNG được ghi vào file này hay bất kỳ file nào bị git theo dõi.
