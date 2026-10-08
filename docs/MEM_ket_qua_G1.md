# Kết quả đợt G1 — trả lời câu hỏi về 1 thực thể theo DỮ LIỆU (07/10/2026)

Trạng thái: **đạt trên 8923 — CHỜ TÔI #G1** (thử câu giảng viên trên 8924, checklist `docs/MEM_huong_dan_kiem_thu.md` mục 3b).
Kế hoạch: `~/.claude/plans/c-n-nh-c-l-i-m-t-sorted-sunrise.md`. Production: sau demo (cùng M1).

## 1. Vấn đề và hướng xử lý
"thầy bao nhiêu tuổi" → hệ thống trả CẢ THẺ thông tin. Gốc rễ (có từ trước): đường trả lời 1 người ghi cứng tên cột của bảng giảng
viên trong code (`_SP_FIELD_PATTERNS_DEFAULT`, `_SP_FIELD_ORDER`, `_SP_YESNO_TARGETS`, `honorific_for`, `_sp_field_sentence`…);
câu không khớp mẫu → thẻ đầy đủ. Bỏ hướng vá "danh sách trường không có" (overfit). Thay bằng:
1. **Mọi quy tắc riêng của bảng nằm trong registry của bảng đó** (dữ liệu, admin sửa được), code chỉ đọc registry.
2. **Câu chưa khớp cột/mục nào → 1 lượt LLM khoanh vùng**: chỉ dòng dữ liệu + tài liệu của đúng thực thể (dùng lại `SYNTH_PROMPT`
   qua đường `PERSON_RAG_MARKER` đã có, guard số liệu vẫn chạy), kèm 1 dòng dữ kiện "thông tin được hỏi mà bảng không có cột tương ứng".

## 2. Sửa gì (tag `[G1`)
| | Nội dung |
|---|---|
| Nhận diện cột | `_sp_patterns(cfg)`: `field_patterns` của registry (bảng chưa khai → mẫu cũ, dự phòng) + **tự sinh từ `column_labels`** + `column_synonyms` (cụm đồng nghĩa) + cấu hình chung |
| Câu trả lời 1 cột | `field_sentences` (mẫu `{name}`, `{value}`, `{who}`, `{unit_suffix}`) + `unit_suffix_rule`; thiếu mẫu → câu chung "{Nhãn} của {tên} là {giá trị}." |
| Có/không, danh xưng, chức vụ | `yesno_targets`, `yesno_labels`, `yesno_fallback_column`, `honorific_rules`, `label_lower`, `role_subject_column`, `group_columns` |
| Registry | chuyển toàn bộ quy tắc giảng viên thành dữ liệu trong `data/staging/gdB/registry_gdB.json` → `giangvien` (registry production CHƯA đổi — làm khi deploy) |
| LLM khoanh vùng | `_sp_scoped_ok` (cờ `general_config.json` `single_person.enable_scoped_llm`; chỉ câu hỏi đích danh, không có/không, không khớp cột, không yêu cầu tổng hợp); `uncovered_content(min_words=1)` tính cả đoạn 1 từ ("tuổi"), bỏ từ hỏi thuần theo `single_person.question_words_ignore`; câu B1 có khoảng trống nhưng người đó không có tài liệu → cũng LLM khoanh vùng (trước: thẻ) |
| Memory | thuộc tính = nhãn cột + `column_synonyms` của registry (bảng mới tự hiểu) |
| Test | `tests/test_g1_generic.py` (9): **bảng giả mới chỉ có `column_labels`** → hỏi cột lạ đúng giá trị, không đụng cột PII, hỏi thứ không có → LLM khoanh vùng; `tests/eval/g1_scoped.py` (8 câu) |
Sao lưu `*.before_g1` (api8018.py, general_config.json, registry_gdB.json, memory/resolver.py).

## 3. Kết quả (8923, 07/10 12:27–12:47)
| Tiêu chí | Kết quả |
|---|---|
| Tương đương template cũ (0 LLM) | **0/22.134 câu khác** (1.054 giảng viên × 21 kiểu câu: email, SĐT, đơn vị, học vị, học hàm, chức vụ, có/không, thông tin về, là ai…) |
| Câu dữ liệu không có (tuổi, năm sinh, số con, quê quán, sở thích) + có/không chức vụ + câu khớp cột | **24/24** (3 lần): nói rõ chưa có thông tin, đúng người, không bịa, không nhắc người khác; câu khớp cột vẫn 0 LLM (~0,25 s); LLM khoanh vùng ~0,8–2,2 s |
| Unit | **191/191** |
| Eval 101 câu ×3 vs M1 | 0 lỗi, 0 câu đúng→sai. Câu giảng viên đổi: **#31** "học hàm học vị gì" — trước BỎ SÓT học hàm Phó giáo sư, nay đủ; **#35**, **#50** — trước thẻ đầy đủ, nay trả lời thẳng câu hỏi; #37/#38/#48 dao động agent/LLM; #39/#49 thứ tự bản ghi (đã biết) |
| must_pass · hội thoại · bộ học phí | 19/19 · 35/35 (71/71 lượt) · 30/31 (như trước) |
| Tải 10 câu · 10 phiên song song · bảo mật · verify_all | ĐẠT · 10/10 · 6/6 · 22 PASS 0 FAIL |

## 4. Thêm bảng mới về sau (không sửa code)
Admin đẩy bảng → khai ở panel "Cấu hình cho chatbot": cột khóa, cột tên, `column_labels` cho mọi cột hiển thị, cột PII
(tối thiểu). Khi đó: hỏi "<nhãn cột> của <tên>" → trả đúng giá trị (0 LLM); hỏi thứ bảng không có → LLM khoanh vùng nói "chưa có";
câu nối tiếp (M1) hiểu nhãn cột. Tùy chọn để câu chữ tự nhiên hơn: `column_synonyms`, `field_sentences`, `honorific_rules`.
**Còn thiếu (G2, kế hoạch 09–10/10):** panel chưa có ô cho `entity_nouns`/`column_synonyms`/mẫu câu và chưa có "kiểm tra sẵn sàng"
tự sinh câu hỏi từ dữ liệu — hiện các khóa này phải sửa trong registry.

## 5. Lưu ý vận hành
- Code trên đĩa = M1 + G1; production vẫn L0b. Registry production chưa có khóa mới → nếu lỡ restart 8018 bằng code này, đường giảng
  viên chạy mẫu dự phòng (y hệt cũ) và LLM khoanh vùng BẬT (cờ trong general_config dùng chung) — tắt nhanh: `single_person.enable_scoped_llm=false`.
- Deploy (sau demo): script sẽ chép khóa `giangvien` từ registry staging sang `registry.json`, rồi bỏ mẫu dự phòng trong code.
- Còn ghi cứng (chưa chuyển, ít ảnh hưởng bảng mới): `is_generic_hieu_truong` (alias "hiệu trưởng" → Giám đốc Đại học),
  `_PERSON_HONORIFIC_*` (danh xưng tiếng Việt chung, không thuộc bảng nào).
