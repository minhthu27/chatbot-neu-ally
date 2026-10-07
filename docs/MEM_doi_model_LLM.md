# Đổi model LLM chat (vLLM ↔ Ollama) — NEU-Ally

Cập nhật 07/10/2026 (đợt L0). Người đọc: người vận hành / Claude ở phiên sau.
Tìm mọi chỗ liên quan: `grep -rn "L0-MODEL-SWITCH" --include=*.py --include=*.sh .`

## 1. Bối cảnh
- 06/10 14:58: Ollama `10.2.13.58:8037` chỉ còn model embedding; model chat `qwen2.5:14b-instruct-ctx16k` mất
  → mọi đường có LLM của 8018 lỗi 500 (RAG, agent, router, tổng hợp câu giảng viên, kiểm tra xung đột, metadata PDF).
- L0: chat chuyển sang **vLLM** `qwen3.5-35b-a3b-int4` (OpenAI-compatible, `http://10.2.13.58:8037/vllm/v1`, max_model_len
  32768, máy DÙNG CHUNG với NEU-Research). Embedding GIỮ Ollama `qwen3-embedding:8b-ctx16k` (dim 4096) — đổi model
  embedding là việc KHÁC: phải build lại FAISS (`conflict_detection.py rebuild-index --force`) và duyệt lại mọi câu K2 dựa
  trên RAG (fingerprint đổi).
- Chưa rõ vLLM là lâu dài hay tạm → code giữ CẢ HAI nhánh, đổi bằng biến môi trường, không sửa code.

## 2. Vị trí trong code (kết quả grep tag)
| File | Nội dung |
|---|---|
| `llm_factory.py` (mới) | `make_chat(role)` cho 5 vai trò: synth, agent, router, conflict, metadata. Nhánh `ollama` = y tham số cũ; nhánh `vllm` = trần max_tokens/timeout, `max_retries=1`, tắt thinking, lọc `<think>`, JSON cho router/conflict/metadata, cắt phần bịa sau `Action Input` của agent |
| `api8018.py:60, 80–84, 502, 742–768` | import; khóa embedding riêng; `llm/agent_llm/router_llm = llm_factory.make_chat(...)` (code `ChatOllama` cũ comment lại ngay đó); `ACTIVE_CHAT_MODEL` |
| `api8018.py:1367–1450` | `agent_structured_answer` (+ `_pair_derived`, `_AGENT_*`) — CHỈ vLLM: dùng Final Answer của agent khi mọi số (cả năm) khớp Observation thật |
| `api8018.py:2594, 3504, 4102` | `meta.model` / `/metadata` báo model đang chạy thật |
| `api8018.py:2829, 3848, 3883` | 3 chỗ lấy kết quả agent gọi `agent_structured_answer` (trước: `extract_grounded_answer`) |
| `conflict_detection.py:167, 195, 200–205, 532, 553–557, 1153` | backend theo `LLM_BACKEND` (hoặc `CONFLICT_LLM_BACKEND`), nhánh vllm qua factory, khóa embedding riêng, không lặp retry 3 lần với vllm |
| `pipeline_pdf.py:222–233` | `metadata_llm = llm_factory.make_chat("metadata")` (code cũ comment lại) |
| `tests/test_llm_factory.py`, `tests/test_agent_answer.py` | tạo client cả 2 backend (không gọi mạng); kiểm hàm dùng Final Answer |
| `tests/eval/l0_compare.py` | so 2 lần eval: đường 0-LLM giống hệt? lỗi / chữ Hán / `<think>` / độ trễ theo đường |
| `scripts/deploy_l0.sh`, `scripts/rollback_l0.sh` | lên / lui production |
| `.env.example`, `.gitignore` (`.env`) | tên biến; `.env` không còn commit |

Prompt hệ thống (SYNTH_PROMPT, router, PERSON_SYNTH_PROMPT, prompt agent `build_table_instruction`) **KHÔNG đổi**. Đã thử
thêm quy tắc "chỉ print giá trị cần" cho agent khi dùng vLLM → không có tác dụng → đã gỡ (ghi ở `docs/MEM_ket_qua_L0.md`).

## 3. Biến môi trường
| Biến | Nhánh | Mặc định | Ghi chú |
|---|---|---|---|
| `LLM_BACKEND` | chung | `vllm` | `vllm` \| `ollama` |
| `LLM_BASE_URL` | vllm | `http://10.2.13.58:8037/vllm/v1` | |
| `LLM_SECKEY` | vllm | = `OLLAMA_SECKEY` (`research`) | header `x-ollama-seckey`. BÍ MẬT |
| `LLM_CHAT_MODEL` / `LLM_AGENT_MODEL` | vllm | `qwen3.5-35b-a3b-int4` / = chat | tên RIÊNG để `.env` cũ còn `CHAT_MODEL=qwen2.5` không làm vLLM gọi nhầm |
| `LLM_MAX_TOKENS_{SYNTH,AGENT,ROUTER,CONFLICT,METADATA}` | vllm | 1024 / 512 / 128 / 512 / 512 | trần đầu ra mỗi lượt gọi |
| `LLM_TIMEOUT_{…}` | vllm | 60 / 60 / 15 / 120 / 60 (giây) | agent còn bị `max_execution_time=60`, `max_iterations=6` như cũ |
| `LLM_MAX_RETRIES` | vllm | 1 | |
| `OLLAMA_SERVER`, `OLLAMA_SECKEY` | ollama + embedding | `…/ollama`, `research` | |
| `CHAT_MODEL`, `AGENT_MODEL`, `CONFLICT_LLM_MODEL`, `METADATA_MODEL`, `AGENT_KEEP_ALIVE` | ollama | `qwen2.5:14b-instruct-ctx16k`, `30s` | như trước L0 |
| `OLLAMA_EMBED_SECKEY` | embedding | = `OLLAMA_SECKEY` | BÍ MẬT |
| `CONFLICT_LLM_BACKEND` | conflict | = `LLM_BACKEND` | thêm lựa chọn `openai` như cũ |

**Thêm khóa vào `.env` production** (người dùng tự làm, KHÔNG commit `.env`): mở `.env`, thêm 2 dòng
`LLM_SECKEY=…` và `OLLAMA_EMBED_SECKEY=…` (giá trị đã gửi riêng). Không cần sửa `CHAT_MODEL`/`AGENT_MODEL`. Sau đó
`DRY_RUN=1 bash scripts/deploy_l0.sh` → đạt thì `bash scripts/deploy_l0.sh`.
Commit lần đầu sau L0: `git rm --cached .env` (giữ file trên đĩa, chỉ bỏ theo dõi).

## 4. Đổi qua lại
- **Quay lại Ollama** (khi Ollama có lại qwen2.5): `.env` đặt `LLM_BACKEND=ollama` → restart 8018. Code tạo đúng 3 client
  cũ (stop tokens, `num_predict=-1`, `keep_alive`, `format="json"`); `agent_structured_answer` trả `extract_grounded_answer`
  y như cũ. Kiểm: `curl …/metadata` → `supported_models[0].model_id` = qwen2.5…; log có dòng `-> [L0] LLM_BACKEND=ollama`.
  8019 không cần restart (subprocess đọc `.env` mỗi lần chạy — biến `LLM_BACKEND` không có trong env cũ của 8019).
- **Sang model vLLM khác:** `.env` đặt `LLM_CHAT_MODEL=<tên>` (và `LLM_AGENT_MODEL` nếu muốn khác) → restart 8018. Chạy
  lại eval 101 câu (mục 6) và lưu baseline riêng cho model đó.
- **Sang máy OpenAI-compatible khác:** `LLM_BASE_URL`, `LLM_SECKEY` (header `x-ollama-seckey` là của proxy 8037 — máy
  khác có thể cần sửa header trong `llm_factory._make_vllm`).
- **Lưu ý 8019:** biến ĐÃ CÓ trong `.env` lúc 8019 khởi động (vd `CHAT_MODEL`) sẽ giữ giá trị cũ trong subprocess cho tới
  khi restart 8019 (`load_dotenv` không ghi đè). Đổi `CHAT_MODEL`/`METADATA_MODEL` cho nhánh ollama → restart cả 8019.

## 5. Khác biệt hành vi đã quan sát (qwen2.5 Ollama → qwen3.5 vLLM)
(Xem số liệu đo ở `docs/MEM_ket_qua_L0.md`.)
- **Độ trễ:** RAG nhanh hơn rõ; agent p95 giảm; lượt gọi ngắn 0,2–0,3 s.
- **Câu chữ RAG:** dài hơn, hay mở đầu "Chào bạn,", in đậm số liệu; trích nguồn đủ. Không còn khẳng định bừa "không có"
  khi tài liệu không nói (bể bơi, thú cưng, đưa đón sân bay, KTX quốc tế) — nói "chưa có thông tin".
- **ReAct pandas agent (khác lớn nhất):**
  1. Viết "Action Input" rồi tự bịa kết quả + "Final Answer" cùng lượt → parser lỗi, code không chạy. Sửa: cắt phần sau
     `Action Input` (`llm_factory.truncate_after_action`, chỉ agent + vllm; agent tắt stream để luôn đi qua bước cắt).
     KHÔNG dùng stop `"\nThought:"` (model hay viết văn xuôi rồi mới "Thought: … Action:" → mất Action).
  2. Code in cả DataFrame + bước kiểm tra → Observation dài → trước đây trả bảng thô. Sửa: `agent_structured_answer` dùng
     Final Answer khi MỌI số (kể cả năm, số nhỏ) khớp Observation/stdout thật — bỏ qua cột chỉ số dòng, số đánh danh
     sách, số trong câu hỏi, thang điểm/số thứ tự nhỏ; chấp nhận hiệu/tổng của 2 số có nguồn ("chênh lệch 6.55").
     "Agent stopped"/lỗi parse → dùng Observation như cũ; "dataframe `df`" trong câu → thay bằng "dữ liệu".
  3. LLM chỉ thấy Observation (giá trị lệnh cuối), không thấy `print()` trước đó → có lần tự đếm sai (15 thay vì 16) →
     lưới kiểm "mọi số" ở (2) chặn.
  4. Vẫn dao động giữa các lần chạy như qwen2.5 (vài câu xu hướng/so sánh đôi khi ra bảng thô hoặc "chưa có dữ liệu").
- **Router JSON:** trả JSON hợp lệ với `response_format=json_object`.
- **Chữ Hán / `<think>`:** 0 trong 3 lần eval (thinking tắt qua `chat_template_kwargs.enable_thinking=false`).

## 6. Kết quả eval theo model (giữ riêng để so khi đổi lại)
| Model | File |
|---|---|
| qwen2.5:14b-instruct-ctx16k (Ollama) | `tests/eval/after_gdB8.json`, `baseline_20261006_noscale*.json` |
| qwen3.5-35b-a3b-int4 (vLLM) | `tests/eval/baseline_20261007_vllm.json`, `_run2`, `_run3` |

So sánh: `.venv/bin/python tests/eval/l0_compare.py tests/eval/after_gdB8.json tests/eval/baseline_20261007_vllm.json`
