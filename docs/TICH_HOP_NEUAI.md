# Tích hợp NEU-Ally (`/ask`, cổng 8018) vào NEUAI — công cụ "Thông tin NEU New"

*Dành cho người phụ trách mã NEUAI. Cập nhật 09/10/2026. Gói mã: `integration/neuai/` trong repo NEU-Ally.*

## 1. Vì sao cần sửa
NEUAI hiện gọi `/ask` với `session_id: neu_${Date.now()}` — **mỗi câu một phiên mới** — nên NEU-Ally không biết câu trước.
Ví dụ thật (log 8018, 09/10 13:47): "điểm chuẩn công nghệ thông tin 2025" → đúng; "còn 2024 thì sao" → NEU-Ally không có câu
trước → trả bảng 2024 của nhiều ngành. Ngoài ra mọi người dùng NEUAI đi chung 1 IP máy chủ nên cả hệ thống chỉ được 15 câu/phút.

## 2. Cần làm phía NEUAI (3 việc, ~15 phút)
1. Thay `backend/src/services/agents/neu.agent.ts` bằng `integration/neuai/neu.agent.ts` (giữ nguyên các export cũ — chỗ gọi cũ
   vẫn chạy; thêm `askNeuInfoDetailed`, `neuResultHasData`).
2. Sửa chỗ gọi trong `backend/src/controllers/agentControllers.ts` theo `integration/neuai/agentControllers.diff`
   (truyền `sessionId`, `userId`, 3 câu hỏi trước lấy từ `chatHistory` có sẵn).
3. Thêm biến môi trường cho backend NEUAI: `NEU_ALLY_CLIENT_KEY=<khóa do quản trị NEU-Ally cấp qua kênh riêng>`
   (tùy chọn `NEU_ALLY_BASE_URL`, mặc định như cũ). **Không commit khóa vào git.**

Thử trước khi triển khai: `NEU_ALLY_BASE_URL=http://101.96.66.222:8018 NEU_ALLY_CLIENT_KEY=… node integration/neuai/smoke_test.mjs`
→ "KẾT QUẢ: ĐẠT".

## 3. Hợp đồng API
`POST /ask` — header `Content-Type: application/json`, `X-Client-Key: <khóa>` (client tin cậy).

| Trường body | Bắt buộc | Ý nghĩa |
|---|---|---|
| `prompt` | có | câu hỏi của người dùng (nguyên văn, kể cả câu nối tiếp "còn 2024 thì sao") |
| `session_id` | nên có | **cố định trong 1 cuộc trò chuyện** (vd `neuai_<sessionId NEUAI>`); khác cuộc trò chuyện → khác session_id |
| `user_id` (hoặc `user`) | nên có | id người dùng NEUAI — NEU-Ally chỉ giữ bản băm; 2 người cùng session_id cũng không lẫn ngữ cảnh |
| `history` | tùy chọn | ≤ 3 câu hỏi TRƯỚC của người dùng (chữ) — chỉ dùng khi NEU-Ally mất trạng thái (khởi động lại / quá 30 phút) |
| `profile` | tùy chọn ([m5]) | `{"entry_year": 2024, "program_code": "7340115"}` — năm nhập học + mã ngành của người dùng (NEUAI chịu trách nhiệm xin đồng ý). NEU-Ally CHỈ dùng để hiểu "học phí khóa em" → "khóa 66", "điểm chuẩn ngành em" → "ngành Marketing"; không lưu. Mã ngành sai → bỏ qua |
| `model_id`, `context` | không | giữ cho tương thích; NEU-Ally không dùng |

Phản hồi (200): `content_markdown` (câu trả lời), `citations`, `session_id`, và `meta`:

| `meta.*` | Ý nghĩa |
|---|---|
| `answer_status` | `ok` · `no_result` (không có dữ liệu / không chắc — nên chuyển công cụ khác) · `clarify` (NEU-Ally hỏi lại, vd "thầy/cô nào?") · `refused` (từ chối: thông tin cá nhân, trường khác, ngoài phạm vi…) · `needs_login` (chỉ gặp khi KHÔNG gửi khóa client) |
| `resolved_question` | câu NEU-Ally đã hiểu khi câu nối tiếp được giải, vd "Điểm chuẩn ngành Công nghệ thông tin năm 2024 là bao nhiêu?" — có thể hiện cho người dùng. Từ [cq1] câu nối tiếp "khó" ("so với năm ngoái?", "ngành hỏi lúc nãy", "tóm tắt lại") cũng được giải (LLM viết lại ~0,4 s, kiểm bằng code) |
| `resolved_from_profile` | [m5] có khi câu được điền từ `profile` (vd `["entry_year"]`) |
| `response_time_ms` | thời gian xử lý |

Lỗi: `401 {"code":"invalid_client_key"}` (khóa sai — kiểm `NEU_ALLY_CLIENT_KEY`); `429` + `Retry-After` (quá 15 câu/phút của 1
người dùng, hoặc 300 câu/phút cả NEUAI — cấu hình được phía NEU-Ally); `400` (thiếu prompt / quá 1000 ký tự).

Không gửi khóa → hành vi như trước (khách: mỗi IP 15 câu/phút; khi NEU-Ally bật đăng nhập, câu nối tiếp nhận lời mời đăng nhập).

## 4. Riêng tư / an toàn
- NEU-Ally **không lưu văn bản hội thoại** của người dùng NEUAI ra đĩa (NEUAI đã lưu). Trong **RAM 30 phút**, theo id đã băm, chỉ giữ:
  trạng thái ngắn (ngành / người / năm đang hỏi), tối đa 12 câu hỏi gần nhất + 300 ký tự đầu câu trả lời, và câu trả lời gần nhất
  (để hiểu "ngành hỏi lúc nãy", "tóm tắt lại"). Khởi động lại / quá 30 phút → mất. FAQ log ghi người hỏi là `neuai:<id băm>`, không email.
- Khóa client khác khóa quản trị; lộ khóa → quản trị NEU-Ally đổi biến `NEUAI_CLIENT_KEY` trong `.env` và khởi động lại.
- Công cụ do tác tử (LLM) gọi không có sessionId: mô tả công cụ đã dặn tác tử gửi câu hỏi ĐẦY ĐỦ.

## 5. Câu thử sau khi tích hợp
| Hội thoại | Mong đợi |
|---|---|
| "Điểm chuẩn ngành Công nghệ thông tin năm 2025" → "còn 2024 thì sao" → "Thế năm 2023?" | 25.89 → 35.17 (Chuẩn) → 35.3 |
| "Cho tôi biết thông tin về giảng viên Nguyễn Trung Tuấn" → "Thầy ấy dạy những môn gì?" → "Còn học vị và học hàm của thầy?" | đúng thầy Tuấn; học hàm: chưa có thông tin |
| "Theo quy định về liêm chính học thuật của NEU, sinh viên cần lưu ý những gì?" → "Còn trường hợp vi phạm thì sao?" | trả lời theo Quyết định 1786/QĐ-ĐHKTQD |
| Hai tài khoản NEUAI hỏi song song 2 ngành khác nhau rồi "còn 2023 thì sao" | mỗi người đúng ngành của mình |
