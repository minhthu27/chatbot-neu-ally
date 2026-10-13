# y2030 — Sửa sau khi chạy C1 trên production (12/10/2026)

Trạng thái: **XONG trên bản thử 8923/8924, release `release_y2030/` + `scripts/deploy_y2030.sh` — CHỜ NGƯỜI DÙNG chạy** (chỉ restart 8018,
không đổi cờ cấu hình). Rollback: `scripts/rollback_y2030.sh` (về cq1m5).

## 1. Lỗi và cách sửa
| Lỗi (C1 12/10) | Nguyên nhân (log production) | Sửa |
|---|---|---|
| "Điểm chuẩn CNTT 2030" 3 lần 3 kiểu: hỏi lại kèm gợi ý lạ (Công nghệ tài chính…); **lộ bản in gỡ lỗi** "Kết quả lọc năm 2030: … ? False"; lần 3 đúng | `patterns.YEAR` chỉ bắt 2010–2029 → 2030 không lọc gì → 20 dòng 2018–2026 của ngành vào agent LLM (5–15 s, `unsure_debug_output` / `observation_guard` / `final_verified`); bộ lọc gỡ lỗi chưa có dạng "Kết quả lọc", "…? False" | `table_ops.missing_years_answer`: năm được hỏi (kể cả 2030–2099, bỏ số sau "trên/dưới/hơn/khoảng") không có trong dòng của thực thể → **0-LLM**: "Hiện chưa có dữ liệu điểm chuẩn của ngành **X** năm **2030**. Dữ liệu hiện có các năm 2018–2026 (gần nhất: **2026**)…", `answer_status=no_result`, ngữ cảnh vẫn ghi thực thể. Cờ `matcher.enable_missing_year_answer` (mặc định bật). `_AGENT_DEBUG_RE` thêm 2 dạng trên |
| 16b: lưu API Key rồi F5 vẫn "Sai hoặc thiếu API Key" | Log 8019: trước đó mọi request 200, sau F5 tất cả 401 → giá trị lưu sai (key lưu NGUYÊN VĂN, không cắt khoảng trắng/xuống dòng/dấu nháy; dán cả `API_AUTH_TOKEN=…` cũng nhận); trang chỉ báo "Đã lưu" | `admin.html`: `cleanApiKey()` khi lưu và khi đọc; **kiểm key ngay khi Lưu** ("API Key đúng" / "máy chủ từ chối (HTTP 401)"); `chat.html` làm sạch tương tự (cùng localStorage). `frontend_dev/admin.html` đồng bộ trước với `frontend/` (có tùy chọn OCR qwen35) |
| (phát hiện thêm) proxy HTTPS `chatts.neu.edu.vn` → 127.0.0.1:8018 | qua nginx mọi request có IP 127.0.0.1 → eval:true từ Internet được coi là nội bộ (miễn rate limit, không ghi FAQ, tắt cờ A/B); mọi người chung 1 hạn mức /ask và đăng nhập | `client_ip.py`: peer là proxy tin cậy (`TRUSTED_PROXIES`, mặc định 127.0.0.1, ::1) → dùng `X-Real-IP` (nginx ghi đè, không giả được); KHÔNG tin `X-Forwarded-For`. Dùng ở eval, rate limit /ask, /feedback, auth (đăng nhập, audit) |
| `. ./.env` báo `API8018_BASE_URL: command not found` | dòng 16 `API8018_BASE_URL = …` (khoảng trắng quanh `=`; dotenv nhận, bash không) | sửa dòng đó (giá trị không đổi, `.env.before_y2030`); `.env` đã 600 |

## 2. Kiểm thử (8923, cả 2 cờ cq1m5 bật)
| Kiểm | Kết quả |
|---|---|
| 3 dạng câu 2030 × 3 lần | cùng 1 câu trả lời, 0,02–0,06 s (trước 5–31 s, 3 kiểu) |
| Unit | **377/377** (+ `TestMissingYears` 2, `TestDebugObservationY2030` 2, `test_client_ip` 4) |
| must_pass · 101 câu (so `after_cqfix_20261010`) | 19/19 · **0 đổi đường · 0 lộ gỡ lỗi**; 0-LLM đổi nội dung: chỉ #82 "Trí tuệ nhân tạo có tuyển sinh năm 2015 không?" (trước agent dao động → nay 0-LLM "chưa có dữ liệu … 2015 … 2024–2026", đúng) |
| Hội thoại 45 — đăng nhập / khách / NEUAI | **45/45 · 45/45 · 45/45** |
| Câu khó (dialogues_hard) | 26/27 (như trước) |
| profile_e2e · A/B chế độ A · g2_e2e · verify_all · security_test | 15/15 · **42/42** (36 câu 0-LLM) · 9/9 · 0 FAIL · 6/6 |
| security_auth · load_auth · smoke NEUAI | **52/52** (ca "XFF không lách rate limit" bắt được bản đầu tin XFF → sửa chỉ tin X-Real-IP) · 10/10 · ĐẠT |
| Giả lập qua proxy (X-Real-IP công khai, eval:true ×17) | eval bị bỏ qua, 429 từ lượt 16; IP khác hạn mức riêng; nội bộ không header không đổi |

**Tác dụng phụ đã gây (đã xử lý):** giả lập proxy ghi ~15 lượt "Điểm chuẩn CNTT 2030" vào FAQ log dùng chung (đúng như thiết kế: eval từ
IP ngoài bị bỏ qua) → khóa `điểm chuẩn cntt 2030` đã đưa vào danh sách xóa C3 (`data/staging/c3/c3_extra_20261012.py`).

## 3. Giới hạn
- "Điểm chuẩn CNTT 2025 và 2030" trả 2025 nhưng không nói 2030 chưa có (như trước).
- Tên ngành có dấu `*` ("Trí tuệ nhân tạo*") in thành `**…***` — giống mọi đường trả lời khác, chưa đổi.
- Proxy/HTTPS cho giao diện + đóng cổng 8018/8019: cần sudo → `docs/S9_HTTPS_PROXY_TUONG_LUA.md` (sau demo).
