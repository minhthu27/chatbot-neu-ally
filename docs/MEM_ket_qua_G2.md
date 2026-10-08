# Kết quả đợt G2 — admin "xác nhận đủ bước" + kiểm tra sẵn sàng khi đưa BẢNG vào (07/10/2026)

Trạng thái: **đạt trên 8923/8924 — CHỜ TÔI #G2** (thử panel theo `docs/MEM_huong_dan_kiem_thu.md` mục 3c). Chỉ làm cho BẢNG;
văn bản (PDF/DOCX) chưa áp dụng. Production: sau demo, cùng M1 + G1.

## 1. Quyết định đã chốt (07/10)
- Ngưỡng **≥ 95%** câu tự sinh phải đạt; dưới ngưỡng → **CHẶN Áp dụng / Lưu metadata** (`general_config.json` → `table_readiness.min_score`).
- Gợi ý nhãn cột: **chỉ tách từ tên cột** (`linh_vuc_chuyen_sau` → "Linh vuc chuyen sau", `diemChuan2024` → "Diem Chuan 2024"), không LLM — admin sửa lại cho đúng tiếng Việt.

## 2. Luồng đưa bảng vào (admin)
1. Tải file → phân tích (như cũ) → form "Cấu hình cho chatbot" được điền sẵn gợi ý: **loại bảng** (người / thực thể / chuỗi theo
   thời gian — đoán từ dữ liệu: khóa lặp + có cột năm → chuỗi; có cột email/SĐT → người), nhãn cột còn thiếu, cột năm.
2. Admin sửa/điền: mô tả, cột tên, nhãn tiếng Việt, **danh từ thực thể** (vd "ngành", "phòng"), cột phân biệt, **từ đồng nghĩa**
   cho cột, cột PII/ẩn, tick **"Đã xác nhận cột dữ liệu cá nhân"**.
3. Bấm **🔎 Kiểm tra sẵn sàng**:
   - **Bảng kiểm bắt buộc** (thiếu 1 mục → không chạy thử): mô tả · loại bảng · ≥ 1 cột tên · mọi cột hiển thị có nhãn ·
     khóa chính không trùng (bảng 1 dòng/thực thể; khóa trống chỉ cảnh báo) hoặc có cột phân biệt (bảng theo thời gian) ·
     danh từ thực thể (bảng không phải người) · đã xác nhận PII.
   - **Chạy thử** (chatbot `POST /admin/readiness-check`, 0 LLM, không ghi FAQ): dựng matcher TẠM = registry đang chạy + bảng mới;
     lấy 15 thực thể ngẫu nhiên → (a) gõ đúng tên có nhận ra không; (b) mỗi cột có nhãn: "<nhãn> của <tên>" (bảng 1 dòng) hoặc
     "<nhãn> <danh từ> <tên> năm <y>" (bảng theo thời gian) → câu trả lời qua CHÍNH đường trả lời của chatbot có chứa đúng giá trị ô;
     (c) **hồi quy**: tên thực thể của các bảng cũ vẫn khớp đúng bảng cũ (tên vốn đã trượt từ trước → cảnh báo, không tính).
   - Kết quả: % đạt, danh sách câu trượt + lý do, cảnh báo (nhãn trùng nhau, danh từ thực thể trùng bảng khác, dòng trống khóa).
4. **Áp dụng / Lưu** chỉ được khi có kết quả ĐẠT đúng **dấu vân tay** (file + metadata). Sửa bất kỳ ô nào sau khi kiểm tra →
   phải kiểm tra lại (giao diện xóa kết quả; server trả **409** nếu gọi thẳng API).

## 3. Sửa gì (tag `[G2`)
| File | Nội dung |
|---|---|
| `table_readiness.py` (mới) | `suggest_label`, `year_column`, `guess_kind`, `suggest_metadata`, `checklist`, `warnings`, `fingerprint` — không Flask, không LLM |
| `api8018.py` | `readiness_run` + `POST /admin/readiness-check` (`require_admin_auth`, `csv_path` phải nằm trong `data/`); `_year_col` (registry `year_column` > suy từ dữ liệu > "Nam") dùng cho nhánh bảng, `render_direct`, `table_ops`; Memory dùng `table_kind` nếu có |
| `admin_api.py` | `POST /admin/table-readiness` (mode `suggest` / `upload` / `existing`), log `data/processed/conflict/readiness_log.jsonl`; `_trd_gate` chặn trong `apply-structured-decisions` và `update-table-config` (trước mọi thao tác ghi) |
| `structured_data_pipeline.py` | `_g2_extra_meta`: lưu `table_kind`, `entity_nouns`, `year_column`, `column_synonyms`, `pii_confirmed` vào registry khi tạo bảng / sửa metadata |
| `frontend_dev/admin.html` | ô mới trong form (loại bảng, danh từ thực thể, cột năm, từ đồng nghĩa, xác nhận PII); khung "Kiểm tra sẵn sàng" ở form bảng mới và form sửa metadata; nút Áp dụng/Lưu bị chặn khi chưa ĐẠT |
| `general_config.json` | `table_readiness`: `enabled` true, `min_score` 0.95, `sample_n` 15 (tắt cổng chặn: `enabled=false`) |
| `data/staging/gdB/registry_gdB.json` | `table_kind` (giangvien = nguoi, nganh = chuoi_thoi_gian), nganh `year_column="Nam"` — registry production CHƯA đổi |
Sao lưu `*.before_g2` (api8018.py, admin_api.py, structured_data_pipeline.py, frontend_dev/admin.html).

## 4. Kết quả (8923/8924, 07/10)
| Tiêu chí | Kết quả |
|---|---|
| Unit | `tests/test_g2_readiness.py` 14/14; toàn bộ `tests/run_all.sh` PASS |
| E2E 8924 (`tests/eval/g2_e2e.py`, 2 bảng thử hư cấu trong `data/processed/tables_staging/g2test_*.csv`, KHÔNG Áp dụng thật) | **9/9**: gợi ý loại bảng đúng (thực thể / người), thiếu nhãn + PII → bảng kiểm trượt; Áp dụng khi chưa đạt → 409; đủ metadata → **100%** (phòng ban 75/75 câu, cán bộ 45/45); sửa metadata sau khi đạt → 409; Lưu metadata bảng có sẵn khi chưa đạt → 409 |
| Bảng thật (cấu hình staging) | giangvien **115/115** (thêm tạm nhãn cho `degree_year`, `academic_title_year`); nganh **93% — TRƯỢT** (xem mục 5) |
| Hồi quy | must_pass 19/19 · hội thoại 36/36 (75/75 lượt) · eval 101: 0 lỗi, 0 câu đổi đường đi, 0 câu đường trực tiếp đổi nội dung (42 câu khác chữ do LLM) · verify_all 22 PASS 0 FAIL · g1_scoped 7–8/8 (mục 6) |
| Thêm bảng mới không sửa code | ĐẠT: 2 bảng thử với tên cột lạ (`gioLamViec`, `chuc_nang_chinh`, `nam_cong_tac`) trả đúng 100% chỉ nhờ metadata |

## 5. Phát hiện về DỮ LIỆU (cần người dùng quyết định — chưa sửa)
- **nganh** — 3 tên không tìm lại được khi gõ đúng tên: `Quản trị điều hành thông minh (E0SOM)` (số 0 thay chữ O — gõ nhầm trong
  dữ liệu), `Kinh tế học (ngành Kinh tế)`, `Định phí Bảo hiểm & Quản trị rủi ro (Actuary)` (khớp nhầm sang 7340204). Hồi quy còn
  thấy `Khởi nghiệp và phát triển kinh doanh (BBAE)` vốn đã không khớp. → Khi G2 lên production, **Lưu metadata bảng nganh sẽ bị
  chặn** cho tới khi sửa dữ liệu/tên, hoặc admin tạm hạ `min_score` / tắt `enabled`.
- **giangvien** — cột `degree_year`, `academic_title_year` chưa có nhãn tiếng Việt → bảng kiểm chặn Lưu; 48 dòng trống email
  (khóa chính) → chỉ cảnh báo.
- Registry production chưa có `table_kind` → chế độ "existing" trên 8924 báo thiếu loại bảng cho cả 2 bảng (đúng như mong đợi;
  deploy sẽ chép từ registry staging).

## 6. Lưu ý / việc còn treo
- **Chưa làm phần văn bản** (đề xuất: lấy vài tên mục của văn bản vừa đẩy → câu "<tên mục> quy định gì" → nguồn trả về có văn bản đó).
- Kết quả ĐẠT lưu trong RAM của admin_api — restart 8019/8924 thì phải kiểm tra lại.
- 8924 dùng CHUNG dữ liệu với production: thử panel chỉ bấm "Kiểm tra sẵn sàng", KHÔNG bấm Áp dụng / Lưu.
- (G1, không do G2) `Quê quán của thầy Nguyễn Trung Tuấn`: LLM khoanh vùng ~3/6 lần liệt kê thẻ mà không nói rõ "chưa có quê quán".
  Hướng sửa: hậu kiểm — câu hỏi thuộc tính bảng không có cột mà câu trả lời không chứa cụm "chưa có/không có" → chèn câu nói rõ.
- (có từ khi đổi sang vLLM) eval #88 `Ngành Ngôn ngữ Trung Quốc ... 2024`: agent có lúc in kết quả thô của công cụ
  ("Kiểu dữ liệu cột Nam: int64…") → cần guard chặn câu trả lời dạng log công cụ.
