# PROMPT — Phiên chat mới: tiếp tục NEU-Ally (cập nhật 10/10/2026 — sau đợt q1)

> Dán vào chat mới: "Đọc `~/chatbot_test/PROMPT_TIEP_THEO_20261010.md` rồi làm theo". Trả lời bằng **tiếng Việt**.
> File không chứa khóa, mật khẩu, chuỗi kết nối. Demo ~12/10, **đóng băng code 11/10**.

**13/10 (sắp xếp) — vị trí MỚI: release + mốc deploy + bản chụp quay lui ở `deploy/` (`deploy/releases/release_*`,
`deploy/state/<đợt>_last`, `deploy/snapshots/`, `deploy/logs/`); log server `logs/api8018.log`, `logs/admin_api.log`; công cụ
`scripts/{verify_all.sh,build_vectorstore.py,delete_file_clean.py,check_chunks_detail.py}`; bộ 101 câu `tests/eval/test_questions.csv`.
Khởi động lại 8019 (nếu cần): `nohup .venv/bin/python admin_api.py > logs/admin_api.log 2>&1 &`.**

**13/10 — đã dọn hệ thống (gốc 337 → 66 mục; sao lưu / release / log cũ ở `_archive/`, prompt cũ ở `docs/lich_su/`, thử nghiệm OCR ở
`thu_nghiem/`) — chi tiết dòng 13/10 đầu HANDOFF. Banner API Key admin đã sửa + deploy.**

**12/10 chiều — đợt y2030 (năm không có dữ liệu 0-LLM, API Key admin, IP thật sau proxy chatts) xong trên dev, chờ người dùng chạy
`scripts/deploy_y2030.sh` — xem `docs/MEM_ket_qua_y2030.md`. C3: lệnh đầu `docs/C3_don_faq.md`. S9: `docs/S9_HTTPS_PROXY_TUONG_LUA.md`.**

**12/10 — TRẠNG THÁI THẬT (đã kiểm chứng; các dòng 10/10 bên dưới đã cũ):** production 8018 = **cq1m5 bản cuối** (deploy lại 10/10
11:31, gồm q1 + M4 kho JSON + câu khó + cá nhân hóa + 4 lỗi sửa), cờ auth / memory / `enable_llm_rewrite` / `personalization.enabled`
đều BẬT (cá nhân hóa bật CÓ CHỦ Ý cho thầy xem). Sửa gì: làm ở 8923/8924, test đủ (mục 5) rồi mới làm release + deploy. Giữ nguyên
khóa cũ và mật khẩu tài khoản thầy. `.env` đã 600. Còn treo: commit cq1m5, C1/C3/video, NEUAI chưa gọi 8018, 8018 mở Internet (sau demo
mới làm proxy + HTTPS) — chi tiết ở dòng 12/10 đầu mục VIỆC TREO của HANDOFF.

Bạn tiếp tục dự án **NEU-Ally** (`~/chatbot_test`) — chatbot tư vấn tuyển sinh / học tập / quy chế của Đại học Kinh tế Quốc dân.

**10/10 tối (đợt cq1 + m5) — XONG trên bản thử, production CHƯA có (lên SAU demo):** câu nối tiếp khó (lai luật + LLM viết lại
~0,4 s + ký ức nền; câu khó 3/18 → 17/18, 45/45 ×3 giữ nguyên) + cá nhân hóa tối thiểu (hồ sơ 4 trường, đồng ý riêng, điền slot "khóa em /
ngành em" + xưng hô, học từ hội thoại có xác nhận). Báo cáo `docs/MEM_ket_qua_cq1_m5.md`; test tay `docs/HUONG_DAN_TEST_NHO_NGU_CANH.md`
mục 13–14. 8923 chạy kèm `MEMORY_LLM_REWRITE=1 MEMORY_PERSONALIZATION=1`. Deploy (người dùng, sau demo): `DRY_RUN=1 bash
scripts/deploy_cq1m5.sh` (đạt) → `ENABLE_LLM_REWRITE=1 bash scripts/deploy_cq1m5.sh` (gói gồm cả M4 vì m4 chưa deploy). Chưa commit
(nhánh hiện tại `q1-m4-20261010`).**

**10/10 tối — NGƯỜI DÙNG CHỐT: production GIỮ kho JSON (không chuyển Mongo). Code M4 (tùy chọn MEMORY_STORE=mongo, mặc định json)
đóng gói `release_m4/` — CHỜ NGƯỜI DÙNG: `DRY_RUN=1 bash scripts/deploy_m4.sh` (đạt) → `bash scripts/deploy_m4.sh` (chỉ restart 8018,
hành vi không đổi); rollback `scripts/rollback_m4.sh`. Commit `5ba2a6a` trên nhánh `q1-m4-20261010` (gộp vào main: `git checkout main &&
git merge --ff-only q1-m4-20261010`). Hướng dẫn test nhớ ngữ cảnh: `docs/HUONG_DAN_TEST_NHO_NGU_CANH.md`. Cá nhân hóa (M5) CHƯA làm.**

## 0. CÁCH LÀM (người dùng yêu cầu 09/10)
- **Bắt đầu làm luôn**, ít hỏi xác nhận: với các việc ở mục 3, tự chẩn đoán bằng trace/log → sửa theo cơ chế tổng quát → kiểm thử đầy
  đủ (mục 5) → báo kết quả. Chỉ hỏi khi: đụng production, xóa/ghi đè dữ liệu thật, đổi khóa/bảo mật, việc ngoài danh sách, hoặc
  quyết định ảnh hưởng trực tiếp người dùng cuối mà tài liệu chưa nói.
- **Chỉ sửa trong `~/chatbot_test`.** Thư mục khác (vd `/home/thaop/project/NEUAI`) CHỈ ĐỌC. Cài gói: `.venv/bin/python -m pip install …`
  + ghim `requirements.txt`. Không đụng Redis :6379 / mongod của máy.
- **KHÔNG restart / sửa 8018 / 8019.** Thử ở 8923 / 8924. Lên production: `release_<đợt>/` + `MANIFEST.sha256` + `scripts/deploy_<đợt>.sh`
  / `rollback_<đợt>.sh` (có `DRY_RUN=1`, chỉ restart cổng cần thiết) → người dùng tự chạy.
- Mỗi đợt: sao lưu `*.before_<đợt>`; ghi **baseline TRƯỚC khi sửa**; so trước/sau; **0 câu đúng→sai**; hồi quy quan trọng hỏng → dừng,
  báo nguyên nhân, không mở rộng phạm vi. **Không tự commit.**
- **Khóa** (`LLM_SECKEY`, `OLLAMA_EMBED_SECKEY`, `API_AUTH_TOKEN`, `MEMORY_JWT_SECRET`, `NEUAI_CLIENT_KEY`, `MONGODB_URI`) chỉ trong `.env`
  (git bỏ qua) — không in ra log / báo cáo / màn hình.
- Mọi `/ask` khi test gửi `"eval": true`. Chống overfit: cấu hình qua `general_config.json` / registry; dữ liệu bảng là nguồn sự thật;
  không vá theo từng câu. Giao diện: KHÔNG emoji, dùng icon nét `.ico .ico-<tên>` (`frontend_dev/css/common.css`).
- Bẫy so chữ: bỏ dấu thì "có"="cô", "vậy"="vay", "thế"="thẻ" → từ ngắn so trên chữ CÓ DẤU.
- **BẪY QUAN TRỌNG:** `general_config.json` dùng CHUNG với production và đang bật đăng nhập → 8923 PHẢI chạy kèm
  `MEMORY_DATA_DIR=$PWD/data/memory_test` (thiếu → ghi vào kho tài khoản production `data/memory_prod`).
- Chạy nền lâu: chờ theo PID; không `pgrep -f`.

## 1. ĐỌC NHANH (theo thứ tự, đọc lướt)
`HANDOFF_20261005.md` (đầu file: các dòng in đậm mới nhất) → `docs/MEM_ket_qua_q1.md` → `docs/MEM_ket_qua_int1.md` → `docs/MEM_ket_qua_mem4.md` →
`docs/MEM_ket_qua_M3.md` → `docs/TICH_HOP_NEUAI.md`. Thiết kế / quyết định khi cần: `docs/MEM_bao_cao_thiet_ke_20261006.md`,
`docs/MEM_quyet_dinh_20261006.md`. Phương pháp (trình bày cho thầy): `docs/PHUONG_PHAP_NHO_NGU_CANH_VA_CA_NHAN_HOA.md`.

## 2. TRẠNG THÁI HIỆN TẠI (10/10; cập nhật 12/10)
- **12/10: production = cq1m5 bản cuối (`.deploy_cq1m5_last` 20261010_113124), câu khó + cá nhân hóa BẬT có chủ ý. Các dòng
  "chờ deploy" / "production = int1" bên dưới đã cũ.**
- **Đợt q1 ĐÃ DEPLOY (10/10 05:00) → production = q1. M4 Mongo xong trên dev (tùy chọn `MEMORY_STORE=mongo`, DB `neually_test`).**
- (cũ) Đợt q1 (10/10) XONG trên dev, release `release_q1/` + `scripts/deploy_q1.sh` — việc 1–4 của
  mục 3 đã làm (báo cáo `docs/MEM_ket_qua_q1.md`). Nếu người dùng đã deploy: production = q1 (`.deploy_q1_last`).
- **Production 8018/8019 = bản int1** (deploy 15:41, `.deploy_int1_last`), **đăng nhập + nhớ ngữ cảnh BẬT** (`general_config.json`
  `memory.enable_auth/enable_memory = true`, có chủ ý). Git đã commit tới `a351651`; `release_*/` không đưa vào git.
- Admin production: `11236212@st.neu.edu.vn` (vai trò admin, `data/memory_prod`). Admin bản thử: cùng email trong `data/memory_test`.
- Commit `e1483fa` (OCR `qwen35_vllm`: `pipeline_pdf.py`, `admin_api.py`) do người dùng làm — 8019 có thể chưa restart với bản này.

| Đợt | Nội dung | Trạng thái |
|---|---|---|
| L0, L0b, M1, G1, G2, G2b, G2c | vLLM qwen3.5; câu học phí / bảng; nhớ ngữ cảnh slot 0-LLM; trả lời 1 người theo registry; kiểm tra sẵn sàng bảng; matcher; so sánh N ngành (A/B 84/84) | production |
| M2 | Đăng nhập email/mật khẩu (scrypt tham số NEUAI, JWT 15' + refresh 14 ngày xoay vòng lưu băm, khóa 5 lần sai, rate limit), JSON store (hội thoại JSONL nối thêm, ghi ngoài khóa), bộ ghi nền; khách khi bật auth → mời đăng nhập + gợi ý câu đầy đủ | production |
| M3 | Lịch sử phía server, xuất / xóa dữ liệu, giao diện đăng nhập mẫu NEU AI, vai trò student / elevated_student / teacher / admin (`scripts/mem_set_role.py`), trang admin tab "Người dùng & thống kê" (`/admin/users*` cần X-API-Key + Bearer admin), icon nét, `frontend_dev/vendor/`, bản nháp chính sách dữ liệu | production |
| mem4 | Sửa nhớ ngữ cảnh: "Thế/Vậy + slot"; lượt không kết quả không phá ngữ cảnh; tỉnh lược không giải được → thử quy tắc sau, chặn "các thầy", hỏi lại khi không rõ người; slot văn bản cho câu nối tiếp sau RAG, lọc CHẶT | production |
| q1 | agent không lộ dòng gỡ lỗi; câu có/không về phương thức không có trong dữ liệu → 0-LLM (`table_ops.absent_group_value_answer`); "X có phải là <chức vụ> không" → 0-LLM (`_sp_role_yesno`, theo `role_columns`); K2 ghi `focus`; khách bị mời đăng nhập: slot theo câu gợi ý; `POST /auth/change-password` + menu "Đổi mật khẩu"; khóa JWT bản thử riêng (`MEMORY_JWT_SECRET_ENV`) | dev, **chờ deploy_q1** |
| int1 | NEUAI của thầy gọi 8018 nhớ được ngữ cảnh: client tin cậy header `X-Client-Key` (`integration_clients.py`, `general_config.json integration.clients`, khóa `NEUAI_CLIENT_KEY`), rate limit theo người dùng NEUAI, `meta.answer_status` (ok/no_result/clarify/needs_login/refused), dựng lại ngữ cảnh từ `history`; gói giao thầy `docs/TICH_HOP_NEUAI.md` + `integration/neuai/` (neu.agent.ts, agentControllers.diff, smoke_test.mjs) | production; **thầy chưa tích hợp** phía NEUAI |

Số liệu kiểm thử cuối (q1, 10/10): unit **323/323**; must_pass 19/19; hội thoại **45/45** đăng nhập · NEUAI · khách login_required
(ref = `tests/eval/dialogues_q1_login_20261010.json`; ref cũ 08/10 lệch ở #38 vì K2 nay ghi focus); "khách legacy" KHÔNG chạy được khi
config chung bật auth; 101 câu: 2 đổi đường chủ đích (#21, #70 → 0-LLM), 0 câu 0-LLM đổi nội dung, 0 lộ gỡ lỗi (so
`after_int1on_20261009.json`; baseline mới `after_q1_20261010_run2.json`); A/B 84/84; readiness 100%; g2_e2e 9/9; g1_scoped ×3 24/24;
security_auth **52/52**; security_test 6/6; verify_all 0 FAIL; load_auth 10/10; m2_latency khách 9,3 / Bearer 11,3 ms.

## 3. VIỆC CẦN LÀM (làm theo thứ tự; tự làm, báo kết quả sau mỗi việc)
**Việc 1–4 ĐÃ XONG (q1, đã deploy 10/10 05:00) và việc 5 M4 XONG trên dev (`docs/MEM_ket_qua_M4.md`; production vẫn JSON).** Còn: hỗ trợ
demo (C1 / video / C3 --apply do người dùng chạy); sau demo: đưa production lên Mongo nếu người dùng quyết (mục 5 báo cáo M4), M5/M6.
Phát hiện mở: cổng 8018 lộ ra Internet (IP lạ quét) → đề xuất tường lửa; `.env` quyền 664 → đề xuất `chmod 600 .env` (người dùng
quyết, đụng file khóa); #39 thứ tự bản ghi template không ổn định (vô hại).
1. **Kiểm production sau int1** (chỉ đọc / gọi `/ask` với `eval:true`): `curl 127.0.0.1:8018/me` (401), chạy
   `NEU_ALLY_BASE_URL=http://127.0.0.1:8018 NEU_ALLY_CLIENT_KEY=<từ .env, không in> node integration/neuai/smoke_test.mjs` → ĐẠT;
   xem `logs/api8018.log` có request NEUAI (IP 172.30.2.3) mới không và `memory_kind` của chúng.
2. **Lỗi chất lượng đã biết** (đường LLM / agent; chẩn đoán bằng trace, sửa tổng quát, đo lại ×3 vì LLM dao động):
   - agent pandas đôi khi **lộ dòng gỡ lỗi** (eval #88 "Ngôn ngữ Trung Quốc… 2024": "Số dòng chứa 'Trung': 0…") → mở rộng bộ lọc
     `_AGENT_DEBUG_RE` / `_agent_safe_observation` (`api8018.py`) theo dạng tổng quát;
   - #21 "Ngôn ngữ Anh năm 2015 … Đánh giá năng lực …" đôi khi "chưa có dữ liệu" (đúng: chỉ phương thức Chuẩn 31.08);
   - "Quê quán của thầy Nguyễn Trung Tuấn" (LLM khoanh vùng không nói rõ "chưa có"); "Bùi Cẩm Vân có phải là Trưởng khoa không?"
     (có lượt không có chữ "không") — xem `tests/eval/g1_scoped.py`;
   - lượt trả lời bằng câu đã duyệt (K2) KHÔNG ghi `focus` → "ngành đó…" ngay sau lượt K2 không giải được (ghi `focus` từ citation
     bảng của bản ghi K2).
3. **Bảo mật trước demo** (làm script / tính năng, người dùng tự chạy phần đụng production / khóa):
   - tách khóa JWT bản thử: 8923 dùng `MEMORY_JWT_SECRET_TEST` (sinh vào `.env`, không in) — sửa cách đọc khóa trong `auth_api.py`
     (vd env `MEMORY_JWT_SECRET_ENV` chọn tên biến) + cập nhật lệnh khởi động 8923 trong HANDOFF / prompt; production giữ nguyên;
   - chức năng **Đổi mật khẩu** (`POST /auth/change-password`: mật khẩu cũ + mới, token_version+1, thu hồi refresh, audit; giao diện
     trong menu tài khoản `frontend_dev/chat.html`; unit + security_auth thêm ca) → release + deploy script.
4. **C1 / C2 / C3 cho demo**: cập nhật `docs/C2_kich_ban_demo.md` (thêm cảnh: đăng nhập, lịch sử, nhớ ngữ cảnh "CNTT 2025 → còn 2024 →
   Thế năm 2023", câu nối tiếp theo văn bản liêm chính học thuật, admin phân quyền, tích hợp NEUAI) + `docs/C1_checklist_UI.md`; chuẩn bị
   lệnh dọn FAQ log (`scripts/c3_group_faq.py`, `scripts/c3_delete_faq.py` — chỉ XEM TRƯỚC, `--apply` để người dùng chạy).
5. **M4 MongoDB** (sau khi xong 1–4; dùng `MONGODB_URI` trong `.env` — Mongo CỦA NGƯỜI DÙNG, không phải của thầy): cài + ghim `pymongo`;
   `MongoMemoryStore` cùng interface `JsonMemoryStore` (`memory/store.py`: users, refresh_tokens, audit, chat_sessions, messages theo schema
   6.1 — tên trường đã tương thích); chọn kho bằng env `MEMORY_STORE=json|mongo`, DB `neually_test` cho bản thử; index (email unique,
   `{user_id, updated_at}`, TTL `expires_at`); ghi vẫn qua bộ ghi nền, idempotent theo `_id`; script chuyển JSON → Mongo; kiểm kết nối
   bằng `ping` (chỉ báo được / không, KHÔNG in URI); chạy lại TOÀN BỘ test M2/M3/mem4/int1 với `MEMORY_STORE=mongo`; đo độ trễ
   (+≤ 5 ms câu độc lập). Không tạo user/quyền Mongo; chỉ dùng DB mà URI cho phép. Production vẫn JSON tới khi người dùng quyết.

Sau demo (chỉ ghi nhận, chưa làm): M5 cá nhân hóa (hồ sơ 4 trường, chỉ điền slot, có đồng ý); M6 SSO Microsoft / OTP (chờ Ban CNTT);
LLM viết lại câu mơ hồ (`memory.enable_llm_rewrite`); API quản trị cũ bắt buộc JWT admin; G2 cho văn bản; G3/P5; HTTPS + duyệt chính sách
dữ liệu (Q7/Q9) trước khi mở cho sinh viên; đổi các khóa đã lộ trong commit `6c30fa5` (người dùng tự làm).

## 4. KHỞI ĐỘNG BẢN THỬ
```bash
cd ~/chatbot_test
kill $(ss -ltnp | grep -E ':89(23|24) ' | grep -o 'pid=[0-9]*' | cut -d= -f2)
MEMORY_ENABLE=1 MEMORY_AUTH_ENABLE=1 MEMORY_DATA_DIR=$PWD/data/memory_test MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST API_PORT=8923 \
  REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json nohup .venv/bin/python api8018.py > logs/api8923_dev.<đợt>.log 2>&1 &
MEMORY_DATA_DIR=$PWD/data/memory_test FRONTEND_DIR=frontend_dev ADMIN_API_PORT=8924 API8018_BASE_URL=http://127.0.0.1:8923 \
  nohup .venv/bin/python admin_api.py > logs/admin8924_dev.<đợt>.log 2>&1 &
```
8923 không có `/health` (404 = đã chạy). Tài khoản thử: `data/memory_test_creds.json` (sec.a, sec.b, load.u*; 600).
[q1] 8923 ký JWT bằng `MEMORY_JWT_SECRET_TEST` (trong `.env`) — thiếu `MEMORY_JWT_SECRET_ENV` thì 8923 dùng khóa production và log cảnh báo.

## 5. KIỂM THỬ ĐẦY ĐỦ (mỗi đợt; so baseline mới nhất)
- Unit: `PATH=.venv/bin:$PATH bash tests/run_all.sh` (308).
- `TRACE_LOG=$PWD/logs/api8923_dev.<đợt>.log .venv/bin/python tests/eval/must_pass.py http://127.0.0.1:8923/ask` → 19/19.
- 101 câu: `tests/eval/run_eval_http.py http://127.0.0.1:8923/ask tests/eval/after_<đợt>.json tests/eval/test_questions.csv` → so
  `tests/eval/after_int1on_20261009.json` (0 đổi đường, 0 câu 0-LLM đổi nội dung; câu LLM khác → đọc, nghi ngờ thì chạy lại ×3).
- Hội thoại 45: `tests/eval/run_dialogues.py URL OUT` với `--login` (env DLG_EMAIL/DLG_PASSWORD từ creds), `--guest-lr --ref
  <kết quả --login mới nhất>` (từ q1; ref cũ `dialogues_m2off_20261008.json` lệch #38), `--neuai`; `--only <id>` để chạy một phần.
- 101 câu: chạy kèm `TRACE_LOG=$PWD/logs/api8923_dev.<đợt>.log` (thiếu thì file kết quả không có `path` → không so được đường đi).
- A/B bảng: `MEMORY_DATA_DIR=$PWD/data/memory_test AB_MODES=A REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json .venv/bin/python
  tests/eval/ab_table_vs_rag.py OUT --runs 2` → 84/84 (chấm lại chế độ A bằng `grade()`; `ab_regrade.py` lỗi chia 0 khi chỉ có A).
- Readiness 2 bảng (POST `/admin/readiness-check`, cfg từ registry staging), `tests/eval/g2_e2e.py` (9/9), `tests/eval/g1_scoped.py` (7–8/8),
  `API_BASE=http://127.0.0.1:8923 ADM_BASE=http://127.0.0.1:8924 bash scripts/verify_all.sh` (0 FAIL), `tests/eval/security_test.sh` (6/6),
  `tests/eval/security_auth.sh` (52/52; tốn 4 lượt đăng ký/lần — > 2 lần/giờ thì restart 8923; chờ ≥ 65 s trước load_auth / m2_latency), `tests/eval/load_auth.py` (10/10),
  `tests/eval/load_test.py`, `tests/eval/m2_latency.py` (độ trễ trước/sau), `integration/neuai/smoke_test.mjs`.
- Báo cáo mỗi đợt: `docs/MEM_ket_qua_<đợt>.md` (nguyên nhân, file đổi + sao lưu, trước/sau, số test, độ trễ, production không bị tác động);
  cập nhật HANDOFF (đầu file) và prompt này.

## 6. BẮT ĐẦU
Đọc nhanh mục 1 → `git status`, `git log -3`, kiểm cổng 8018/8019/8923/8924 (chỉ xem) → làm luôn việc 1 rồi lần lượt mục 3.
