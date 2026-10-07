# Kết quả đợt L0 — đổi LLM chat sang vLLM qwen3.5 (07/10/2026)

Trạng thái: **đạt trên 8923 — CHỜ TÔI #L0** (người dùng tự thêm khóa vào `.env` rồi chạy `scripts/deploy_l0.sh`).
Chi tiết kỹ thuật và cách đổi qua lại: `docs/MEM_doi_model_LLM.md`. Checklist tự thử: `docs/MEM_huong_dan_kiem_thu.md` mục 1.

## 1. Sửa gì
| File | Thay đổi |
|---|---|
| `llm_factory.py` (mới) | tạo client chat theo `LLM_BACKEND` (mặc định `vllm`); nhánh `ollama` = y tham số cũ |
| `api8018.py` | 3 client qua factory (code cũ comment lại); khóa embedding riêng; `meta.model` = model thật; `agent_structured_answer` (chỉ vLLM) |
| `conflict_detection.py`, `pipeline_pdf.py` | client LLM qua factory (vLLM JSON); khóa embedding riêng |
| `.gitignore` (+`.env`), `.env.example`, `requirements.txt` (`langchain-openai==1.6.2`) | |
| test: `tests/test_llm_factory.py` (17), `tests/test_agent_answer.py` (13); `tests/eval/l0_compare.py` | |
| `scripts/deploy_l0.sh`, `scripts/rollback_l0.sh` | |
Sao lưu: `api8018.py.before_l0`, `conflict_detection.py.before_l0`, `pipeline_pdf.py.before_l0` (= commit `eca48d0`),
`.gitignore.before_l0`, `requirements.txt.before_l0`. Prompt hệ thống KHÔNG đổi.

## 2. Vấn đề gặp khi đổi model và cách xử lý (theo thứ tự phát hiện)
| # | Hiện tượng (eval 07/10) | Nguyên nhân (đã xác nhận) | Xử lý |
|---|---|---|---|
| 1 | Câu pandas agent trả bảng thô / lộ "Câu trả lời đã có đủ số liệu trong Observation…" (#11, #12, #16…) | qwen3.5 viết `Action Input` rồi tự bịa kết quả + `Final Answer` cùng lượt → parser lỗi, code không chạy | cắt phần sau `Action Input` (`truncate_after_action`, agent + vllm), agent tắt stream để luôn qua bước cắt |
| 2 | Thử stop `"\nThought:"` → lỗi khác (#22 lộ "Thought:") | model hay viết văn xuôi rồi mới "Thought: … Action:" → bị cắt mất Action; RunnableAgent gọi qua `stream()` nên stop gắn ở `_generate` không vào request | bỏ stop, dùng cách cắt ở (1) |
| 3 | Observation dài (in cả DataFrame) → trả bảng thô | `finalize_answer` chỉ cho LLM diễn đạt kết quả NGẮN (thiết kế cũ, giữ nguyên) | `agent_structured_answer` (chỉ vLLM): dùng Final Answer khi MỌI số khớp Observation thật |
| 4 | Thử thêm quy tắc "chỉ print giá trị cần" vào prompt agent | — | KHÔNG có tác dụng → đã GỠ, prompt agent giống hệt bản trước L0 |
| 5 | #37 "15 giảng viên tên Huy" (đúng: 16) | LLM chỉ thấy Observation (lệnh cuối), không thấy `print()` "Số giảng viên: 16" → tự đếm sai; số nhỏ không bị guard cũ kiểm | kiểm MỌI số (kể cả số nhỏ, năm), bỏ cột chỉ số dòng/số đánh danh sách |
| 6 | "Điểm chuẩn CNTT 2030" → "dữ liệu chỉ có 2015–2025" (đúng: 2018–2026) | năm được miễn theo whitelist | năm phải có trong Observation/câu hỏi |
| 7 | #88/#82 bị loại vì câu nhắc "dataframe" | — | thay "dataframe `df`" bằng "dữ liệu"; chấp nhận hiệu/tổng 2 số có nguồn ("chênh lệch 6.55") |

## 3. Kết quả kiểm thử (code chốt, 8923, đo 07/10 03:48–04:05; vLLM dùng chung với NEU-Research)
| Tiêu chí | Kết quả |
|---|---|
| Unit | **150/150** (120 cũ + 30 mới) |
| `must_pass.py` | **19/19** |
| Eval 101 câu ×3 (`baseline_20261007_vllm*.json`) vs `after_gdB8.json` (qwen2.5) | 0 lỗi, 0 chữ Hán, 0 `<think>` ×3 lần |
| Đường 0-LLM (K2, trực tiếp bảng, table_ops, giảng viên nguyên văn, từ chối) | giống hệt, trừ #39, #49 = **đảo thứ tự bản ghi**, cùng nội dung (lỗi có sẵn, HANDOFF §3 "còn tồn tại"; 3 baseline qwen2.5 cũng mỗi lần một thứ tự) |
| Câu MỚI nói "chưa có thông tin" | #71 bể bơi, #76 thú cưng, #85 đưa đón sân bay, #89 Bí thư Đoàn, #90 KTX quốc tế (+#81 1/3): **đều là cải thiện** — qwen2.5 khẳng định bừa "không có…" khi tài liệu không nói |
| Câu agent (17 câu × 3 = 51 lượt) | 39 lượt câu văn tự nhiên đúng số; 9 lượt bảng thô nhưng ĐÚNG số (#22 ×3, #19/#20/#21/#37/#88 ×1–2); 3 lượt "chưa có dữ liệu" đều ĐÚNG (Y khoa, Ngôn ngữ Trung Quốc không có). **0 lượt đúng→sai** ở lần chạy chốt. Các lần chạy trước khi chốt có 1/51 đúng→sai (#24) — tương đương qwen2.5 (#21 1/3 trong baseline 06/10): dao động vốn có của pandas agent |
| Tải 10 câu song song | ĐẠT (10/10 TRACE, không lọt log) |
| Bảo mật (`security_test.sh`) | 6/6 |
| `verify_all.sh` (API_BASE=8923, ADM_BASE=8924) | 22 PASS, 0 FAIL, FAISS 4636 = 4636 |
| Câu demo C2 (14 câu, `tests/eval/c2_vllm_20261007.json`) | đều đúng như kịch bản; K2 "Điểm chuẩn CNTT 2025" `meta.source=approved`, 0,0 s |
| Admin: phân tích xung đột (`llm_analyze_pair`, 3 cặp đoạn thật, không ghi dữ liệu) | trung_lap / khac_thoi_diem_pham_vi / khong_du_thong_tin — hợp lý; 1,8–2,4 s |
| Admin: metadata PDF (`extract_document_metadata`) | đúng loại/số hiệu/ngày/cơ quan; 1,1 s |

**Độ trễ theo đường (giây, p50 / p95, 101 câu ×3, đo 07/10 03:48–04:03):**
| Đường | qwen2.5 (after_gdB8, 06/10) | qwen3.5 vLLM lần 1 / 2 / 3 |
|---|---|---|
| rag (32) | 3,8 / 14,6 | 1,9 / 5,2 · 2,0 / 4,6 · 1,9 / 5,5 |
| table (45, gồm agent) | 0,3 / 55,9 | 0,3 / 26,4 · 0,3 / 23,3 · 0,3 / 25,7 |
| table+rag_fallback (1) | 3,7 | 2,2 · 2,2 · 2,6 |
| direct (9) / từ chối / K2 | 0,2 / 0,0–0,2 / 0,0 | không đổi (0-LLM) |

## 4. Còn tồn tại (không chặn deploy)
- Pandas agent vẫn dao động giữa các lần chạy (bảng thô thay vì câu văn ở ~18% lượt; hiếm khi "chưa có dữ liệu").
  Hướng lâu dài: mở rộng `table_ops` (tính bằng code) cho câu xu hướng "3 năm gần nhất tăng hay giảm" (#22).
- #39/#49: thứ tự bản ghi nhiều người đổi theo tiến trình (có từ trước).
- Câu RAG dài hơn, hay mở đầu "Chào bạn," — chỉ là văn phong.

## 5. Sự cố trong đợt (đã báo người dùng)
- `.venv/bin/pip` của chatbot_test có shebang trỏ `~/chatbot/.venv` → lần cài đầu `langchain-openai` vào nhầm
  `~/chatbot/.venv`. Người dùng đã tự gỡ (07/10). Cài đúng: `.venv/bin/python -m pip install …`. Ghi ở HANDOFF §5.

## 6. CHỜ TÔI #L0 — người dùng làm
1. Thêm vào `.env` (không commit): `LLM_SECKEY=<khóa vLLM>` và `OLLAMA_EMBED_SECKEY=<khóa embedding>`.
2. `DRY_RUN=1 bash scripts/deploy_l0.sh` → mọi bước đạt (biên dịch, khóa có, 150 unit, gọi thử vLLM + embedding,
   active-jobs rỗng) → `bash scripts/deploy_l0.sh` (restart 8018; 8019 KHÔNG cần restart).
3. Tự thử theo `docs/MEM_huong_dan_kiem_thu.md` mục 1 (trên 8923 trước, rồi vài câu trên production).
4. Có sự cố: tắt nhanh `LLM_BACKEND=ollama` + restart 8018 — CHỈ có ích nếu Ollama có lại qwen2.5; `rollback_l0.sh`
   về code cũ cũng KHÔNG cứu được đường có LLM khi Ollama chưa có model (script tự kiểm và hỏi xác nhận).
5. Commit (người dùng): `git rm --cached .env` một lần; KHÔNG add `*.before_*`, log.
