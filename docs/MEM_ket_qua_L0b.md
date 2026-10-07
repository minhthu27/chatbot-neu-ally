# Kết quả đợt L0b — câu học phí / câu dạng bảng (07–08/10/2026)

Trạng thái: **đạt trên 8923/8924 — CHỜ TÔI #L0b**. Baseline so sánh = baseline vLLM của L0 (`tests/eval/baseline_20261007_vllm*.json`).
Checklist tự thử: `docs/MEM_huong_dan_kiem_thu.md` mục 1b.

## 1. Sửa gì (tag `[L0b`)
| P | Nội dung | Cờ (`general_config.json` khóa `rag`) |
|---|---|---|
| P1 | Router chọn bảng không có cột cho từ khóa của câu (vd học phí → bảng `nganh`) → RAG; trace `path = "router:table→rag_fallback"`. Logic `_KEYWORD_TO_COL` cũ ở nhánh matcher chuyển thành hàm chung `_missing_keyword_column` (hành vi nhánh matcher giữ nguyên); ánh xạ từ khóa→cột chuyển ra cấu hình `rag.keyword_columns` | `enable_router_column_fallback` |
| P2 | Ngữ cảnh đưa LLM có nhãn ngắn `[<loại> <số hiệu> ngày <dd/mm/yyyy> – <tên rút gọn ≤60> · mục: <mục ≤60>]` (từ metadata; thiếu ngày mà tên file có ngày → giữ tên file), 1 nhãn cho các đoạn liền nhau cùng mục; các dòng cùng bảng gộp thành 1 bảng (tiêu đề 1 lần, thứ tự gốc). Citation/grounding KHÔNG đổi | `enable_section_labels`, `section_label_max_chars` |
| P3 | Trúng 1 dòng bảng → thêm các dòng còn lại của CẢ bảng (chuỗi chunk dòng bảng liên tiếp, cùng file, cùng mục, cùng dòng tiêu đề — nhận diện chung), ≤ 2.500 ký tự/bảng (vượt: dòng gần dòng trúng trước), ≤ 2 bảng/câu, + ≤ 2 đoạn chú thích ngay sau bảng cùng mục (≤ 1.000 ký tự) | `enable_table_expansion`, `table_expansion_max_chars/_max_tables/_trailing_chunks/_trailing_chars` |
| P4 | `abbreviation_patterns` (regex trong cấu hình): `k65`/`K68` → `khóa 65`/`khóa 68`; không đổi `K2`, `k6`, `k680`, `K65A`, email, URL. Dùng CHUNG cho /ask và khóa K2 (`approved_answers.question_key`, admin_api lúc duyệt) | `enable_abbreviation_patterns` |
- Tắt từng phần: tab Cấu hình → `rag.<cờ>` = false → Lưu → Áp dụng (không restart). Admin kiểm regex khi lưu.
- A/B: request `eval:true` từ IP nội bộ gửi `"ab_off": [cờ…]` → tắt cờ chỉ trong request đó.
- File: `api8018.py`, `patterns.py`, `approved_answers.py`, `admin_api.py`, `general_config.json` (+ khóa `rag`,
  `abbreviation_patterns`); test `tests/test_l0b.py` (19); `tests/eval/subset_hocphi.csv` + `l0b_facts.py` (31 câu, dữ kiện
  bắt buộc), `tests/eval/l0b_ab_latency.py`. Sao lưu `*.before_l0b`. Prompt hệ thống, chunk, FAISS, dữ liệu: KHÔNG đổi.

## 2. Phát hiện và sửa trong lúc kiểm thử
| Hiện tượng | Nguyên nhân | Xử lý |
|---|---|---|
| "Học phí 2026-2027 có tăng không" thiếu "2–6%" | đoạn tổng kết nằm NGAY SAU bảng (không phải dòng bảng) | P3 lấy kèm ≤ 2 đoạn chú thích sau bảng cùng mục |
| #60 "Liêm chính học thuật ban hành ngày nào" → 12/11/2021 (đúng 12/10) — chỉ khi bật P2, lặp 4/4 | nhãn cũ là TÊN FILE (`1786-QĐ-ĐHKTQD-12-10-2021-…`) vô tình chứa ngày; nhãn mới bỏ tên file, đoạn tìm được không có ngày → LLM đoán | nhãn ghi `ngay_ban_hanh` từ metadata; metadata thiếu ngày mà tên file có ngày → giữ tên file. Sau sửa: 12/10/2021 ×3 |

## 3. Kết quả (8923, 07/10 07:25–07:52 sau bản cuối)
| Tiêu chí | Kết quả |
|---|---|
| Unit | **169/169** (150 L0 + 19 L0b) |
| Bộ học phí + bảng (31 câu, `l0b_facts.py`) — A/B xen kẽ | **BẬT 30/31, TẮT 23/31** (4 lần chạy BẬT: 29→30, 30, 30, 30 sau sửa) |
| 18 câu học phí (+ câu #31) | **19/19** khi BẬT (TẮT: sai `k68`, `khóa 65` gán 770.000 cho CLC, `cao nhất`, `có tăng không`, `ESOM K68`…) |
| 12 câu bảng văn bản khác | BẬT 11/12 (TẮT 8/12). Sai còn lại #25 "Phòng Tài chính - Kế toán viết tắt…" = matcher khớp nhầm tên ngành, CÓ TỪ TRƯỚC (TẮT cũng sai) — ghi HANDOFF mục sau demo |
| `must_pass.py` | **19/19** (K2 "Điểm chuẩn CNTT 2025" vẫn `approved`) |
| Eval 101 câu ×3 vs baseline vLLM | 0 lỗi, 0 chữ Hán, 0 `<think>`; đường 0-LLM giống hệt 3/3; **0 câu đổi đường đi** (P1 không kích hoạt trên 101 câu) |
| Câu MỚI "không có" | #80 (ngành Y khoa), #82 (AI năm 2015), #21 1/3 — câu agent, dữ liệu thật sự không có; cùng dao động như L0 |
| Đọc từng câu RAG mất số so baseline | đều là đổi cách viết ngày ("07.5"→"07/05"), hoặc số hiệu/ngày theo ĐẦU quyết định thay vì phụ lục có lỗi đánh máy (#73 963 vs "965/QĐ-ĐHQN"; #68 12/11 vs "22/11" — văn bản gốc có cả 2), hoặc dẫn văn bản khác cùng nội dung (#63/#72 Quy chế 712 thay QĐ 389). Không có câu đúng→sai |
| Độ trễ RAG — A/B xen kẽ 32 câu × 4 vòng (128 lượt/chế độ) | p50 2,20 → 2,33 s (+6%), p95 5,51 → 5,45 s (−1%), TB +1,4% |
| Ngữ cảnh RAG (ký tự TB) | TẮT 9.464 · chỉ P2 10.024 (**+5,9%**) · BẬT hết 10.897 (+15%, phần tăng thêm là P3 chủ ý lấy cả bảng) — xa trần 32k token |
| Tải 10 song song · bảo mật · verify_all | ĐẠT · 6/6 · 22 PASS 0 FAIL |
| Admin (8924 đã restart code L0b) | unit: khóa K2 lúc duyệt = khóa lúc tra (`học phí k68` ≡ `học phí khóa 68`); regex lỗi bị chặn khi lưu. Chưa duyệt thử trên dữ liệu thật (approved_answers.json dùng chung production) — để anh/chị thử theo checklist |

## 4. Deploy (người dùng chạy)
- Thứ tự đã chốt: L0 trước, L0b sau. Code trên đĩa hiện là L0b → `deploy_l0.sh` sẽ báo "khác bản L0":
  1. `L0_FROM_RELEASE=1 bash scripts/deploy_l0.sh` — tự sao lưu code L0b (`*.l0b_wip_<ts>`), lên đúng bản L0 (`release_l0/`), restart 8018.
  2. Thử production. Rồi `DRY_RUN=1 L0B_FROM_RELEASE=1 bash scripts/deploy_l0b.sh` → `L0B_FROM_RELEASE=1 bash scripts/deploy_l0b.sh`
     (chép lại bản L0b từ `release_l0b/`, restart **8018 + 8019**).
  - Hoặc gộp: chỉ chạy `deploy_l0b.sh` (code L0b đã gồm L0).
- Rollback: `scripts/rollback_l0b.sh` (về code L0, restart 8018 + 8019; không khôi phục general_config.json).

## 5. Việc tiếp theo
- P5 (cắt chunk theo cả bảng) → sau demo (HANDOFF mục "Hoãn sau demo").
- M0 → M1 trên 8923/8924 (không lên 8018 trước demo). Mục tiêu: M1 "bản xem trước" trình diễn được trên 8924 trong
  buổi demo (hội thoại nối tiếp "còn năm 2024 thì sao?", "thầy ấy dạy môn gì?") — M0 (tách `frontend_dev/`, bộ test
  nối tiếp) làm ngay sau L0b; đóng băng code 11/10 áp cho cả bản xem trước.
