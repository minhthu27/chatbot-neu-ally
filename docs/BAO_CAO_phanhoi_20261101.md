# Đợt phanhoi — rút ngắn câu giới thiệu trường/khoa/ngành (01/11/2026, staging)

Gốc: `staging/bgd` (chưa deploy). Chạy thử ở 8923 từ `staging/phanhoi`. Không đụng 8018/8019/8924/production.

## File thay đổi (trong staging/phanhoi)
| File | Thay đổi |
|---|---|
| `intro_answer.py` (mới) | Nhận diện câu giới thiệu (từ khóa ý hỏi + danh từ loại trường/khoa/ngành, loại trừ câu tra cứu/thống kê/liệt kê/thuộc tính); sinh dòng yêu cầu độ dài (200/180/150 từ); khóa tên thực thể để lọc ngữ cảnh. Cấu hình `rag.intro_length` {enabled, words, triggers, exclude}. |
| `api8018.py` (`.before_phanhoi`) | `synthesize_answer`: nối yêu cầu độ dài vào cuối phần người dùng (tiền tố prompt không đổi); `_intro_context_filter` + hook trong `_rag_retrieve_impl` (cờ `rag.enable_intro_context_filter`); `_trace_finish` thêm `synth_tok_per_s`; `_trace_usage` thêm `router_prompt_tokens/router_tokens`; TRACE mới `intro_kind, intro_words, ctx_dropped`. |
| `tests/test_phanhoi_intro.py` (mới) | 5 test nhận diện/cấu hình/lọc. |
| `tests/eval/phanhoi_q.csv` (mới) | 30 câu: 16 giới thiệu + 14 đối chứng. |

## Kết quả (cùng 30 câu, cùng LLM; ~65 lời gọi trước + ~68 sau)
- 16 câu giới thiệu: tổng thời gian (bỏ A01 lần đầu 53,8 s và A14 vì nhiễu) **92,6 s → 36,3 s** (−61%); trung bình 5,8 → 2,3 s. Câu trả lời 242–775 từ → 128–291 từ; token ra 300–1024 → 160–362.
- Ngữ cảnh gửi LLM: giảm ở 15/16 câu (vd "trường công nghệ" 12.580 → 3.541 ký tự; "trường KT&QLC" 11.715 → 1.612); A12 (giới thiệu cả trường) không đổi vì không xác định được mục.
- 14 câu đối chứng: ngữ cảnh y hệt, số từ ±0 (B02 82→124 từ, B09 137→120 là biến thiên LLM), thời gian tổng 95,0 → 89,2 s (nhiễu máy chủ). Không câu nào bị giới hạn nhầm.
- Tốc độ sinh ~100–118 token/s (TRACE mới); lần đầu hôm 31/10 chỉ 29–49 token/s do máy chủ bận.

## Chất lượng bị ảnh hưởng (cần biết)
- Mô tả ngắn hơn có chủ đích: bỏ lịch sử/sứ mệnh/chi tiết học phần; **danh sách khoa/ngành trực thuộc vẫn đủ** (A01: đủ 6 khoa + ngành; A04: đủ 4 ngành).
- A12 "giới thiệu về Đại học KTQD": mất đoạn liệt kê các chương trình liên kết quốc tế và quy chế mà bản cũ có (giữ thông điệp, danh hiệu, 3 đơn vị).
- A04: câu "Khoa hiện quản lý các đơn vị và ngành…" hơi gượng; A08/A09 chỉ 1 đoạn (đúng ý "giới thiệu ngành" ngắn).
- Câu A14 ("ngành … là gì") và B09/B14 đi nhiều lời gọi LLM (agent bảng/fallback) — không liên quan đợt này.
- 1 lần HTTP 429 (rate limit) ở B02, thử lại tự động.

## Việc còn lại
Chưa deploy. Muốn giữ A12 dài hơn: tăng `rag.intro_length.words.truong` (vd 260). Tắt nhanh: `rag.intro_length.enabled=false` / `rag.enable_intro_context_filter=false`.

---
# Bổ sung 01/11 (chiều): instov + unitq — câu về CHÍNH trường (staging/phanhoi_newdata, 8923 đang chạy)

Nguyên nhân gốc: danh sách trường thành viên là đoạn rất ngắn, không có chữ "giới thiệu"/tên trường -> hạng tìm kiếm phụ thuộc may rủi từ ngữ ("gồm những trường nào" hạng 6; "có những trường nào" hạng 18; "NEU có mấy trường" mất hẳn). Ngoài ra 8923 trước đó chạy bản sao dữ liệu cũ (27/10) nên không thấy dữ liệu mới sửa qua admin 8924.

| File | Thay đổi |
|---|---|
| `intro_answer.py` | `whole_institution` (giới thiệu CHÍNH trường), `unit_question` (liệt kê đơn vị của chính trường: "có những trường/viện/khoa… nào"), danh từ loại cấu hình `rag.institution_unit_nouns` |
| `api8018.py` (`.before_unitq`, `.before_instov`) | `_institution_overview_extra`: câu giới thiệu cả trường -> đoạn đầu mỗi mục cấp 1 của tài liệu loại "Giới thiệu" có tên chứa tên trường (≤ 8 mục, 3.600 ký tự); câu liệt kê đơn vị -> chỉ các mục có TIÊU ĐỀ chứa loại đơn vị (≤ 3 đoạn/mục, 2.500 ký tự). Chèn sau các bước mở rộng; bỏ qua cổng "chưa đủ căn cứ" khi đã có mục khớp (`inst_evidence`). Cờ `rag.enable_institution_overview`, `rag.enable_institution_unit_list`. TRACE `inst_overview`, `inst_unit`. |
| `table_query.py` (`.before_unitq`) | "NEU có mấy trường" không còn bị đếm cả bảng ("1054 giảng viên"): đếm không điều kiện + từ dừng mang nghĩa bị bỏ + không danh từ thực thể -> giao đường khác. "Có bao nhiêu giảng viên của trường" vẫn đếm. |
| `tests/test_phanhoi_intro.py`, `tests/test_unitq_count.py` | thêm 11 + 3 test |

Kết quả 8923 (3 trường = Công nghệ, Kinh tế và Quản lý công, Kinh doanh):
- Đủ 3/3: giới thiệu về Đại học KTQD / NEU / Đại học Kinh tế Quốc dân / tổng quan / ĐHKTQD; "Đại học KTQD có những trường nào / có mấy trường", "NEU có mấy trường", "gồm những trường nào", "Các trường thành viên của …", "NEU có bao nhiêu trường thành viên". 1,3–4,0 s.
- Không đổi: "Trường Công nghệ có những khoa nào", "Đại học Bách Khoa có những trường nào" (từ chối), "Đại học KTQD có bao nhiêu trung tâm", giới thiệu trường/khoa/ngành; bộ 30 câu: 2 câu khác (đều nhiễu LLM); 187 câu nhanh: khác biệt chỉ do dữ liệu Ban Giám đốc/diễn đạt; 753 test, chỉ `test_vien_truong` (test gắn dữ liệu cũ).
- ~110 lời gọi chat/completions cho đợt bổ sung này.
- Chưa deploy. Gồm cả bgd + phanhoi.
