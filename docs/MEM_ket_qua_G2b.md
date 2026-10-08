# Kết quả đợt G2b — nhận diện tên ngành / bộ lọc / chặn nhầm (08/10/2026)

Trạng thái: **đạt trên 8923/8924 — CHỜ NGƯỜI DÙNG thử lại** các câu ngành trên 8924 (checklist `docs/MEM_huong_dan_kiem_thu.md` mục 3c).
Lý do làm: A/B `docs/MEM_ab_bang_vs_rag.md` cho thấy lỗi của đường bảng là lỗi code tổng quát, không phải do tách bảng —
người dùng duyệt sửa (giữ bảng structured là nguồn sự thật; không dùng fuzzy để tự chọn thực thể). Production: sau demo.

## 1. Sửa gì (tag `[G2b`, sao lưu `*.before_g2b`: api8018.py, multi_entity_matcher.py, patterns.py, general_config.json, registry_gdB.json)
| Mục | Lỗi gốc | Sửa (tổng quát, không liệt kê tên) |
|---|---|---|
| F1 khớp tên | tên kết thúc bằng ")" không bao giờ khớp (ranh giới `\b`) — 23/115 tên ngành; "&", "/" | `match_norm()` bỏ dấu câu tách từ ở cả khóa lẫn câu hỏi; khớp nguyên cụm bằng `(?<!\w)…(?!\w)`; **giữ "\*"** (có nghĩa: "Quản trị khách sạn\*\*" là chương trình riêng) và "-" nối chữ; biến thể "&"→"và", "e-som"/"e som"/"esom" |
| F2 bí danh | "E-SOM", "BBAE", "Quản trị điều hành thông minh" không có khóa | tự sinh từ CẤU TRÚC tên: trong ngoặc, bỏ ngoặc, bỏ đuôi "/…"; **chỉ nhận khi trỏ đúng 1 mã** và không trùng tên/khóa của mã khác (vd "ngành Kinh tế" → 3 mã → bỏ); registry tùy chọn `entity_aliases`; cờ `matcher.auto_aliases` |
| F2b danh sách | "các ngành Kinh tế quốc tế **và Marketing**" — tên 1 từ (khóa yếu) sau "và" bị bỏ | khóa yếu được neo khi nối (và/hoặc/,) với 1 tên đã khớp của cùng bảng; xét lại khóa yếu sau khi biết hết các tên khác; "kỷ luật", "chiến lược marketing" vẫn không khớp |
| F0 khoảng năm | "từ năm 2021 đến **năm** 2024" chỉ lấy 2 mốc | `patterns.YEAR_RANGE` nhận "đến (hết) năm" |
| F0 phương thức | registry ghi `'Chuan'`, dữ liệu `'Chuẩn'` → bộ lọc ra rỗng, bỏ qua lặng lẽ; "XTKH1" không lọc | `apply_categorical_filters`: so chữ đã chuẩn hóa, tiền tố (XTKH→XTKH1..n), dùng bộ dò nhóm của `table_ops` (giá trị cụ thể/bí danh), bỏ từ khóa nằm trọn trong nhãn cột ("điểm **chuẩn**") |
| F0b không có dữ liệu | "XTKH1 năm 2025" (không có) → agent tự diễn / in log | `_filter_no_data`: năm + phương thức mà bảng không có dòng → code trả "không có … ; chỉ có ở các năm …" (0 LLM) |
| F3 log agent | agent trượt kiểm tra → trả nguyên Observation (`nan`, "Kiểu dữ liệu cột…") | `_agent_safe_observation`: có dấu hiệu bản in gỡ lỗi → câu "chưa xác định chắc chắn" + gợi ý tên gần (chỉ gợi ý, không tự trả lời; không gợi ý tên người) |
| F6 chặn nhầm | từ khóa trường khác `"thuong mai"` chặn mọi câu có ngành *Thương mại điện tử* / *Kinh doanh thương mại* | chỉ chặn khi lần xuất hiện KHÔNG nằm trọn trong tên 1 thực thể của bảng (`matcher.name_spans`) — "Đại học Thương mại" vẫn chặn |
| F4 dữ liệu | giangvien thiếu nhãn 2 cột năm | registry staging: `degree_year` = "Năm nhận học vị", `academic_title_year` = "Năm nhận học hàm" (48 dòng trống email: chấp nhận) |
| F5 readiness | chỉ thử tên đầy đủ | thử thêm tên ở năm/dòng khác của cùng mã + bí danh |

## 2. Kết quả
**A/B (cùng bộ 42 câu × 2 lượt, đáp án pandas từ CSV, chấm tự động — `tests/eval/ab_table_vs_rag*.json`):**
| Nhóm | A trước G2b | **A sau G2b** | B (gộp vào RAG, sau G2b) |
|---|---|---|---|
| Tra 1 điểm | 100% | **100%** | 100% |
| Nhiều năm | 0% | **100%** | 100% |
| Nhiều phương thức | 100% | **100%** | 75% |
| So sánh 2–3 ngành | 33% | **92%** | 83% |
| Max/min | 100% | **100%** | 0% |
| Tên khó (ngoặc, &, /, -, bí danh, đổi tên) | 54% | **100%** | 83% |
| **Tổng** | 63% | **99% (83/84)** | 75% |
| Độ trễ p50 · câu 0-LLM | 0,17 s · 52/84 | **0,02 s · 66/84** | 2,0 s · 0/84 |
Câu trượt duy nhất còn lại: so sánh 3 ngành (HTTTQL, Bất động sản, KHMT 2023) 1/2 lượt — đi agent LLM (xem mục 4).
Ca bắt buộc: E-SOM 2026 → EP07 **25.8** · Actuary 2025 → EP02 **25.5** · Actuary EP02 2025 → chỉ EP02 · BBAE 2025 → EP01 **24.92** ·
EP02 2026 (tên mới) → 26.44 · "Kinh tế học (ngành Kinh tế)" 2026 → 26.64 — tất cả đúng, đường trực tiếp, 0 LLM.

| Hồi quy (8923/8924) | Kết quả |
|---|---|
| Unit | **219/219** (mới: `tests/test_g2b_names.py` 14 — bảng giả tên lạ + ca thật) |
| Tự khớp toàn bảng (gõ đúng tên) | nganh **0/112** không nhận ra (trước 23/115) · giangvien **0/1.006** |
| Readiness | nganh **100%** (trước 93% — TRƯỢT) · giangvien 100% |
| must_pass · hội thoại | 19/19 (1 lượt 18/19 dao động, chạy lại 2 lần 19/19) · **36/36 (75/75 lượt)** — #29 "XTKH1 thì sao?" nay trả bằng code |
| eval 101 | 0 lỗi · 0 câu đổi đường đi · 0 câu đường trực tiếp đổi nội dung (54 câu khác chữ do LLM) |
| g1_scoped · g2_e2e · verify_all | 7–8/8 (dao động có sẵn từ G1, cùng đường như trước) · 9/9 · 22 PASS 0 FAIL |

## 3. Đổi hành vi cần biết
- Câu nêu phương thức nay **được lọc thật** ("điểm chuẩn phương thức Chuẩn …" chỉ trả dòng Chuẩn; "XTKH1" chỉ XTKH1). Câu chỉ nói
  "điểm chuẩn ngành X năm Y" vẫn trả mọi phương thức như cũ.
- Tên trùng giữa các mã vẫn trả cả hai để người dùng chọn ("Quản trị khách sạn" → 7810201 và POHE1; gõ "Quản trị khách sạn\*\*" → POHE1).
- Agent trượt kiểm tra số + có bản in gỡ lỗi → câu "chưa xác định chắc chắn" thay vì bảng thô (vd eval #22 "3 năm gần nhất CNTT tăng
  hay giảm" có lượt trả câu này — trước đó trả bảng thô có `nan`).

## 4. Còn lại / đề xuất (chưa làm — chờ duyệt)
- So sánh **≥ 3 ngành** vẫn đi agent LLM (`table_ops._compare_two` chỉ 2 ngành) → đề xuất mở rộng so sánh N ngành bằng code.
- Câu xu hướng ("N năm gần nhất tăng hay giảm") đi agent → đề xuất phép "xu hướng" trong `table_ops`.
- Deploy (sau demo, cùng M1/G1/G2): registry production cần `table_kind`, `year_column`, nhãn giangvien từ registry staging;
  `matcher.auto_aliases` mặc định bật (tắt nhanh: `general_config.json` → `matcher.auto_aliases=false`).

## 5. G2c — so sánh N thực thể bằng code (08/10, người dùng duyệt sau khi xét overfit)
- `table_ops._compare_many` (≥ 3 thực thể, trần `comparison_defaults.max_compare_entities`, mặc định 6): chỉ đọc registry (cột khóa/tên,
  cột đo, cột năm, `group_column`, `cross_entity_exclude_nonnull`) — không có gì riêng của bảng ngành. Mỗi (năm, nhóm): giá trị NGUYÊN VĂN
  từng thực thể, cao nhất / thấp nhất + chênh lệch; dòng bị loại trừ ghi lý do, không xếp hạng; thiếu dữ liệu nói rõ; trùng tên hiển thị
  -> kèm mã. Bảng không có cột số -> None (đi đường cũ). **2 thực thể giữ nguyên `_compare_two`.**
- Từ dừng của miền (điểm, thpt, xét tuyển, tuyển sinh…) chuyển từ code sang `general_config.json` → `matcher.table_ops_stopwords`.
- Sửa lỗi có sẵn: thực thể không có dòng ở năm/nhóm được hỏi -> pandas `KeyError` (lọc DataFrame rỗng) -> câu bị đẩy sang agent LLM.
  Nay trả bằng code "… không có dữ liệu".
- Đối chiếu 400 câu (so sánh 2 ngành, cao nhất, đếm…) bản cũ vs mới: 272 giống hệt; 128 khác = ĐÚNG các câu bản cũ ném lỗi.
- Test: `tests/test_g2c_compare_n.py` (bảng "giá vé" giả: 4 tuyến, không cột năm, không cột số, trần số thực thể); unit **225/225**.
- Hồi quy: must_pass 19/19 · hội thoại 36/36 · g1_scoped 8/8 ×2 · g2_e2e 9/9 · readiness nganh/giangvien 100% · verify_all 0 FAIL ·
  eval 101: 0 lỗi, 0 đổi đường đi, 0 đổi nội dung đường trực tiếp.
- **A/B đường A: 100% (84/84)**, p50 0,02 s, p95 0,25 s; 72/84 câu 0 LLM (12 câu cao nhất/thấp nhất chỉ dùng LLM router chọn bảng,
  số do code tính). Kết quả: `tests/eval/ab_table_vs_rag_g2c_A_20261008.json`.
- Sao lưu `table_ops.py.before_g2c`, `general_config.json.before_g2c`. Xu hướng ("N năm gần nhất tăng/giảm"): bỏ qua theo quyết định người dùng.
