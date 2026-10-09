# int1 — Tối ưu 8018 cho hệ thống NEUAI của thầy gọi tới (09/10/2026)

Trạng thái: **XONG trên dev 8923 — release `release_int1/` + `scripts/deploy_int1.sh` (DRY_RUN đạt) CHỜ NGƯỜI DÙNG CHẠY.**
Production 8018/8019 không bị tác động. Gói giao cho thầy: `docs/TICH_HOP_NEUAI.md` + `integration/neuai/`.

## 1. Vấn đề (bằng chứng)
- NEUAI (`backend/src/services/agents/neu.agent.ts`) gửi `session_id: neu_${Date.now()}` — mới mỗi câu; `user: 'neu_user'`; không khóa.
  Log 8018 09/10 13:47 (IP 172.30.2.3): "còn 2024 thì sao" → `ambiguous`, "tỉnh lược nhưng không có câu trước" → bảng 2024 nhiều ngành.
- Production bật đăng nhập → NEUAI (không Bearer) là khách `login_required` → kể cả có session cố định cũng bị "mời đăng nhập".
- Rate limit 15 câu/phút/IP → mọi người dùng NEUAI chung 1 IP → cả NEUAI chỉ 15 câu/phút.
- NEUAI đoán "có dữ liệu không" bằng regex trên chữ trả lời.

## 2. Đã làm (phía NEU-Ally)
| File | Nội dung |
|---|---|
| `integration_clients.py` (mới) | Client tin cậy qua header `X-Client-Key`; danh sách ở `general_config.json` `integration.clients` (tên, biến env chứa khóa, bật/tắt, giới hạn); khóa trong `.env` (`NEUAI_CLIENT_KEY`, 54 ký tự, sinh ngẫu nhiên, không in); so sánh `hmac.compare_digest`; header có mà sai khóa → 401 `invalid_client_key`; id người dùng băm sha256 theo tên client; nhận `user_id` hoặc `user` |
| `api8018.py` | Client đúng khóa: khóa trạng thái = (`neuai:<session_id>`, `neuai:<id băm>`) → không lẫn giữa người dùng NEUAI, không đụng phiên chat.html; luôn nhớ ngữ cảnh; KHÔNG mời đăng nhập; rate limit theo từng người dùng (15/phút) + trần cả client (300/phút) thay cho theo IP; FAQ log ghi `neuai:<id băm>`, không email; `history` (≤ 3 câu hỏi trước) → dựng lại ngữ cảnh khi trạng thái trống (`_mem_replay_history`, 0 LLM). **Mọi request**: `meta.answer_status` = `ok` / `no_result` / `clarify` / `needs_login` / `refused` (không đổi nội dung trả lời) |
| `general_config.json` | `integration.clients = [{name: neuai, key_env: NEUAI_CLIENT_KEY, enabled: true, rate_per_user_per_min: 15, rate_total_per_min: 300}]` (client chỉ hoạt động khi có khóa trong env) |
| Test | `tests/test_integration_client.py` (10); `tests/eval/run_dialogues.py` `--neuai` (đúng body NEUAI + khóa) / `--neuai-raw` (như NEUAI đang gọi) |
| Gói cho thầy | `integration/neuai/neu.agent.ts` (thay file cùng tên của NEUAI, giữ export cũ, thêm `askNeuInfoDetailed` / `neuResultHasData`, bỏ gọi `/metadata` mỗi câu), `agentControllers.diff` (truyền `sessionId`, `userId`, 3 câu hỏi trước từ `chatHistory`), `smoke_test.mjs` (node ≥ 18); `docs/TICH_HOP_NEUAI.md` (hợp đồng API, mã lỗi, riêng tư, câu thử) |

Sao lưu: `api8018.py.before_int1`, `general_config.json.before_int1`, `tests/eval/run_dialogues.py.before_int1`.

## 3. Kết quả (dev 8923, cấu hình như production: đăng nhập + nhớ ngữ cảnh bật)
| Kiểm | Kết quả |
|---|---|
| NEUAI gọi **như hiện nay** (session mới mỗi câu, không khóa) — hội thoại #37, #39 | **0/2** (tái hiện đúng lỗi thầy gặp) |
| NEUAI gửi session cố định + khóa — 45 hội thoại | **45/45 · 105/105 lượt** |
| 10 người NEUAI song song, CÙNG session_id, cùng IP | **10/10** đúng ngành của mình |
| `smoke_test.mjs` (hàm mẫu cho NEUAI) gọi 8923 | ĐẠT: "còn 2024 thì sao" → CNTT 2024; "Thế năm 2023?" → CNTT 2023 |
| Unit | **308/308** (+10) |
| must_pass · hội thoại đăng nhập · khách login_required | 19/19 · 45/45 · 45/45 |
| Hồi quy 101 câu (so mem4) | 0 lỗi · **0 đổi đường** · **0 câu 0-LLM đổi nội dung** · không câu nào mới nói "không có dữ liệu" |
| A/B bảng · readiness · g2_e2e · g1_scoped | 84/84 · 100% · 9/9 · 8/8 |
| security_auth · security_test · verify_all · load_auth · load_test | 46/46 · 6/6 · 0 FAIL · 10/10 · ĐẠT |
| Độ trễ `m2_latency` (23 câu 0-LLM, tường p50) | khách 9,5 ms · Bearer 10,3 ms (mem4: 8,9 / 10,1 — trong nhiễu) |

## 4. Deploy (người dùng chạy) và lưu ý
`DRY_RUN=1 bash scripts/deploy_int1.sh` (đạt) → `bash scripts/deploy_int1.sh` — chỉ restart 8018; sau restart tự thử client NEUAI.
Rollback: `bash scripts/rollback_int1.sh` (chỉ khôi phục `api8018.py` của mem4).
- `release_int1/` chép theo đĩa nên CÓ thay đổi OCR của commit `e1483fa` (`pipeline_pdf.py`, `admin_api.py`) — không thuộc int1, không
  được đợt này kiểm thử riêng; `admin_api.py` chỉ có hiệu lực khi restart 8019 (deploy_int1 không restart 8019); rollback_int1 KHÔNG
  đụng 2 file này.
- Gửi thầy: `docs/TICH_HOP_NEUAI.md` + thư mục `integration/neuai/` + giá trị `NEUAI_CLIENT_KEY` trong `.env` qua kênh riêng
  (không qua git / chat). Khi NEUAI chưa sửa: hành vi như cũ (không lỗi).
- Công cụ do tác tử NEUAI tự gọi (`neuTool.execute`) không có sessionId → mô tả công cụ đã dặn tác tử gửi câu đầy đủ; chỗ gọi trực
  tiếp trong `agentControllers.ts` (đường chính) dùng session + history.
- 8923 phải luôn chạy kèm `MEMORY_DATA_DIR=$PWD/data/memory_test` — `general_config.json` (dùng chung) đang bật đăng nhập, thiếu biến
  này bản thử sẽ ghi vào kho tài khoản production `data/memory_prod`.
