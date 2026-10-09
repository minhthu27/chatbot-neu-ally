# mem4 — Sửa lỗi ghi nhớ ngữ cảnh sau kiểm thử thực tế (09/10/2026)

Trạng thái: **XONG trên dev 8923/8924 — CHỜ NGƯỜI DÙNG xem kết quả.** Chưa triển khai production; 8018/8019 không bị tác động
(production = bản M3 do người dùng deploy 09/10 06:36, `release_m3/`; đăng nhập TẮT, nhớ ngữ cảnh TẮT).

## 1. Nguyên nhân đã xử lý
| Lỗi | Nguyên nhân gốc (bằng chứng: trace 8923) | Sửa |
|---|---|---|
| A — mất ngữ cảnh sau lượt thất bại | (a) "Thế năm 2023?" bị xếp `standalone`: danh sách mở đầu tỉnh lược thiếu "thế"/"vậy" đứng một mình. (b) Sau mọi lượt, `_mem_after_answer` ghi đè `last_resolved` và đặt `focus=None` kể cả khi lượt đó không có kết quả → lượt 4 thành "Thế năm 2024?" | **Sửa 1**: `memory.followup.short_ellipsis_leads = ["thế","vậy"]` — chỉ là tỉnh lược khi phần còn lại ≤ 3 từ nội dung, so trên **chữ có dấu** ("vay vốn" ≠ "vậy", "thẻ" ≠ "thế"). **Sửa 2**: lượt "không có kết quả" (agent không chắc, tiêu chí không có trong bảng, không thấy trong văn bản đang xét) và KHÔNG xác định được thực thể mới → giữ nguyên `focus` / `last_resolved`; lượt có thực thể mới vẫn cập nhật; lượt hỏi cả bảng CÓ kết quả vẫn xóa `focus` như cũ |
| B — "Còn học vị và học hàm của thầy?" → thống kê toàn bộ giảng viên nam | Nhánh tỉnh lược không hiểu "và" + "thầy" → trả `ambiguous` và `resolve()` DỪNG, quy tắc "danh xưng trần" phía sau không được thử | **Sửa 3**: tỉnh lược không giải được → thử tiếp các quy tắc sau. Chống gắn nhầm: danh xưng số nhiều (`memory.followup.plural_markers`: các, những, mọi…; "thầy cô") không gắn 1 người; danh xưng trái / chưa có ai / người không xác định → **hỏi lại** "Bạn đang hỏi về thầy/cô nào?…" (0 LLM, giữ ngữ cảnh cũ) — trừ khi câu đã nêu tên người; câu có ≥ 2 người hoặc quá hạn 10 phút / quá dài → không gắn |
| C — câu nối tiếp lấy sai quy định | Trạng thái chỉ nhớ thực thể bảng, KHÔNG có slot văn bản (thiết kế có `doc_topic`, M1 chưa làm) → câu không được viết lại, RAG tìm theo câu gốc → 756/QĐ | **Sửa 4**: slot `doc` = văn bản chủ đạo của lượt RAG (trích dẫn đầu chiếm ≥ 50%, `memory.doc_topic.min_share`). Câu nối tiếp (còn / thế còn… / … thì sao / kể thêm / "quy định đó") không có thực thể, không nhắc người, KHÔNG nêu văn bản khác (số hiệu khác, hoặc từ chỉ loại văn bản + cụm đặc trưng tên văn bản khác) → viết lại "… (theo Quyết định 1786/QĐ-ĐHKTQD)", đi thẳng RAG và **lọc CHẶT** theo số hiệu: không tự bỏ lọc, loại mọi đoạn của văn bản khác; lọc ra rỗng → "Mình chưa tìm thấy thông tin phù hợp trong văn bản đang trao đổi (…). Nếu bạn muốn tra cứu trong các văn bản khác… hãy hỏi lại câu hỏi đầy đủ" |

Thêm (giữ K2 cho sửa 1): câu có dấu hiệu nối tiếp nhưng KHÔNG viết lại được → vẫn tra câu trả lời đã duyệt (K2) bằng câu gốc như câu thường.

**Lỗi phát sinh trong quá trình và đã sửa (trước khi báo cáo):** (1) unit test bắt "vay vốn sinh viên" bị coi là "vậy…" → chuyển sang so chữ có dấu.
(2) Hồi quy 101 câu bắt **#91** ("…địa chỉ nhà riêng của Bùi Cẩm Vân tôi là người nhà của cô ấy") đổi từ từ chối PII sang hỏi lại
"thầy/cô nào" → chỉ hỏi lại khi câu KHÔNG có thực thể người; chạy lại: #91 về `refused:pii` ở cả 2 chế độ.

## 2. File thay đổi (sao lưu `*.before_mem4`)
`memory/resolver.py` · `api8018.py` (resolver adapter `doc_other_mentioned`, hỏi lại người, lọc chặt RAG + router, đánh dấu
không có kết quả, slot văn bản, K2 cho câu không viết lại được) · `general_config.json` (`memory.followup.short_ellipsis_leads`,
`plural_markers`; `memory.doc_topic`) · `tests/test_memory.py` (+13) · `tests/eval/dialogues.json` (+9 hội thoại #37–#45) ·
`tests/eval/run_dialogues.py` (`resolved_not`, `--only`). Production đọc `general_config.json` nhưng đang tắt nhớ ngữ cảnh → khóa mới không có tác dụng.

## 3. Trước / sau từng hội thoại lỗi (chế độ đăng nhập; trước = code M3 trên 8923)
| # | Hội thoại | Trước | Sau |
|---|---|---|---|
| 37 | A: CNTT 2025 → 2024 → "Thế năm 2023?" → "Còn năm 2024?" | FAIL: lượt 3 standalone, lượt 4 "Thế năm 2024?" | PASS: 35.3 → 35.17, "Hiểu câu hỏi là: Điểm chuẩn ngành CNTT năm 2023/2024" |
| 38 | Đổi ngành → hỏi tiếp → quay lại CNTT | PASS (đã sửa kỳ vọng lượt 2: câu đủ ngành + năm không cần viết lại) | PASS |
| 39 | B: Nguyễn Trung Tuấn … "Còn học vị và học hàm của thầy?" | FAIL: thống kê cả bảng | PASS: "Học vị: Tiến sĩ · Học hàm: chưa có thông tin trong dữ liệu" |
| 40 | Đổi giảng viên; "Học vị của các thầy là gì?" | FAIL: gắn nhầm "các thầy Nguyễn Trung Tuấn" | PASS: không gắn |
| 41 | "Còn học vị của cô ấy?" sau thầy Tuấn → "Email của thầy là gì?" | FAIL: đoán + phá ngữ cảnh, lượt 3 mất thầy Tuấn | PASS: hỏi lại "thầy/cô nào?", lượt 3 vẫn thầy Tuấn |
| 42 | C: liêm chính học thuật → "Còn trường hợp vi phạm thì sao?" | FAIL: trả theo 756/QĐ | PASS: "… (theo Quyết định 1786/QĐ-ĐHKTQD)", nội dung xử lý vi phạm của 1786 |
| 43 | Nêu văn bản khác ("Còn quy chế người học thì sao?"); câu độc lập sau RAG | PASS | PASS (không gắn 1786) |
| 44 | Câu nối tiếp sau lượt tra bảng không gắn văn bản cũ | PASS | PASS |
| 45 | "Thế nào là học phần tiên quyết?", "Vậy điểm chuẩn ngành Marketing 2025…" | PASS | PASS |
| | **Tổng 9 hội thoại mới** | **3/9 · 22/30 lượt** | **9/9 · 30/30 lượt** |

## 4. Kiểm thử (dev 8923/8924, so baseline M3)
| Bộ | Trước (M3) | Sau (mem4) |
|---|---|---|
| Unit | 285/285 | **298/298** (+13: Sửa 1–4, đối chứng, lọc chặt không bỏ lọc) |
| must_pass | 19/19 | **19/19** (bật và tắt đăng nhập, ×2) |
| Hội thoại đăng nhập / khách login_required / khách legacy | 36/36 mỗi chế độ | **45/45 (105/105 lượt)** mỗi chế độ, chạy 2 lần |
| Hồi quy 101 câu (bật / tắt) | — | 0 lỗi · **0 đổi đường** · **0 câu 0-LLM đổi nội dung** · 43 / 42 khác chữ (đường LLM); không câu nào chuyển sang "không có dữ liệu" ở cả 2 lượt so mọi baseline. #21 dao động agent (1 lượt "chưa có dữ liệu") → chạy lại ×3: 3/3 đúng như cũ (dao động đã ghi từ M1) |
| A/B bảng (chế độ A) | 84/84 | **84/84** |
| Readiness · g2_e2e · g1_scoped | 100% · 9/9 · 8/8 | **100% · 9/9 · 8/8** |
| security_auth · security_test · verify_all | 46/46 · 6/6 · 0 FAIL | **46/46 · 6/6 · 0 FAIL** (bật và tắt) |
| load_auth (10 người song song) · load_test | 10/10 · ĐẠT | **10/10 · ĐẠT** |

Chạy chưa được / không chạy: không có. A/B, readiness, security, tải chạy trước lần sửa #91 (sửa này chỉ thu hẹp "hỏi lại người", không
đụng bảng / bảo mật); must_pass, 101 câu, hội thoại 3 chế độ chạy lại sau sửa #91.

## 5. Độ trễ (cùng bộ đo)
| Đo | Trước | Sau |
|---|---|---|
| Lớp nhớ (resolver + dấu hiệu) trên 101 câu × 4 trạng thái (trống / ngành / giảng viên / văn bản) × 3 | p50 0,260 ms · p95 0,286 ms · 0 câu bị viết lại | p50 0,274 ms · p95 0,446 ms · **0 câu bị viết lại** |
| `m2_latency` phần 2 — 23 câu 0-LLM × 3, xen kẽ khách ↔ Bearer (thời gian tường p50 / p95) | khách 8,3 / 30,1 ms · Bearer 8,9 / 25,6 ms | khách 8,9 / 28,4 ms · Bearer 10,1 / 28,1 ms (trong nhiễu đo) |
| Câu nối tiếp kế thừa văn bản | — | bỏ 1 lượt router LLM (đi thẳng RAG); RAG lọc theo 1 văn bản |

## 6. Rủi ro còn lại / ghi nhận
- **Lượt trả lời bằng câu đã duyệt (K2) không ghi `focus`** (có từ M1): câu nối tiếp dùng đại từ ngay sau 1 lượt K2 ("ngành đó …")
  có thể không giải được; tỉnh lược ("còn năm 2024?") vẫn đúng vì dùng câu trước. Ngoài phạm vi đợt này — chưa sửa.
- Từ chỉ loại văn bản cho chặn "đổi văn bản" ở `memory.doc_topic.doc_type_words` (cấu hình); câu đổi chủ đề KHÔNG nêu loại văn
  bản / tên văn bản ("còn học bổng thì sao?" ngay sau lượt RAG liêm chính) sẽ được gắn văn bản đang bàn → nếu văn bản không có nội
  dung đó, hệ thống nói rõ "chưa tìm thấy trong văn bản đang trao đổi" và gợi ý hỏi lại đầy đủ (không trả lời từ văn bản khác).
- Code trên đĩa giờ KHÁC `release_m3/` (production). Không restart 8018/8019 bằng code đĩa; muốn quay về đúng bản production:
  `M3_FROM_RELEASE=1 bash scripts/deploy_m3.sh` (tự sao lưu code mem4 thành `*.wip_<ts>`). Đưa mem4 lên production cần đợt
  release mới (`release_mem4/` + script) — chỉ khi người dùng yêu cầu.

## 7. Release (09/10 tối)
`release_mem4/` (35 file + MANIFEST; khác M3: `api8018.py`, `memory/resolver.py`) · `scripts/deploy_mem4.sh` (chỉ restart 8018;
`ENABLE_MEMORY=1` / `ENABLE_AUTH=1` để bật cờ; DRY_RUN đạt: unit 298/298, khóa mem4 có trong general_config) · `scripts/rollback_mem4.sh`
(về `release_m3/`, cờ về như trước). Production đang TẮT nhớ ngữ cảnh → deploy chỉ code thì người dùng chưa thấy khác.
