Tôi đang tiếp tục dự án Chatbot NEU (~/chatbot_test). Hạn demo cho thầy là khoảng 12/10/2026, hôm nay là 06/10.
Trả lời tôi bằng tiếng Việt.

ĐỌC KỸ `HANDOFF_20261005.md` ở thư mục gốc trước khi làm gì. File có quy tắc, kiến trúc,
những việc đã xong, Giai đoạn B/C, kế hoạch kiểm thử và các bẫy (mục 5).

## TRẠNG THÁI HIỆN TẠI (đã kiểm chứng 06/10 07:10)
- Commit `906b279`, working tree sạch. Unit test 72/72 OK.
- GIAI ĐOẠN A ĐÃ XONG (A1–A6) và đang chạy production. KHÔNG làm lại, trừ khi phát hiện regression.
- Bảng `nganh` ĐÃ BỎ cột `ThangDiem` (thang điểm các năm cũ không xác minh được). Ngữ cảnh cho
  mỗi điểm số giờ là `LoaiXetTuyen` + `GhiChuHeSo` (vd "môn tiếng Anh hệ số 2" ở dòng nhân hệ số).
  - KHÔNG thêm lại `ThangDiem`. KHÔNG tự điền thang điểm.
  - Dữ liệu `TT1`–Kế toán là THẬT. XTKH4 > 30 là ĐÚNG (thang quy đổi).
- 8018 (production) restart lúc 07:02, 8019 (admin) restart lúc 07:03.
- K2 "Điểm chuẩn CNTT 2025" đã duyệt (v5). Đây là câu demo.
- 8923 đang chạy với `REGISTRY_PATH` trỏ vào scratchpad của phiên cũ, thư mục đó sẽ mất.
  → Việc đầu tiên khi cần 8923: tắt nó đi, rồi chạy lại KHÔNG kèm REGISTRY_PATH:
    `API_PORT=8923 nohup .venv/bin/python api8018.py > api8923_dev.log 2>&1 &`
  Không dùng `api8923.py` (bản sao cũ). `api8923_dev.py` không tồn tại.
- 8924 đang tắt. Bật khi cần thử admin:
  `ADMIN_API_PORT=8924 API8018_BASE_URL=http://127.0.0.1:8923 nohup .venv/bin/python admin_api.py > admin8924_dev.log 2>&1 &`

## QUY TẮC LÀM VIỆC (bắt buộc)
- Xác nhận vấn đề bằng code → phân tích → đề xuất (kèm cả vấn đề bị sót và việc KHÔNG cần làm)
  → tôi duyệt → mới sửa.
- Trước mỗi đợt sửa: sao lưu file liên quan thành `*.before_<đợt>` (vd `.before_b1`).
- 8018 = production của thầy: KHÔNG kill/restart/sửa trực tiếp.
  - Claude BỊ CHẶN QUYỀN ("Production Deploy") khi restart 8018/8019 hoặc thay dữ liệu
    production. Vì vậy khi cần đưa lên production: viết sẵn script chuyển + script rollback,
    tôi tự chạy.
  - Đọc biến môi trường của tiến trình production cũng bị chặn. Không thử lại.
- Thay đổi `api8018.py` hoặc module nó import (`direct_answer.py`, `approved_answers.py`,
  `multi_entity_matcher.py`, `patterns.py`, `general_config.py`, `source_checksum.py`):
  - thử ở 8923, mọi `/ask` gửi `"eval": true`;
  - chạy unit test + eval hồi quy;
  - tôi kiểm thử OK rồi mới đề xuất đưa lên 8018.
- Chỉ đổi `admin_api.py`/`frontend/` thì thử ở 8924.
  - `frontend/` là file tĩnh dùng chung: 8019 nhận ngay sau Ctrl+F5.
- Bản thử DÙNG CHUNG dữ liệu với production.
  - Không duyệt K2, không sửa bảng, không đẩy RAG từ bản thử khi chưa hỏi tôi.
  - Cần thử dữ liệu/registry khác: dùng env `REGISTRY_PATH=<registry tạm>` (đường dẫn CSV
    tuyệt đối) cho 8923 hoặc cho eval in-process. Không sửa file thật.
- Không tự ý commit. Tôi tự commit.
- Unit test: `PATH=.venv/bin:$PATH bash tests/run_all.sh` (script gọi `python`).
  - Thêm `TEST_REGISTRY=<registry tạm>` để chạy `test_direct_answer` trên dữ liệu thử.
- Dùng `.venv/bin/python`. Python hệ thống không có pandas/langchain.

## CÔNG CỤ KIỂM THỬ ĐÃ CÓ
- `tests/eval/`:
  - `run_eval_http.py` (qua server);
  - `run_eval_inproc.py` (trong tiến trình, không cần server);
  - `compare.py`;
  - `subset_bang.csv` (30 câu nhánh bảng);
  - `test_questions.csv` (101 câu).
- Baseline cũ `baseline_20261005_n1.json` và `after_n15_subset_20261005.json` CÒN CỘT ThangDiem.
  → TRƯỚC khi sửa B, chạy 101 câu trên 8923 (code hiện tại) để tạo baseline MỚI
  `tests/eval/baseline_20261006_noscale.json`. Mọi so sánh B dùng baseline này.
- Quan sát 06/10: chạy lặp 3 lần cùng cấu hình thì agent cho CÙNG kết quả, nhưng chỉ cần đổi
  prompt/registry là hành vi đổi theo. (HANDOFF cũ ghi agent dao động giữa các lần chạy, nên vẫn
  phải chạy lặp.)
  - Câu agent khác baseline: chạy lặp 3 lần trên cả cấu hình CŨ lẫn MỚI rồi mới kết luận.
- Xem từng bước agent: viết script in-process `import api8018 as a`, bọc
  `a.run_agent_captured` để in `result["intermediate_steps"]` (tool_input + observation).
  Cách này đã dùng để tìm lỗi `== 'XTKH'`.
- `bash verify_all.sh` kiểm tra production và chỉ đọc (eval:true).
  - Chạy trên bản thử: `API_BASE=http://127.0.0.1:8923 ADM_BASE=http://127.0.0.1:8924 bash verify_all.sh`.

## GIAI ĐOẠN B — đụng api8018, làm ở 8923
Thứ tự đề xuất: B3 → B4 → B2 → B5 → B1 → B6, rồi B7. Mỗi mục đều: đề xuất → duyệt → sửa → test.

- **B1. Câu hỏi về thứ bảng không có → RAG (V3.2b/S4).**
  - Khi matcher khớp 1 giảng viên, template code bỏ RAG, nên không trả lời được
    "kinh nghiệm giảng dạy của thầy X". `_KEYWORD_TO_COL` thì đang hardcode.
  - Hướng đã duyệt: kiểm tra độ phủ cột tổng quát (`_table_vocab`/`column_labels`). Token nội
    dung không thuộc từ vựng bảng → `probe_rag(entity_hint=...)` + LLM tổng hợp dòng bảng + chunk.
  - Hỏi tôi về `has_related_text_corpus` của `nganh` (hiện là false).
- **B2. V3.1 `_check_grounding`** báo nhầm số do LLM tự tính ("180 + 170 = 350").
  - Dò mẫu `a op b = c`: a, b có nguồn và phép tính đúng thì c hợp lệ.
  - Thêm test vào `tests/test_grounding.py`.
- **B3. Lỗi đồng thời:** `run_agent_captured` dùng `contextlib.redirect_stdout`, tức đổi
  `sys.stdout` TOÀN CỤC. Log của request khác (`[table branch] ...`) vì thế lọt vào câu trả lời
  (baseline câu #16).
  - Cần cách bắt stdout theo từng luồng/request.
- **B4. Matcher:** "kỷ luật" khớp ngành "Luật" (word boundary vẫn khớp).
  - Ca liên quan: câu #53 "Sinh viên bị kỷ luật… học bổng". Xác nhận lại bằng trace xem câu này
    có đi nhánh bảng không, trước khi sửa.
- **B5. Agent không ổn định với câu so sánh/đếm/tính toán.** Hướng: làm vài phép tổng quát bằng
  code (đếm, max/min theo cột, trung bình, so sánh 2 thực thể) trước khi giao agent. Chạy theo
  registry, KHÔNG viết riêng cho bảng/câu nào. Các ca cụ thể đã quan sát (subset_bang):
  - #15 "Ngành nào điểm chuẩn cao nhất 2024 (chuẩn)": agent chọn POHE3 37.49, dòng "môn tiếng
    Anh hệ số 2". `extra_instructions` có dặn mặc định so dòng `GhiChuHeSo.isna()` nhưng agent
    lờ đi. Cấu hình cũ cũng sai y như vậy.
  - #18 "KTQT vs NNA 2024 ngành nào cao hơn": trộn phương thức/hệ số. Có lần nói "cả hai 35.6".
  - #25 "năm nào nhiều nhóm XTKH nhất": số liệu đúng (2022, 6 nhóm) nhưng in `Series` thô.
  - Đã gặp: agent lọc `== 'XTKH'` (không có giá trị đó). Đã chữa bằng `extra_instructions` của
    `nganh` trong `registry.json` (XTKH chung → `str.startswith('XTKH')`). Giữ nguyên chữa này.
- **B6 (tùy chọn).** Câu trả lời trực tiếp còn khô ("Dữ liệu về **X** (Năm…): - Điểm chuẩn: …").
  - Có thể thêm câu mẫu tự nhiên hơn, KHÔNG dùng LLM.
  - `GhiChuHeSo` đã là cột ngữ cảnh (đã hiện trong bảng trực tiếp).
- **B7. Đưa lên 8018.**
  1. Unit test.
  2. Eval 101 câu trên 8923 so với `baseline_20261006_noscale.json`, đọc TỪNG câu khác.
  3. Tôi kiểm thử trên 8923.
  4. Snapshot (`/admin/snapshot`).
  5. Claude viết script restart + rollback → tôi chạy lúc vắng.
  6. `bash verify_all.sh`.

## GIAI ĐOẠN C — chuẩn bị demo
- **C1. Checklist UI từ máy ngoài mạng:**
  - chat: viết tắt, câu bảng, câu RAG, câu từ chối, citation;
  - 👎 → tab Phản hồi (Cách 1 / Cách 2);
  - FAQ: khung "Câu trả lời đã duyệt", duyệt / hỏi lại / sửa bảng → "Cần duyệt lại" / sửa về /
    hủy duyệt / xóa;
  - tab Cấu hình: thêm/xóa viết tắt → Lưu → Áp dụng;
  - văn bản nháp RAG → tab Tài liệu → kiểm tra xung đột → xóa văn bản thử;
  - sai key → 401.
- **C2. Kịch bản demo**, viết thành tài liệu ngắn cho tôi tập, kèm câu hỏi và kết quả mong đợi:
  1. "Điểm chuẩn CNTT 2025" (viết tắt, khoảng 0,2 giây, nhãn đã duyệt);
  2. câu RAG quy chế học bổng;
  3. câu giảng viên + RAG (sau B1);
  4. admin duyệt câu trả lời → hỏi lại có nhãn "đã duyệt";
  5. sửa bảng nguồn → "Cần duyệt lại" → sửa về;
  6. các câu từ chối (trường khác, jailbreak, dự đoán điểm 2030, liệt kê hàng loạt).
  - Quay video dự phòng.
- **C3. Dọn dữ liệu test trước demo** (hỏi tôi trước khi xóa):
  - FAQ log còn câu test (vd "học phí k65 năm 2026", "giảng viên nguyễn quang huy" do script
    verify cũ ghi);
  - phản hồi đã dọn (tab trống).

## KIỂM THỬ ĐẦY ĐỦ (mỗi lần đưa lên production) — mục 4 HANDOFF
1. Unit: `PATH=.venv/bin:$PATH bash tests/run_all.sh` → 72+ OK.
2. Bảo mật (curl):
   - `/admin/search-chunks` và `/admin/reload-index` của chatbot không key → 401;
   - `/admin/*` của admin không key → 401;
   - prompt > 1000 ký tự → 400;
   - lần `/ask` thứ 16 trong 1 phút → 429 (KHÔNG gửi eval; dùng 8923).
3. Hồi quy: 101 câu, so với baseline mới, đọc từng câu khác. Câu agent chạy lặp 3 lần.
4. Chức năng (tôi thao tác): checklist C1 và các câu mẫu:
   - "Điểm chuẩn Ngành Công nghệ thông tin 2025" (đường trực tiếp, 25.89);
   - "Điểm chuẩn ngành Ngôn ngữ Anh năm 2024" (bảng 3 phương thức, có cột Ghi chú hệ số);
   - "Ngành nào có điểm chuẩn cao nhất năm 2025?" (agent);
   - "Điểm chuẩn CNTT 2030" (không in cả bảng).
5. Toàn vẹn: `bash verify_all.sh` → 0 FAIL, FAISS count = active chunks.

## BẮT ĐẦU
1. Đọc `HANDOFF_20261005.md` (nhất là mục 0, 3, 5).
2. Chạy `git status --short` và `git log -5 --oneline`. Kiểm tra cổng 8018/8019/8923/8924 đang
   chạy gì.
3. Báo tôi:
   - commit hiện tại, working tree;
   - trạng thái các cổng;
   - kế hoạch chi tiết Giai đoạn B (từng mục: vấn đề đã xác nhận bằng code, cách sửa, file sẽ
     đụng, cách test), và Giai đoạn C.
4. CHƯA sửa code, CHƯA restart gì (kể cả 8923), CHƯA commit. Chờ tôi duyệt.
