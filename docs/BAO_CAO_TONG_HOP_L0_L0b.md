# Báo cáo tổng hợp — Khôi phục LLM (L0) và sửa câu học phí / câu dạng bảng (L0b)

NEU-Ally · 06–07/10/2026 · Trạng thái: **ĐÃ CHẠY PRODUCTION** (L0: 8018 lúc 09:28; L0b: 8018 + 8019 lúc 09:39, giờ máy chủ,
ngày 07/10). Chi tiết kỹ thuật từng đợt: `docs/MEM_ket_qua_L0.md`, `docs/MEM_ket_qua_L0b.md`, `docs/MEM_doi_model_LLM.md`.

---

## 1. Tóm tắt
| | Trước | Sau |
|---|---|---|
| Câu cần LLM (RAG quy chế, so sánh/tính toán, router, tổng hợp giảng viên, kiểm tra xung đột, metadata PDF) | **Lỗi 500** từ 06/10 14:58 (model chat bị gỡ khỏi máy chủ Ollama) | Chạy bằng vLLM `qwen3.5-35b-a3b-int4` |
| Độ trễ RAG p50 / p95 | 3,8 / 14,6 s (qwen2.5, 06/10) | ~2,0–2,3 / ~5 s |
| Độ trễ câu pandas agent p95 | 55,9 s | ~21–26 s |
| Câu học phí (18 câu kiểm tra) | sai/thiếu ở 6–7 câu: "k68"/"khóa 68" → "chưa có dữ liệu", gán 770.000 đ cho CLC/POHE, "cao nhất" → "chưa có dữ liệu" | **18/18 đúng** (+ câu phòng phụ trách: 19/19) |
| 12 câu dạng bảng ở văn bản khác (tuyển sinh, văn thư, thi, một cửa) | 8/12 | 11/12 (câu còn lại là lỗi matcher có từ trước) |
| Câu không dùng LLM (K2 đã duyệt, tra bảng trực tiếp, so sánh bằng code, giảng viên nguyên văn, từ chối) | | **giữ nguyên** |

## 2. Sự cố và nguyên nhân
1. **06/10 14:58 — máy chủ Ollama 10.2.13.58 chỉ còn model embedding**, mất `qwen2.5:14b-instruct-ctx16k`. Mọi đường có LLM
   của 8018 trả lỗi 500; đường 0-LLM vẫn chạy. Phát hiện khi khảo sát module Memory (đo bằng `/api/tags` + 1 câu thử trên 8923).
2. **Câu học phí trả lời sai** (người dùng phát hiện 07/10, đã xác nhận bằng log + đối chiếu QĐ 985/QĐ-ĐHKTQD):
   - router (LLM) chọn bảng `nganh` (không có cột học phí) cho câu không nêu tên ngành → "chưa có dữ liệu";
   - **38% chunk (1.844/4.796) là 1 dòng bảng đứng riêng**, không có tên mục trong nội dung → LLM nhận các dòng rời rạc, gán
     nhầm 770.000 đ/tín chỉ (hệ đại trà) cho CLC/POHE;
   - câu hỏi rộng ("khóa 65") chỉ kéo được vài dòng bảng; "k68" không được hiểu là "khóa 68".
   Không do đổi model (cách cắt chunk, router, prompt giữ nguyên từ trước).

## 3. Đã làm
### Đợt L0 — đổi model chat sang vLLM (giữ đường Ollama để quay lại)
- `llm_factory.py` (mới): 1 chỗ tạo client cho 5 vai trò (tổng hợp, pandas agent, router, kiểm tra xung đột, metadata PDF).
  Mặc định `LLM_BACKEND=vllm`; nhánh `ollama` giữ y tham số cũ → quay lại model cũ chỉ cần đổi `.env` + restart.
- Giới hạn mọi lời gọi vLLM (máy dùng chung với NEU-Research): trần `max_tokens` (1024/512/128/512/512), timeout
  (60/60/15/120/60 s), thử lại 1 lần; tắt thinking; lọc `<think>`.
- Thích ứng model mới cho pandas agent (chỉ áp với vLLM): cắt phần model tự bịa sau `Action Input`; dùng câu trả lời cuối của
  agent CHỈ khi mọi con số (kể cả năm) khớp kết quả code thật — chặn được 2 lỗi thật ("15 giảng viên" thay vì 16; "2015–2025"
  thay vì 2018–2026).
- Bảo mật: `.env` đưa vào `.gitignore` (+ `.env.example`), khóa chỉ ở `.env`; ghim `langchain-openai==1.6.2`.
- Mọi chỗ sửa có tag `[L0-MODEL-SWITCH` để tìm lại. Prompt hệ thống không đổi.

### Đợt L0b — câu học phí / câu dạng bảng (mỗi phần có cờ trong `general_config.json` khóa `rag`)
| | Sửa | Tác dụng |
|---|---|---|
| P1 | Router chọn bảng không có cột cho từ khóa của câu → chuyển RAG (cùng tiêu chí đang dùng ở nhánh matcher; từ khóa↔cột trong cấu hình) | "học phí k68", "chương trình nào học phí cao nhất" hết "chưa có dữ liệu" |
| P2 | Ngữ cảnh đưa LLM có nhãn ngắn "[loại · số hiệu · ngày · tên văn bản · mục]"; dòng cùng bảng gộp thành 1 bảng có tiêu đề | hết gán nhầm giá trị giữa các mục; trích nguồn đúng số hiệu/ngày |
| P3 | Trúng 1 dòng bảng → lấy cả bảng (≤ 2.500 ký tự, ≤ 2 bảng/câu) + đoạn chú thích ngay sau bảng | câu hỏi rộng có đủ dữ liệu; "có tăng không" có "2–6%" |
| P4 | Mẫu viết tắt trong cấu hình: `k65`/`K68` → `khóa 65`/`khóa 68` (không đổi K2, email, URL, mã có chữ liền sau); dùng chung cho câu hỏi và khóa câu đã duyệt (K2) | "k68" được hiểu đúng; duyệt K2 và tra cứu khớp nhau |
- Không đổi prompt hệ thống, dữ liệu, chunk, FAISS; không ghi cứng "học phí"/"QĐ 985"/"k68" trong code.

## 4. Kiểm thử (trên bản thử 8923/8924 trước khi lên production)
| Tiêu chí | L0 | L0b |
|---|---|---|
| Unit test | 150/150 | 169/169 |
| 19 câu bắt buộc (`must_pass.py`) | 19/19 | 19/19 |
| Eval 101 câu ×3 | 0 lỗi, 0 chữ Hán, 0 `<think>`; 0 câu đúng→sai; đường 0-LLM giống hệt (trừ đảo thứ tự bản ghi có sẵn) | so với baseline L0: giống hệt đường 0-LLM, **0 câu đổi đường đi**, 0 câu đúng→sai (đọc từng câu khác) |
| Bộ 31 câu học phí + bảng có dữ kiện bắt buộc (`tests/eval/l0b_facts.py`) | — | A/B xen kẽ: **bật 30/31 · tắt 23/31**, ổn định 4 lần chạy |
| Độ trễ / ngữ cảnh (A/B xen kẽ 128 lượt mỗi chế độ) | RAG nhanh gần gấp đôi | p50 +6%, p95 −1%; ngữ cảnh +15% (P2 riêng +5,9%) |
| Tải 10 câu song song · bảo mật · `verify_all.sh` | đạt · 6/6 · 22 PASS 0 FAIL | đạt · 6/6 · 22 PASS 0 FAIL |
| Câu demo C2 | 14/14 đúng kịch bản | thêm câu `học phí k68` (đúng 4/4 lần) |

Lỗi tự phát hiện và sửa trong lúc kiểm thử L0b: nhãn mới làm mất ngày ban hành vốn nằm trong tên file (câu "Liêm chính học
thuật ban hành ngày nào" ra 12/11 thay vì 12/10) → nhãn lấy ngày từ metadata; sau sửa 3/3 đúng.

## 5. Production (người dùng chạy, 07/10)
| Bước | Kết quả |
|---|---|
| `L0_FROM_RELEASE=1 bash scripts/deploy_l0.sh` (09:28) | 151 unit OK; vLLM 2,5 s, embedding 0,1 s; 5 câu thử đúng (K2 `approved` 69 ms; học bổng "khiển trách"; NNA 2020 > 2019; TMĐT 28.83; thầy Tuấn); verify_all 0 FAIL |
| `L0B_FROM_RELEASE=1 bash scripts/deploy_l0b.sh` (09:39) | 169 unit OK; 8018 + 8019 restart; 5 câu thử đúng (K2 `approved`; học phí k68; khóa 65; cao nhất = Tiên tiến/BA 71 triệu; "khiển trách"); verify_all 0 FAIL |
| Snapshot dữ liệu trước mỗi bước | `data/processed/conflict/snapshots/20261007_092838_before_l0_…`, `…/20261007_093933_before_l0b_…` |

Vận hành:
- **Tắt nhanh từng phần L0b** (không restart): tab Cấu hình → khóa `rag` → cờ = false → Lưu → Áp dụng.
- **Rollback:** `scripts/rollback_l0b.sh` (về L0, restart 8018 + 8019); `scripts/rollback_l0.sh` chỉ có ích nếu Ollama có lại qwen2.5.
- **Đổi model chat:** `docs/MEM_doi_model_LLM.md` (đổi `LLM_BACKEND` / `LLM_CHAT_MODEL` trong `.env` + restart). Đổi model
  embedding = việc khác, phải build lại FAISS.

## 6. Còn tồn tại / việc sau
| Việc | Khi nào |
|---|---|
| ⚠ `git rm --cached .env` trước commit đầu tiên (`.env` đang bị git theo dõi và đã chứa khóa) | trước khi commit |
| Dọn câu thử trong FAQ log nếu đã gõ từ giao diện (không eval) | trước demo |
| Pandas agent đôi khi trả bảng thô thay vì câu văn (~18% lượt các câu xu hướng/so sánh; số liệu vẫn đúng) | sau demo (mở rộng tính bằng code) |
| Matcher khớp nhầm tên ngành ("Phòng Tài chính - Kế toán viết tắt…" → bản ghi điểm chuẩn) — có từ trước | sau demo |
| P5: cắt lại chunk theo cả bảng (38% chunk là dòng bảng rời) → build lại FAISS, duyệt lại K2 dựa trên RAG | sau demo (HANDOFF) |
| Module Memory/Auth: M0 → M1 trên 8923/8924, "bản xem trước" M1 cho buổi demo; không lên 8018 trước demo | 08–10/10, đóng băng code 11/10 |

## 7. File
- Mã nguồn: `llm_factory.py` (mới), `api8018.py`, `conflict_detection.py`, `pipeline_pdf.py`, `patterns.py`,
  `approved_answers.py`, `admin_api.py`, `general_config.json` (khóa `rag`, `abbreviation_patterns`), `requirements.txt`,
  `.gitignore`, `.env.example`.
- Test: `tests/test_llm_factory.py`, `tests/test_agent_answer.py`, `tests/test_l0b.py`; `tests/eval/l0_compare.py`,
  `l0b_facts.py`, `l0b_ab_latency.py`, `subset_hocphi.csv`; kết quả `baseline_20261007_vllm*.json`, `after_l0b_20261008*.json`.
- Script: `scripts/deploy_l0.sh`, `rollback_l0.sh`, `deploy_l0b.sh`, `rollback_l0b.sh`. Bản đã kiểm thử: `release_l0/`, `release_l0b/`.
- Sao lưu: `*.before_l0`, `*.before_l0b`, `*.l0b_wip_20261007_092810`, `*.wip_20261007_093037` (bản trung gian lúc deploy — xóa được).
- Tài liệu: `docs/MEM_ket_qua_L0.md`, `MEM_ket_qua_L0b.md`, `MEM_doi_model_LLM.md`, `MEM_huong_dan_kiem_thu.md`, `C2_kich_ban_demo.md`.
