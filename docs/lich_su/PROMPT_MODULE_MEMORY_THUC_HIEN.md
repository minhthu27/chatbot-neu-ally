Tôi đang phát triển NEU-Ally (~/chatbot_test), chatbot tư vấn tuyển sinh/học tập/quy chế NEU. Phiên trước đã
nghiên cứu và thiết kế module Memory · Personalization · Auth: `docs/MEM_bao_cao_thiet_ke_20261006.md`.
Tôi đã trả lời 16 câu hỏi: `docs/MEM_quyet_dinh_20261006.md`. Phiên này: THỰC HIỆN code + kiểm thử đầy đủ +
viết hướng dẫn kiểm thử, theo các đợt dưới đây. Trả lời tôi bằng tiếng Việt.

ĐỌC TRƯỚC (bắt buộc): `HANDOFF_20261005.md` (mục 0 quy tắc, 1 kiến trúc, 3 Giai đoạn B, 5 bẫy),
`docs/MEM_bao_cao_thiet_ke_20261006.md` (toàn bộ, nhất là mục 0, 2, 6, 7, Phụ lục A/B), `docs/MEM_quyet_dinh_20261006.md`.
Thiết kế trong báo cáo là CHUẨN. Chỗ nào phải làm khác (vì code thật khác) thì ghi lý do vào báo cáo của đợt.

## 0. QUY TẮC (bắt buộc)
PHẠM VI THƯ MỤC
- ĐƯỢC ĐỌC thư mục khác để tham khảo (vd /home/thaop/project/NEUAI, ~/chatbot, ~/NEUAlly).
- CHỈ TẠO/SỬA/XÓA file trong ~/chatbot_test (cài gói cũng chỉ vào ~/chatbot_test/.venv). Không ghi gì ra ngoài,
  không sửa cấu hình hệ thống/nginx/docker, không đụng Redis :6379 dùng chung hay mongod. File tạm để ở scratchpad
  hoặc thư mục con trong ~/chatbot_test.
BÍ MẬT
- Khóa vLLM / embedding / JWT: đọc từ biến môi trường. KHÔNG ghi vào file bị git theo dõi, KHÔNG in ra log/báo cáo.
- `.env` hiện ĐANG bị git theo dõi (chứa API_AUTH_TOKEN). Trong đợt L0: thêm `.env` vào `.gitignore`, tạo
  `.env.example` (chỉ có tên biến), và hướng dẫn tôi chạy `git rm --cached .env` khi commit (tôi tự commit). Tôi sẽ
  tự thêm khóa mới vào `.env` theo hướng dẫn của bạn; khi thử ở 8923 thì truyền khóa qua biến môi trường trên dòng lệnh.
MÔI TRƯỜNG THỬ → PRODUCTION
| Cổng | Vai trò | Ai restart |
|---|---|---|
| 8018 | PRODUCTION chatbot (thầy dùng) | CHỈ TÔI, bằng script |
| 8019 | PRODUCTION admin + giao diện `frontend/` | CHỈ TÔI, bằng script |
| 8923 | THỬ chatbot: `API_PORT=8923 REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json <env mới> nohup .venv/bin/python api8018.py > api8923_dev.log 2>&1 &` | bạn |
| 8924 | THỬ admin + giao diện, gọi 8923: `ADMIN_API_PORT=8924 API8018_BASE_URL=http://127.0.0.1:8923 [FRONTEND_DIR=frontend_dev] nohup .venv/bin/python admin_api.py > admin8924_dev.log 2>&1 &` | bạn |
1. Thay đổi ảnh hưởng api8018 (api8018.py, module nó import, module mới, registry, general_config, dữ liệu) → chạy
   và test ở 8923 trước. Mọi /ask test gửi `"eval": true` (trừ bài thử 429).
2. Thay đổi giao diện/admin → thử ở 8924 (trỏ 8923). Tôi xem qua tunnel:
   `ssh -L 8923:127.0.0.1:8923 -L 8924:127.0.0.1:8924 thaop06@101.96.66.222 -p 8901` → `http://127.0.0.1:8924/`.
3. `admin_api.py:68` cố định `static_folder=frontend/` → 8924 và 8019 dùng CHUNG giao diện. Phải làm M0 (biến
   `FRONTEND_DIR`, bản sao `frontend_dev/`) TRƯỚC khi sửa giao diện. KHÔNG sửa `frontend/` cho tới khi deploy.
4. Bản thử dùng CHUNG dữ liệu production (FAQ log, K2, registry, chunks). Dữ liệu của module mới phải tách:
   `MEMORY_DATA_DIR=data/memory_test` (thử) / `data/memory_prod`. Câu gõ từ giao diện 8924 (không có eval) sẽ vào
   FAQ log thật → ghi lại danh sách để dọn.
5. Chỉ khi 8923/8924 đạt ĐỦ tiêu chí của đợt + tôi tự thử OK, bạn mới viết `scripts/deploy_<đợt>.sh` +
   `scripts/rollback_<đợt>.sh` (kiểm `/admin/active-jobs` → snapshot → sao lưu → đổi cấu hình/env → restart 8018
   [và 8019 nếu admin/giao diện đổi] → hỏi thử 5 câu eval → `verify_all.sh`), có chế độ `DRY_RUN=1`. TÔI tự chạy.
   Bạn KHÔNG restart 8018/8019 (bị chặn quyền "Production Deploy") và không đọc env của tiến trình production.
6. Mỗi tính năng có cờ trong `general_config.json` (khóa `llm` cho L0, `memory` cho M1 trở đi) để tắt nhanh bằng
   "Áp dụng" ở tab Cấu hình, không cần rollback.
CÁCH LÀM
- Sao lưu `*.before_<đợt>` trước mỗi đợt. Không tự commit (tôi commit). Chống overfit: cấu hình qua
  registry/general_config, không hardcode câu/bảng/tên.
- Mỗi đợt: code → unit test → kiểm thử theo mục 3 → BÁO CÁO NGẮN (sửa gì, test gì, kết quả, câu khác baseline
  và lý do) → dừng ở các điểm "CHỜ TÔI". Việc kỹ thuật thuần thì tự quyết và ghi vào báo cáo. Gặp quyết định ảnh
  hưởng người dùng mà tài liệu chưa có → hỏi 1 câu ngắn kèm đề xuất.
- LLM dao động theo tải: so CŨ/MỚI phải chạy XEN KẼ cùng lúc (A/B trong tiến trình, hoặc cờ `memory_off` kèm
  `eval:true` từ IP nội bộ). Không chạy LLM khác song song với eval.

## 1. ĐỢT L0 — KHẨN: đổi model chat sang vLLM (8018 đang lỗi ở mọi đường có LLM)
Hiện trạng: Ollama 10.2.13.58 chỉ còn model embedding. `api8018.py:76–81, 735–752` và `conflict_detection.py`
(import ở ~166, `ChatOllama` ở ~546–560) đang dùng `ChatOllama` với model `qwen2.5:14b-instruct-ctx16k` (đã mất).
Đích:
- Chat (tổng hợp, router, pandas agent, conflict_detection): vLLM OpenAI-compatible
  `LLM_BASE_URL=http://10.2.13.58:8037/vllm/v1`, model `qwen3.5-35b-a3b-int4`, header `x-ollama-seckey: <LLM_SECKEY>`,
  `extra_body={"chat_template_kwargs": {"enable_thinking": false}}`, temperature 0, max_model_len 32768.
  Dùng `langchain-openai` (`ChatOpenAI`, `default_headers`, `api_key` giả); cài vào .venv và ghim phiên bản.
  Router cần JSON: dùng `response_format={"type":"json_object"}` nếu vLLM hỗ trợ, giữ fallback regex hiện có.
- Embedding: giữ `OllamaEmbeddings` `qwen3-embedding:8b-ctx16k`, dùng khóa riêng `OLLAMA_EMBED_SECKEY`
  (mặc định = `OLLAMA_SECKEY` để tương thích). KHÔNG đổi model embedding (đổi thì phải build lại FAISS).
- Cấu hình qua env: `LLM_BACKEND=vllm|ollama` (giữ đường ollama làm phương án lùi), `LLM_BASE_URL`, `LLM_SECKEY`,
  `CHAT_MODEL`, `AGENT_MODEL`, `OLLAMA_EMBED_SECKEY`. Viết một hàm tạo LLM dùng chung (vd `llm_factory.py`) cho
  api8018 và conflict_detection.
Rủi ro phải kiểm:
- stop tokens cũ (`<|im_end|>`, "User:") có còn hợp lệ với model mới;
- định dạng ReAct của pandas agent (model mới có thể lẫn "thinking" hoặc xuống dòng khác);
- chữ Hán (`_CJK_RE` đã có);
- router JSON;
- độ dài trả lời, `num_predict=-1` ↔ `max_tokens`;
- ngữ cảnh 32k.
LƯU Ý ENV CỦA 8019 (đã kiểm khi soạn prompt, cần xác nhận lại): admin_api gọi `conflict_detection.py` bằng
subprocess, và subprocess kế thừa env của tiến trình 8019 (admin_api đã `load_dotenv()` lúc khởi động).
`conflict_detection.py` gọi `load_dotenv()` mặc định (không override), nên:
- biến MỚI thêm vào `.env` (vd `LLM_SECKEY`, `LLM_BACKEND`) → subprocess nhận được, không cần restart 8019;
- biến ĐÃ CÓ trong `.env` cũ (vd `CHAT_MODEL`, `AGENT_MODEL`) → subprocess vẫn thấy giá trị CŨ cho tới khi restart 8019.
→ Hoặc đặt tên biến mới cho model vLLM (vd `LLM_CHAT_MODEL`), hoặc ghi rõ trong deploy_l0.sh là phải restart 8019.
Hãy kiểm chứng bằng code/thử nghiệm và chọn phương án; ghi vào báo cáo L0.
Kiểm thử L0 (ở 8923):
- Unit 120+; `tests/eval/must_pass.py` (19 câu; nếu câu chữ LLM khác nhưng nội dung đúng thì sửa kỳ vọng và ghi rõ).
- Eval 101 câu → tạo **baseline MỚI** `tests/eval/baseline_<ngày>_vllm.json` (chạy ×3 để đo dao động), so với
  `after_gdB8*.json` (qwen2.5):
  - đường 0-LLM (K2, direct, table_ops, giảng viên nguyên văn, từ chối) PHẢI giống hệt;
  - đường LLM: đọc từng câu; 0 câu đúng→sai, 0 câu MỚI trả "không có thông tin", 0 chữ Hán, cảnh báo grounding
    không tăng;
  - đo p50/p95 theo đường (kỳ vọng nhanh hơn).
- Trang quản trị: chạy 1 lần kiểm tra xung đột trên văn bản nháp thử ở 8924 (conflict_detection gọi LLM mới).
- Tải 10 câu song song; bảo mật; `verify_all.sh` với API_BASE/ADM_BASE của bản thử.
- Chạy lại các câu demo trong `docs/C2_kich_ban_demo.md` trên 8923; nếu kết quả đổi thì CẬP NHẬT kết quả mong đợi
  trong C2/C1.
→ CHỜ TÔI #L0: gửi
- bảng kết quả;
- `scripts/deploy_l0.sh` + `rollback_l0.sh` (thêm biến vào `.env` theo hướng dẫn, restart 8018; restart 8019 hay
  không thì theo lưu ý env ở trên);
- hướng dẫn tôi thêm khóa vào `.env`.
ĐÂY LÀ ĐỢT DUY NHẤT LÊN 8018 TRƯỚC DEMO 12/10.

## 2. CÁC ĐỢT MODULE MEMORY (theo báo cáo mục 7 và quyết định Q1–Q16) — làm trên 8923/8924, CHƯA lên 8018 trước demo
Baseline cho mọi đợt = baseline vLLM của L0.
- **M0** Chuẩn bị (không đổi hành vi):
  - biến `FRONTEND_DIR` trong admin_api (mặc định `frontend`);
  - `frontend_dev/`: sửa `defaultUrl` (cổng trang 8019→8018, 8924→8923), bỏ gửi `X-API-Key` khi gọi /ask;
  - bộ test Phụ lục A (≥ 48 câu, giữ 14 câu khóa trong `tests/test_followup.py`) + ≥ 30 hội thoại Phụ lục B (JSON,
    có kết quả mong đợi);
  - `tests/eval/run_dialogues.py`; baseline hội thoại trên code hiện tại.
- **M1** Memory lõi:
  - `memory/` (followup, slots, resolver bằng slot, store JSON, cache có lock, writer nền idempotent);
  - chèn ★1–★3 vào `_ask_impl` sau cờ `memory.enable_memory`;
  - sửa H2 (lock `get_session`), H4 (`last_pk=None`), báo nhầm "thêm";
  - K2 trên câu đã giải; `meta.resolved_question`; LLM rewrite có code nhưng cờ tắt.
- **M2** Auth email/mật khẩu:
  - `auth_api.py` (Blueprint), scrypt cùng tham số NEUAI;
  - JWT access 15 phút (PyJWT, `MEMORY_JWT_SECRET` riêng) + refresh xoay vòng lưu băm;
  - khóa tạm, rate limit, miền email theo Q8;
  - script tạo tài khoản thử; `guest_policy`.
- **M3** Lịch sử phía server + UI:
  - trên `frontend_dev/chat.html`: đăng nhập/đăng ký có 2 ô đồng ý không tick sẵn; danh sách/xóa/xuất hội thoại;
    "🔎 Hiểu câu hỏi là: …"; mời đăng nhập cho khách kèm gợi ý câu đầy đủ;
  - `/admin/memory/stats`;
  - bản nháp chính sách dữ liệu (Q7).
- M4 (Mongo) HOÃN tới khi tôi cấp thông tin (Q12). M5 cá nhân hóa + M6 hệ thống trường: sau demo, chờ tôi.
Tiêu chí mỗi đợt (theo báo cáo mục 7):
- 0 câu đúng→sai;
- câu độc lập +≤ 5 ms p50 ở mỗi đường; đường 0-LLM vẫn 0-LLM;
- nhận biết nối tiếp: 0 báo nhầm trên câu khóa, recall ≥ 90% bộ A;
- hội thoại ≥ 85%;
- bảo mật auth 100%;
- tải song song nhiều phiên không lẫn trạng thái.
→ CHỜ TÔI sau M1 (tôi thử hội thoại trên 8924) và sau M3 (tôi thử UI đăng nhập/lịch sử). Deploy module lên
8018/8019 chỉ khi tôi yêu cầu (sau demo), bằng `scripts/deploy_mem<n>.sh`.

## 3. KIỂM THỬ ĐẦY ĐỦ (mỗi đợt, ở 8923/8924)
1. Unit: `PATH=.venv/bin:$PATH bash tests/run_all.sh` → OK hết (120 cũ + mới).
2. Câu bắt buộc: `TRACE_LOG=$PWD/api8923_dev.log .venv/bin/python tests/eval/must_pass.py http://127.0.0.1:8923/ask`.
3. Hồi quy 101 câu: `tests/eval/run_eval_http.py` (có TRACE_LOG), so baseline, đọc TỪNG câu khác; câu LLM khác
   → A/B xen kẽ ×3.
4. Hội thoại đa lượt (từ M0): `tests/eval/run_dialogues.py` — tỉ lệ đạt, liệt kê câu sai.
5. Độ trễ: p50/p95 theo đường (trace `path`), CŨ vs MỚI chạy xen kẽ.
6. Tải: `tests/eval/load_test.py http://127.0.0.1:8923/ask $PWD/api8923_dev.log 10` (M1 thêm nhiều session_id song song).
7. Bảo mật: `tests/eval/security_test.sh` (8923/8924). Từ M2: `tests/eval/security_auth.sh` (token sửa/hết hạn/
   `alg:none`/sai aud, refresh dùng lại, khóa sau 5 lần sai, IDOR, brute force, thiếu secret).
8. `API_BASE=http://127.0.0.1:8923 ADM_BASE=http://127.0.0.1:8924 bash verify_all.sh` → 0 FAIL.
9. Giao diện (tôi làm): theo checklist bạn viết cho đợt đó.

## 4. TÀI LIỆU BẠN PHẢI VIẾT (trong ~/chatbot_test/docs/)
- `MEM_ket_qua_<đợt>.md` cho mỗi đợt: bảng tiêu chí, kết quả, câu khác baseline + lý do/bằng chứng.
- `MEM_huong_dan_kiem_thu.md` — HƯỚNG DẪN KIỂM THỬ CHO TÔI, gồm:
  - mở tunnel; mở 8924 và cấu hình; tạo/dùng tài khoản thử;
  - checklist dạng bảng (bước · câu gõ nguyên văn · kết quả mong đợi · ☐ OK/☐ Lỗi) cho:
    - L0: câu bảng, RAG, giảng viên, so sánh, từ chối, admin kiểm tra xung đột;
    - M1: ≥ 10 hội thoại nối tiếp ("còn năm 2024 thì sao?", "thầy ấy dạy môn gì?", "ngành đó học phí bao nhiêu?",
      "kể thêm"…), câu độc lập không bị nối nhầm, "đăng ký học thêm môn";
    - M2/M3: đăng ký, đăng nhập sai 5 lần, đăng xuất, lịch sử, xóa, xuất dữ liệu, khách hỏi câu nối tiếp → mời
      đăng nhập + gợi ý;
  - cách đọc kết quả; cách dọn dữ liệu thử (FAQ log, `data/memory_test`).
- Cập nhật `HANDOFF_20261005.md`: trạng thái từng đợt, cờ, biến môi trường, bẫy mới. Cập nhật `docs/C1`/`C2` nếu
  kết quả mong đợi đổi do model mới.

## 5. BẮT ĐẦU
1. Đọc tài liệu ở đầu prompt; chạy `git status`, `git log -3`; kiểm tra cổng 8018/8019/8923/8924; gọi thử vLLM và
   embedding (khóa lấy từ env, không in ra).
2. Báo ngắn kế hoạch L0 (file sẽ sửa, cách test) rồi LÀM LUÔN L0 trên 8923 (đã được duyệt) → dừng ở CHỜ TÔI #L0.
3. Sau khi tôi báo 8018 OK: làm M0 → M1 → (CHỜ TÔI) → M2 → M3 → (CHỜ TÔI).
