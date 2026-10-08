# Kết quả đợt M0 + M1 — nhớ ngữ cảnh hội thoại (07/10/2026)

Trạng thái: **đạt trên 8923/8924 — CHỜ TÔI (#M1): người dùng tự thử hội thoại trên 8924** (checklist
`docs/MEM_huong_dan_kiem_thu.md` mục 3). CHƯA lên production (theo quyết định Q1: sau demo). Có thể dùng làm
"bản xem trước" trong buổi demo qua 8924.

## 1. M0 — chuẩn bị (không đổi hành vi production)
| Việc | Chi tiết |
|---|---|
| Tách giao diện thử | `admin_api.py`: biến `FRONTEND_DIR` (mặc định `frontend` = 8019 như cũ; chặn đường dẫn ra ngoài repo). Bản sao `frontend_dev/` (chat.html, admin.html, css) chỉ 8924 dùng. Kiểm: 8924 phục vụ `frontend_dev`, 8019 vẫn `frontend` |
| `frontend_dev/chat.html` | trang mở từ 8924 tự gọi 8923 (`PORT_MAP`; 8019 → 8018 như cũ); KHÔNG gửi khóa admin `X-API-Key` kèm `/ask`, `/feedback`; hiện "🔎 Hiểu câu hỏi là: …" khi `meta.resolved_question` |
| Bộ test nối tiếp | `tests/eval/followup_cases.json` — 48 câu (Phụ lục A: 20 độc lập ×3 trạng thái phiên, 18 phụ thuộc, 4 câu mềm, 6 mơ hồ; gồm 14 câu khóa của `tests/test_followup.py`) |
| Bộ hội thoại | `tests/eval/dialogues.json` — 32 hội thoại / 65 lượt có kết quả mong đợi (số liệu đối chiếu bảng/QĐ 985); `tests/eval/run_dialogues.py` (`--ab` = xen kẽ bật/tắt bộ nhớ); `tests/eval/load_dialogues.py` (nhiều phiên song song) |
| Baseline code cũ | chạy bộ hội thoại với `memory_off` (luồng cũ) xen kẽ: **9/32 hội thoại, 40/65 lượt** |

## 2. M1 — bộ nhớ lõi (0 LLM)
| Thành phần | Nội dung |
|---|---|
| `memory/resolver.py` | nhận biết + viết lại câu: đại từ sau danh từ thực thể ("ngành đó", "thầy ấy", "người đó"), tỉnh lược ("còn năm 2023 thì sao?", "2025?", "thế còn phương thức XTKH1?", "còn ngành Marketing?", "còn chỉ tiêu thì sao?"), mở rộng ("kể thêm đi"), câu mềm ("chỉ tiêu bao nhiêu?", "email của thầy"). Danh xưng trái ("cô ấy" khi đang nói về thầy) → không gán. Mọi danh sách từ ở `general_config.json` khóa `memory.followup`; danh từ thực thể / nhãn cột / giá trị phương thức suy từ registry + dữ liệu (không tên bảng/cột trong code) |
| `memory/state.py` | trạng thái phiên (thực thể đang nói, câu trước đã giải) trong RAM, có lock + TTL 30 phút, lượt sau thắng khi 2 request cùng phiên chạy song song; không lưu văn bản câu trả lời |
| `api8018.py` (tag `[M1`) | trước K2: dấu hiệu bề mặt (< 1 ms) → câu nối tiếp không tra K2 bằng câu gốc; sau matcher: giải ngữ cảnh → câu đã giải tra **K2** + matcher lại → giữ ĐÚNG thực thể theo khóa chính (3 người trùng tên Nguyễn Quang Huy) → pipeline cũ. `meta.resolved_question`, `meta.context_mode`, `meta.followup_kind`; trace `memory_kind`/`resolved_question`; FAQ log ghi câu ĐÃ GIẢI |
| Sửa lỗi cũ | **H2** `get_session` có lock (trước: có thể `RuntimeError` khi đa luồng); **H4** không dựng thực thể rỗng khi `last_pk=None` (đường cũ) |
| Cờ | `memory.enable_memory` (general_config, **false** = production), env `MEMORY_ENABLE=1` (chỉ 8923); eval nội bộ gửi `"memory_off": true` → luồng cũ (A/B) |
| Test | `tests/test_memory.py` (13, gồm 48 câu); tổng unit **182/182** |

Lệch so với thiết kế (ghi rõ): JSON store + bộ ghi nền chuyển sang **M2** (M1 chưa có người dùng đăng nhập nên không có gì
cần lưu bền; khách chỉ giữ slot trong RAM đúng Q3). LLM viết lại câu mơ hồ: **chưa làm** (cờ `enable_llm_rewrite` = false;
câu mơ hồ đi pipeline như câu độc lập — hành vi như cũ).

## 3. Kết quả (8923, 07/10 10:47–11:17)
| Tiêu chí (báo cáo mục 7) | Kết quả |
|---|---|
| Hội thoại đa lượt ≥ 85% | **32/32 hội thoại, 65/65 lượt** (A/B xen kẽ; luồng cũ 9/32, 40/65) |
| Nhận biết nối tiếp: 0 báo nhầm câu khóa, recall ≥ 90% | 48/48 câu đúng loại; 0 báo nhầm ("đăng ký học thêm môn", "cho em hỏi thêm về học bổng" không còn bị nối) |
| Câu độc lập +≤ 5 ms | resolver + dấu hiệu: **p50 0,4 ms, p95 0,6 ms** (101 câu); **0/101 câu eval bị viết lại** kể cả khi phiên đang nói về 1 ngành |
| Đường 0-LLM vẫn 0-LLM; K2 | giống hệt (trừ #39/#49 đảo thứ tự bản ghi — có từ trước); K2 trúng cả qua câu nối tiếp ("còn CNTT thì sao?" → đã duyệt) |
| Eval 101 câu ×3 vs L0b | 0 lỗi, 0 chữ Hán, **0 câu đổi đường đi**, 0 câu đúng→sai (#21 1/3 "chưa có" = dao động agent như trước) |
| Nhiều phiên song song không lẫn trạng thái | `load_dialogues.py` 10 hội thoại đồng thời: **10/10** |
| must_pass · bộ học phí · tải 10 câu · bảo mật · verify_all | 19/19 · 30/31 (như L0b) · ĐẠT · 6/6 · 22 PASS 0 FAIL |
| Từ chối giữ nguyên qua câu nối tiếp | trường khác, dự đoán, PII ("địa chỉ nhà riêng của thầy ấy") đều từ chối đúng |

## 3b. Sửa sau khi người dùng thử trên 8924 (07/10 chiều)
| Người dùng gặp | Nguyên nhân | Sửa (cấu hình `memory.followup`) |
|---|---|---|
| "kinh nghiệm làm việc của thầy" (sau câu SĐT thầy Huy) → RAG chung, lẫn kinh nghiệm người khác | câu không có "thầy ấy"; "làm việc" bị coi là từ lạ → không giải | quy tắc **danh xưng trần** (`bare_person_words`: thầy, cô — so trên chữ CÓ DẤU vì "có" = "cô" khi bỏ dấu): câu ngắn có "thầy/cô" không kèm tên khi đang nói về 1 người → gắn người đó; thêm cụm thuộc tính người |
| "thầy bao nhiêu tuổi" (sau "thầy phạm thảo") → nhắc tên thầy Nguyễn Trung Tuấn | do HỆ THỐNG (không phải dữ liệu): câu không được gắn thầy Thảo → RAG chung kéo đoạn giới thiệu thầy Tuấn | cùng quy tắc trên → "thầy Phạm Thảo bao nhiêu tuổi" → thẻ thông tin đúng người. Còn tồn tại (có từ trước): bảng không có tuổi nhưng thẻ không nói rõ "không có thông tin tuổi" |
| "chỉ tiêu bao nhiêu?" → bảng chỉ tiêu mọi năm | câu mềm gắn ngành nhưng không mang năm | câu mềm mang theo năm của câu trước (đúng 1 năm, chỉ khi thuộc tính là CỘT của bảng có cột năm — "học phí" không bị gắn năm) → "Chỉ tiêu … năm 2024 là 150" |
Kiểm lại: unit 182/182 (bộ nối tiếp 52 câu); hội thoại **35/35, 71/71 lượt** (A/B: luồng cũ 9/35); 0/101 câu eval bị viết lại ở cả trạng thái
"đang nói về ngành" lẫn "đang nói về giảng viên"; must_pass 19/19. Sao lưu: `memory/resolver.py.before_mem1b`, `general_config.json.before_mem1b`.

## 4. Bản xem trước cho buổi demo (8924)
Đang chạy (07/10):
```
MEMORY_ENABLE=1 API_PORT=8923 REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json nohup .venv/bin/python api8018.py > api8923_dev.log 2>&1 &
FRONTEND_DIR=frontend_dev ADMIN_API_PORT=8924 API8018_BASE_URL=http://127.0.0.1:8923 nohup .venv/bin/python admin_api.py > admin8924_dev.log 2>&1 &
```
Truy cập qua tunnel (cổng 8923/8924 không mở ra ngoài). Câu gõ từ giao diện vào FAQ log thật → dọn sau demo bằng
`scripts/c3_delete_faq.py --groups "" --new-since <mốc>`. Đề xuất cảnh demo: hội thoại #1, #4, #7, #10 trong checklist.

## 5. Lưu ý vận hành
- Code trên đĩa giờ là **M1** (`api8018.py`, `admin_api.py`, `memory/`, `general_config.json` khóa `memory`). Production
  8018/8019 vẫn chạy L0b trong RAM. Nếu cần restart production trước khi M1 được duyệt lên: `L0B_FROM_RELEASE=1 bash
  scripts/deploy_l0b.sh` (tự sao lưu code M1 thành `*.wip_<ts>`, chép bản L0b; báo Claude để khôi phục M1). Nếu lỡ restart
  8018 bằng code M1: bộ nhớ vẫn TẮT (`enable_memory=false`), hành vi như L0b + 2 sửa lỗi H2/H4.
- Sao lưu: `api8018.py.before_mem1`, `admin_api.py.before_mem1`, `general_config.json.before_mem1`.
- Tiếp theo: M2 (đăng nhập email/mật khẩu + JSON store + bộ ghi nền) → M3 (lịch sử phía server + UI) trên 8923/8924;
  đóng băng code 11/10.
