# NEU-Ally — Báo cáo nghiên cứu & thiết kế: Memory · Personalization · Auth

Ngày 06/10/2026. Người đọc: minhthu27 (chủ dự án). Trạng thái: **ĐỀ XUẤT — chờ duyệt. Chưa sửa code, chưa cài gói,
chưa tạo DB, chưa restart gì.** File này chỉ là tài liệu.

Ký hiệu độ tin cậy dùng xuyên suốt:
- **[ĐKC]** — đã kiểm chứng trong code hoặc bằng lệnh chạy trong phiên này (ghi file:dòng hoặc lệnh).
- **[TL]** — theo tài liệu/bài báo bên ngoài (có nguồn ở mục 9). Số liệu benchmark của nhà cung cấp ghi rõ **(NCC)**.
- **[GĐ]** — giả định / ước lượng của tôi, cần đo lại ở M0–M1.

---

## 0. ⚠ PHÁT HIỆN KHẨN (ngoài phạm vi module, ảnh hưởng demo 12/10)

1. **[ĐKC] Máy chủ Ollama `10.2.13.58:8037` hiện KHÔNG còn model chat.** `GET /api/tags` (14:58 06/10) chỉ trả
   `['qwen3-embedding:8b', 'qwen3-embedding:8b-ctx16k']`. Gửi 1 câu RAG (`eval:true`) lên **8923** → HTTP 500,
   log: `model 'qwen2.5:14b-instruct-ctx16k' not found (404)`. Production 8018 dùng cùng `OLLAMA_SERVER` mặc định
   (`api8018.py:76`; `.env` không ghi đè) nên **gần như chắc chắn mọi đường cần LLM trên 8018 đang lỗi** (RAG, agent,
   router, câu giảng viên tổng hợp). Các đường 0-LLM (K2, trực tiếp bảng, table_ops, từ chối) vẫn chạy. Tôi KHÔNG
   kiểm tra 8018 (không gửi request vào production) và không đọc env của tiến trình 8018 (bị chặn). → **Cần báo quản
   trị máy LLM ngay.** Vì vậy phép đo độ trễ "1 lượt LLM viết lại câu" trong báo cáo này là **ước lượng**, đo lại khi
   model có lại.
2. **[ĐKC] Redis :6379 đang lắng nghe `0.0.0.0` và `[::]`** (`ss -ltn`) — dùng chung với dịch vụ khác. Tôi không
   kết nối. Nếu không có mật khẩu và cổng mở ra ngoài thì là rủi ro của dịch vụ khác; nêu để anh/chị chuyển quản trị.
3. **[ĐKC] `frontend/chat.html` khi được phục vụ từ 8924 vẫn gọi 8018**: `defaultUrl(8018)` (`chat.html:212–219`)
   lấy cổng cố định 8018. Hiện bản thử 8924 chỉ trỏ đúng 8923 nếu người thử đã tự nhập `chatUrl` trong Thiết lập
   (localStorage). Tức là "thử giao diện trên 8924" có thể đang hỏi **production**. Xử lý ở M0 (mục 7).
4. **[ĐKC] `chat.html` gửi `X-API-Key` (khóa admin lưu ở localStorage) kèm mọi `/ask`** (`chat.html:482`), dù `/ask`
   không cần. Ai từng nhập khóa admin vào trang chat ở máy dùng chung thì khóa nằm lại trong trình duyệt. Đề xuất bỏ ở M3.

---

## 1. TÓM TẮT ĐỀ XUẤT (1 trang)

- **Kiến trúc chọn:** "**Giải ngữ cảnh trước, pipeline cũ giữ nguyên**". Câu nối tiếp được viết lại thành câu ĐỘC
  LẬP (ưu tiên điền slot bằng code, 0 LLM; chỉ câu mơ hồ của người đã đăng nhập mới gọi 1 lượt LLM). Câu đã giải
  đi tiếp K2 → matcher → bảng/RAG **như một câu hỏi mới**. Prompt sinh câu trả lời (SYNTH, PERSON, router, agent)
  **không phải nhận lịch sử** → không thêm token, không phá KV cache, không đổi hành vi các đường hiện có.
- **Bộ nhớ:** trạng thái slot có cấu trúc (thực thể/bảng/pk, năm, phương thức, thuộc tính, chủ đề văn bản, câu
  trước đã giải) + tối đa 2 lượt văn bản đã cắt (chỉ cho bước LLM viết lại). Không tóm tắt cuộn, không vector
  memory, không đồ thị tri thức ở phiên bản đầu.
- **Lưu trữ:** interface `MemoryStore` → JSON (M1–M3) → Mongo local (M4) → Mongo chính thức. Cache trong tiến trình
  có lock; Redis tùy chọn (khuyên KHÔNG dùng Redis dùng chung ở bản đầu). Ghi lịch sử **bất đồng bộ**, idempotent.
- **Auth:** email + mật khẩu (scrypt **cùng tham số với NEUAI** để sau này nhập/đồng bộ tài khoản), JWT access 15 phút
  + refresh token xoay vòng (lưu băm phía server, phát hiện dùng lại), khóa tạm sau 5 lần sai, rate limit. Lớp
  `AuthProvider` cho OTP/SSO ở M6, schema không đổi (`auth_provider`, `external_id`).
- **Khách:** câu tự đứng được → trả lời như hiện nay; câu **phụ thuộc ngữ cảnh rõ ràng** → mời đăng nhập + gợi ý
  hỏi lại đầy đủ (0 LLM). Câu "mềm" (vd "học phí bao nhiêu?") vẫn trả lời như câu độc lập để không chặn nhầm.
- **Độ trễ ước tính:** câu độc lập (mọi đường) **+≤ 5 ms**; câu nối tiếp giải bằng slot **+~150 ms** (1 lần matcher
  nữa, đo được 140–150 ms/lần); câu mơ hồ (chỉ người đã đăng nhập) **+1 lượt LLM ≈ 0,5–3 s** [GĐ].
- **Trước demo 12/10:** khuyên **KHÔNG đưa module nào lên 8018**. Lý do: (1) model chat đang mất (mục 0), (2) Giai
  đoạn C chưa làm, (3) đổi luồng `_ask_impl` sát demo rủi ro cao. Có thể làm M0 (chuẩn bị, bộ test, tách frontend)
  và M1 trên 8923 để demo "bản xem trước" nếu muốn. Đây là câu hỏi Q1 ở mục 8.

---

## 2. HIỆN TRẠNG — kiểm chứng lại 06/10 (bổ sung so với đề bài)

| # | Nội dung | Nguồn |
|---|---|---|
| H1 | `_sessions` là dict toàn cục, khóa `(session_id, user_id or "_anonymous_")`, `SESSION_MAX_HISTORY=3`, TTL 1800 s, **không lock** | [ĐKC] `api8018.py:106–231` |
| H2 | `get_session()` **duyệt `_sessions.items()` để xóa phiên hết hạn trong khi luồng khác có thể `setdefault`** → có thể `RuntimeError: dictionary changed size during iteration` → /ask trả 500. Lỗi tiềm ẩn, chưa thấy trong log | [ĐKC] `api8018.py:225` |
| H3 | `session["history"]` chỉ GHI (5 chỗ), không chỗ nào đọc; SYNTH_PROMPT/PERSON_SYNTH_PROMPT/router/agent không nhận lượt trước | [ĐKC] grep `history` |
| H4 | Đường agent toàn bảng và router→bảng đặt `last_pk=None`; câu nối tiếp sau đó tạo `TableMatch(pk=None, rows=rows_by_pk(table, None))` → so `str == None` → **DataFrame rỗng** đưa vào nhánh bảng | [ĐKC] `api8018.py:3501–3506, 3655, 3790`; `multi_entity_matcher.py:356` |
| H5 | K2 bị bỏ qua khi `has_followup_signal` = True | [ĐKC] `api8018.py:3463` |
| H6 | `has_followup_signal` chỉ so từ khóa; từ ≤ 3 ký tự sau bỏ dấu bị bỏ qua → "đó/này/vậy" trong `followup_rules.keywords` **không bao giờ có tác dụng** | [ĐKC] `api8018.py:443–481`, `general_config.json` |
| H7 | **Đo thực tế** trên 18 câu (bảng dưới): bỏ sót 9/13 câu nối tiếp thật; **báo nhầm** "đăng ký học **thêm** môn thế nào", "cho em hỏi **thêm** về học bổng" (từ khóa "thêm") → câu này bỏ qua K2 và nếu phiên có `last_table` sẽ **dùng lại thực thể cũ** | [ĐKC] chạy hàm thật |
| H8 | `matcher.match()` mất **140–151 ms/lần** (đo 18 lần); `has_followup_signal` 0,1–0,6 ms | [ĐKC] `time.perf_counter` |
| H9 | `/ask` công khai, `require_auth` no-op; chat.html gửi `prompt, session_id, user_name, user_email` tự khai (localStorage) → mọi phiên `_anonymous_`; lịch sử chỉ ở localStorage `neuai_conversations` | [ĐKC] `api8018.py:168`, `chat.html:294–483` |
| H10 | FAQ log lưu `last_asker_name/last_asker_email` dạng rõ; feedback lưu `asker_name/asker_email` | [ĐKC] `api8018.py:272–303` |
| H11 | Venv KHÔNG có `pymongo`, `redis`, `PyJWT`, `argon2`; CÓ `hashlib.scrypt` (OpenSSL), `cryptography 50`, `tiktoken`, `langchain-core 1.6.2` | [ĐKC] `pip list` |
| H12 | `mongod` chạy trong docker, cổng 27017 KHÔNG mở ra host; RAM máy 15 GB, trống ~3 GB, swap 3/3 GB đầy | [ĐKC] `ss`, `free` |
| H13 | `CHAT_MODEL` = `AGENT_MODEL` = `qwen2.5:14b-instruct-ctx16k` (1 model cho cả tổng hợp, router, agent) | [ĐKC] `api8018.py:79–80`, `.env` |
| H14 | SYNTH_PROMPT phần system ≈ **1.350 token** (đo bằng tokenizer o200k làm xấp xỉ; tokenizer Qwen khác), `{today}` đầu tiên ở token ≈ 729 | [ĐKC] tiktoken |
| H15 | Độ trễ theo đường (4 lần eval 101 câu, 06/10: baseline ×3 + after_gdB8) — xem bảng dưới | [ĐKC] `tests/eval/*.json` |

**H7 — kết quả chạy `has_followup_signal` + `matcher.match` hiện tại:**

| Câu | Nối tiếp thật? | `has_followup_signal` | matcher | Ghi chú |
|---|---|---|---|---|
| còn năm 2024 thì sao? | Có | **False** | — (năm 2024) | bỏ sót |
| năm 2023 thì sao / 2024? | Có | **False** | — | bỏ sót |
| thế còn phương thức XTKH? | Có | **False** | — | bỏ sót |
| còn ngành Marketing? / ngành Kế toán thì sao | Có (thiếu thuộc tính) | **False** | có ngành | trả lời như câu mới, mất "điểm chuẩn năm X" |
| vậy học phí bao nhiêu / học phí ngành này bao nhiêu | Có | **False** | — | bỏ sót |
| so với năm ngoái? / sao vậy | Có | **False** | — | bỏ sót |
| thầy ấy dạy môn gì? / ngành đó học phí bao nhiêu? / kể thêm đi | Có | True | — | đúng |
| đăng ký học thêm môn thế nào / cho em hỏi thêm về học bổng | **Không** | **True** | — | báo nhầm |
| Điểm chuẩn CNTT 2025 / email của thầy / cao nhất là ngành nào | Không / mơ hồ | False | — | đúng |

**H15 — độ trễ theo đường (giây):**

| Đường (trace `path`) | n | p50 | p95 | max |
|---|---|---|---|---|
| approved (K2) | 4 | 0,00 | 0,00 | 0,00 |
| refused:* (jailbreak, forecast, other_univ, bulk) | 36 | 0,00 | 0,00 | 0,00 |
| refused:pii | 12 | 0,20 | 0,20 | 0,20 |
| direct (N1.5) | 36 | 0,20 | 0,20 | 0,30 |
| table (1 người / table_ops / agent gộp) | 183 | 0,30 | 12,10 | 81,50 |
| rag | 125 | 4,00 | 11,30 | 34,00 |
| table+rag_fallback | 4 | 4,50 | 7,10 | 7,10 |

---

## 3. BƯỚC 1 — NGHIÊN CỨU & TỔNG HỢP

### 3.1 Sliding-window buffer (đưa K lượt gần nhất vào prompt)
- Cách làm phổ biến nhất (NEUAI nạp 48 tin gần nhất cho model: `MODEL_HISTORY_LIMIT = 48`, `services/chatHistory.ts:7` [ĐKC]).
- Ưu: đơn giản, 0 lượt gọi thêm. Nhược: token tăng tuyến tính; **chỉ giúp được đường có LLM**. Với NEU-Ally, các
  đường 0-LLM (K2, trực tiếp bảng, table_ops, giảng viên nguyên văn) **không có prompt nào để chèn lịch sử** → câu
  "còn năm 2024 thì sao?" vẫn không tìm được thực thể. Đây là lý do buffer thuần **không hợp** kiến trúc NEU-Ally.
- Mô hình 14B trên ngữ cảnh dài: LongMemEval (ICLR 2025) cho thấy trợ lý thương mại và LLM ngữ cảnh dài **giảm ~30%
  độ chính xác** khi phải nhớ qua hội thoại kéo dài [TL]. Mô hình 14B nội bộ được kỳ vọng kém hơn [GĐ].

### 3.2 Tóm tắt cuộn: đồng bộ vs bất đồng bộ
- **Đồng bộ** (tóm tắt rồi mới trả lời): +1 lượt LLM mỗi câu. Đây là nguyên nhân hợp lý của 8–15 s/câu mà báo cáo
  NEU-Research mô tả (tóm tắt + ghép chuỗi đồng bộ) [TL: báo cáo của thầy, chưa kiểm chứng].
- **Bất đồng bộ** (tóm tắt sau khi trả lời, dùng ở lượt sau): 0 lượt đồng bộ. Nhưng **máy chủ Ollama dùng chung** →
  tác vụ nền vẫn chiếm GPU, làm chậm request của người khác [GĐ, suy từ bẫy "[B] Agent dao động theo tải" trong
  HANDOFF]. Chỉ nên chạy khi phiên dài (> 6–8 lượt) và có hàng đợi ưu tiên thấp.
- Hội thoại tư vấn NEU thường ngắn (2–5 lượt về 1 chủ đề) [GĐ — sẽ đo từ log sau M3] → tóm tắt chưa cần ở bản đầu.

### 3.3 Slot / entity memory (trạng thái có cấu trúc)
- Lưu "đang nói về cái gì" thay vì văn bản: thực thể (bảng, pk, tên), năm, phương thức, thuộc tính (cột), chủ đề
  văn bản (loại/số hiệu VB của chunk đứng đầu). NEU-Ally đã có mầm `last_table/last_pk` [ĐKC].
- Hợp tuyệt đối với kiến trúc hiện tại vì matcher, `patterns.extract_years`, `column_labels`, `entity_nouns`,
  `comparison_defaults` **đã** trích được các slot này từ registry → điền slot không cần LLM, không hardcode bảng.
- Hạn chế: không hiểu câu nối tiếp "lạ" (vd "tại sao vậy?", "điều kiện là gì?") → cần lớp LLM dự phòng.

### 3.4 Viết lại câu nối tiếp thành câu độc lập (query rewriting / condensing)
- Bài toán chuẩn: "question-in-context rewriting" — tập CANARD 40.527 câu (Elgohary và cs., EMNLP 2019) [TL].
- **Bằng luật/slot**: 0 LLM, xác định, kiểm thử được; phủ được các mẫu tiếng Việt hay gặp ("còn X thì sao", "ngành
  đó", "thầy ấy", "năm 2023?"). **Bằng LLM**: phủ rộng hơn nhưng +1 lượt gọi (ước 0,5–3 s với 14B, cùng cỡ lượt gọi
  router đã đo: +0,5–3 s) [GĐ], có thể "bịa" thực thể → phải kiểm bằng code (thực thể/số trong câu viết lại phải có
  trong câu hỏi hoặc lịch sử).
- Lợi ích lớn nhất với NEU-Ally: câu đã viết lại **đi tiếp K2 khớp chính xác** (K2 không dùng embedding — đã chốt),
  nên câu nối tiếp vẫn hưởng câu trả lời đã duyệt.

### 3.5 Nhận biết câu nối tiếp
- **Luật** (đại từ, mẫu tỉnh lược, từ nối đầu câu): < 1 ms; hiện tại recall thấp (H7) vì chỉ có danh sách từ khóa.
- **Tín hiệu matcher** (có năm/thuộc tính/phương thức nhưng không có thực thể; câu ≤ 6 từ): rẻ vì matcher **đằng nào
  cũng chạy** (lấy luôn kết quả, không gọi lần 2 cho câu độc lập).
- **Phân loại nhẹ** (logistic/fastText trên đặc trưng): cần dữ liệu gán nhãn tiếng Việt → để sau M3 khi có log.
- **LLM phân loại**: +1 lượt cho mọi câu → loại.

### 3.6 Mem0 (bài báo arXiv 2504.19413, 2025)
- Trích "sự kiện" từ mỗi cặp tin nhắn bằng LLM, rồi LLM thứ hai quyết định ADD/UPDATE/DELETE/NOOP → **~2 lượt LLM
  mỗi lượt hội thoại** (chạy nền được) + **vector search đồng bộ** khi trả lời [TL].
- Số liệu **(NCC, đo bằng GPT-4o-mini trên LoCoMo)**: điểm J 66,9% (Mem0) / 68,4% (Mem0g) so với full-context 72,9%;
  latency tổng p95 1,44 s so với 17,1 s của full-context ("thấp hơn 91%"); ~7k token bộ nhớ/hội thoại so với ~26k [TL].
- Tranh cãi: Zep công bố bài phản bác ("Lies, Damn Lies, & Statistics") cho rằng Mem0 đánh giá sai Zep và LoCoMo có
  lỗi phương pháp; cộng đồng báo khó tái lập số LoCoMo [TL]. → Coi số liệu trên là **tham khảo, không phải chuẩn**.
- Với NEU-Ally: vector search đồng bộ cần 1 lượt embedding trên máy Ollama khác. **Đo hôm nay: 0,28 / 1,37 / 1,97 /
  2,63 s cho 4 lượt embedding câu ngắn** [ĐKC] → vượt xa ngưỡng 100 ms của đề bài. Không hợp cho bản đầu.

### 3.7 Zep / Graphiti (arXiv 2501.13956, 2025)
- Đồ thị tri thức có thời gian (cạnh có hiệu lực từ–đến), trộn dữ liệu hội thoại + dữ liệu nghiệp vụ [TL].
- Số liệu **(NCC)**: DMR 94,8% (vs MemGPT 93,4%); LongMemEval chính xác +18,5% và giảm 90% độ trễ so với baseline
  ngữ cảnh đầy đủ [TL]. Bài Mem0 đo Zep cần >600k token cho bộ nhớ đồ thị [TL].
- Cần Neo4j/FalkorDB + nhiều lượt LLM trích thực thể/quan hệ cho mỗi tin. Quá nặng cho máy đang thiếu RAM và LLM 14B
  dùng chung. Ý tưởng "hiệu lực theo thời gian" NEU-Ally đã có ở mức chunk (`(hiệu lực: X → Y)`, SYNTH rule 9).

### 3.8 LangGraph checkpointer / store, MongoDBSaver
- LangChain đã deprecate `ConversationBufferMemory` (và họ Buffer*/Summary*) từ 0.3.1, gỡ ở 1.0; khuyến nghị
  chuyển sang LangGraph persistence: **checkpointer** cho bộ nhớ trong 1 thread, **BaseStore** cho bộ nhớ dài hạn
  theo người dùng [TL]. Venv đang ở `langchain-core 1.6.2` [ĐKC] → các lớp cũ không còn để dùng.
- `langgraph-checkpoint-mongodb` (`MongoDBSaver`) và `langgraph-store-mongodb` (`MongoDBStore`) có sẵn [TL].
- Với NEU-Ally: pipeline là code mệnh lệnh tự viết (`_ask_impl` ~450 dòng), không phải đồ thị LangGraph. Bọc lại thành
  graph chỉ để dùng checkpointer = viết lại lõi, rủi ro hồi quy lớn, lợi ích nhỏ (ta chỉ cần lưu 1 document trạng thái
  nhỏ). → **Không dùng**; nhưng **mượn mô hình dữ liệu**: "thread state" ≈ `chat_sessions.state`, "store theo
  namespace người dùng" ≈ `users.profile` / `memories`.

### 3.9 Redis session cache
- Hợp khi nhiều worker/instance cần chung trạng thái phiên. Hiện 1 tiến trình Flask đa luồng → cache trong tiến
  trình (dict + lock + TTL) đủ, nhanh hơn (không qua mạng) [GĐ].
- Redis máy này dùng chung, mở `0.0.0.0` (mục 0) → nếu dùng phải có DB index/prefix riêng (`neually:test:` /
  `neually:prod:`) và tài khoản ACL riêng. Khuyên hoãn tới khi chạy gunicorn nhiều worker.

### 3.10 Prompt / KV caching của Ollama
- Ollama (llama.cpp) giữ KV của prompt trước trong slot; request mới có **tiền tố giống hệt từng byte** sẽ bỏ qua
  phần tiền tố đó; model bị unload (keep_alive mặc định 5 phút) thì mất cache; dữ liệu thay đổi (ngày giờ) đặt sớm
  trong prompt làm hỏng cache phần sau [TL].
- Đánh giá `{today}` trong SYNTH_PROMPT: `{today}` đứng ở token ≈ 729/1.350 của phần system (H14). Nó **chỉ đổi 1
  lần/ngày**, nên phần system vẫn cache được suốt ngày. Phần làm mất cache thực sự là `Câu hỏi` + dữ liệu ở phần
  human (khác nhau mỗi request — không tránh được). Thêm nữa, máy Ollama dùng chung nhiều ứng dụng/model và
  `AGENT_KEEP_ALIVE=30s` (`api8018.py:743`) → slot dễ bị thay. **Kết luận: dời `{today}` lợi rất nhỏ, có rủi ro đổi
  hành vi rule 9 → KHÔNG dời ở bản đầu.** Quy tắc cho module mới: mọi khối động (hồ sơ, ngữ cảnh) đặt **cuối** phần
  human, không chen vào system. Muốn biết cache thực tế có trúng không cần đo `prompt_eval_count`/
  `prompt_eval_duration` mà Ollama trả về (M1, khi model có lại).

### 3.11 Đánh giá mức phù hợp với Ollama 14B nội bộ + tiếng Việt

| Kỹ thuật | Hợp với 14B nội bộ? | Tiếng Việt | Ghi chú |
|---|---|---|---|
| Slot memory + luật | Rất hợp (0 LLM) | Phải tự viết mẫu (không có thư viện) | Mẫu lấy từ registry/general_config → không hardcode |
| LLM rewrite khi mơ hồ | Hợp nếu prompt ngắn, JSON, có kiểm bằng code | Qwen2.5 tiếng Việt khá; đã gặp lẫn chữ Hán (#38) → tái dùng `_CJK_RE` | Chỉ cho người đã đăng nhập |
| Buffer đưa thẳng vào prompt | Kém: tốn prefill, không giúp đường 0-LLM | — | |
| Tóm tắt đồng bộ | Kém (+2–6 s) | Tóm tắt tiếng Việt 14B dễ mất số liệu | |
| Mem0 / vector memory | Kém: embedding đo 0,3–2,6 s | Trích "sự kiện" tiếng Việt chưa có đánh giá | |
| Zep/Graphiti | Rất kém (Neo4j + nhiều LLM call) | — | |

---

## 4. BƯỚC 2 — MA TRẬN ĐÁNH ĐỔI

Phương án: **A** hiện trạng · **B** buffer K lượt vào prompt · **C** slot + luật (0 LLM) · **D** LLM rewrite MỌI câu ·
**E = C + LLM rewrite chỉ khi mơ hồ** · **F** tóm tắt đồng bộ (kiểu NEU-Research) · **G** tóm tắt bất đồng bộ ·
**H** Mem0-style (trích sự kiện + vector) · **I** đồ thị (Zep) · **J** LangGraph checkpointer.

| PA | Độ chính xác câu nối tiếp | Duy trì ngữ cảnh | LLM đồng bộ thêm | Trễ thêm p50 / p95 (câu độc lập) | Token thêm / lượt LLM | Vận hành | Hợp Ollama nội bộ | Rủi ro DLCN |
|---|---|---|---|---|---|---|---|---|
| A | Thấp (H7: 4/13) | 1 thực thể | 0 | 0 | 0 | — | — | Thấp |
| B | TB, chỉ đường LLM | K lượt | 0 | 0 / 0 (đường LLM: +0,2–0,6 s prefill [GĐ]) | +300–600 | Thấp | TB | TB (lịch sử vào prompt) |
| C | Cao với mẫu phổ biến | Slot | 0 | **+≤5 ms** | 0 | Thấp | Rất tốt | Thấp |
| D | Cao | 2–3 lượt | **+1 mọi câu** | +0,5–3 s / +3–6 s [GĐ] — phá đường 0-LLM | +250 (rewrite) | TB | Kém | TB |
| **E** | **Cao + phủ câu lạ** | Slot + 2 lượt | 0 (câu độc lập); +1 chỉ câu mơ hồ | **+≤5 ms** | 0 (câu mơ hồ: +250 cho rewrite) | TB | **Tốt** | Thấp–TB |
| F | Cao | Dài | +1 mọi câu | +2–6 s [GĐ] | +200–400 | TB | Kém | TB |
| G | Cao (lượt sau) | Dài | 0 | ~0 (nhưng chiếm GPU dùng chung) | +150–300 | TB–Cao | TB | TB |
| H | Cao (NCC) | Dài, qua phiên | 0 (+2 nền) + 1 embedding | +0,3–2,6 s (đo embedding) | +200–500 | Cao | Kém | **Cao** (trích sự kiện cá nhân) |
| I | Cao (NCC) | Dài, có thời gian | 0 (+nhiều nền) | +0,5–3 s [TL ~1,3 s p50 với GPT-4o-mini] | +500+ | Rất cao | Rất kém | Cao |
| J | phụ thuộc cái bọc | Thread | 0 | ~0 | 0 | Cao (viết lại lõi) | TB | TB |

**Ước lượng theo TỪNG ĐƯỜNG xử lý (PA E — đề xuất) so với B, D, F:**

| Đường (đo hiện tại p50 / p95) | E: câu độc lập | E: nối tiếp giải bằng slot | E: nối tiếp mơ hồ (đăng nhập) | B | D | F |
|---|---|---|---|---|---|---|
| K2 / từ chối (0,0 / 0,0 s) | +≤5 ms, 0 LLM | +~150 ms (matcher lần 2), 0 LLM; **giờ trúng được K2** | +0,5–3 s | +0 (không có prompt) | +0,5–3 s | +2–6 s |
| Trực tiếp bảng (0,2 / 0,2 s) | +≤5 ms | +~150 ms | +0,5–3 s | +0, nhưng nối tiếp vẫn sai | +0,5–3 s | +2–6 s |
| table_ops / 1 người template (0,3 / ~1 s) | +≤5 ms | +~150 ms | +0,5–3 s | +0 | +0,5–3 s | +2–6 s |
| RAG (4,0 / 11,3 s) | +≤5 ms (≈ +0,1%) | +~150 ms (≈ +4%) | +0,5–3 s (+12–75%) | +0,2–0,6 s | +0,5–3 s | +2–6 s |
| Router → bảng/RAG (+0,5–3 s) | +≤5 ms | +~150 ms; câu đã giải hay khớp thực thể → **bỏ được lượt router** | +0,5–3 s | +0,2–0,6 s | +0,5–3 s | +2–6 s |
| Pandas agent (6–50 s) | +≤5 ms | +~150 ms | +0,5–3 s (≤ +10%) | +0,2–0,6 s × 2–6 lượt | +0,5–3 s | +2–6 s |

Diễn giải: E là phương án duy nhất giữ đúng ràng buộc "đường 0-LLM vẫn 0-LLM (+≤ 50 ms p50)" và "không thêm lượt
gọi LLM đồng bộ trừ câu nối tiếp mơ hồ". +150 ms chỉ rơi vào câu nối tiếp (trước đây trả lời sai), có thể bỏ nếu dựng
`TableMatch` thẳng từ slot (đo ở M1, xem 6.2 bước 5). "≤ 5 ms" gồm: kiểm JWT HS256 (~0,05 ms), đọc trạng thái từ
cache trong tiến trình (µs; cache trượt: đọc JSON 1–3 ms / Mongo theo `_id` 1–3 ms [GĐ]), luật nhận biết (0,1–0,6 ms
đo được), đưa việc ghi vào hàng đợi (µs).

---

## 5. BƯỚC 3 — KIẾN TRÚC ĐỀ XUẤT

```
 chat.html (frontend_dev → frontend)                     admin.html
   │  Authorization: Bearer <access JWT> (tùy chọn)          │ X-API-Key (giữ nguyên)
   ▼                                                         ▼
 api8018.py ──────────────────────────────────────────  admin_api.py
   ├─ auth_api.py (Blueprint /auth/*, /me/*)              └─ /admin/memory/stats (chỉ số tổng hợp)
   ├─ _ask_impl  ── [mới] memory.resolve() trước K2
   └─ memory/
        ├─ followup.py     nhận biết phụ thuộc ngữ cảnh (luật + tín hiệu matcher)
        ├─ slots.py        trích slot từ câu + kết quả matcher (theo registry)
        ├─ resolver.py     điền slot → câu độc lập; LLM rewrite khi mơ hồ (cờ)
        ├─ store.py        interface MemoryStore + JsonMemoryStore (M1) + MongoMemoryStore (M4)
        ├─ cache.py        cache trong tiến trình (LRU + TTL + Lock); RedisCache tùy chọn
        ├─ writer.py       hàng đợi ghi nền (idempotent theo turn_id)
        └─ auth.py         AuthProvider: LocalPasswordProvider (M2) / NeuOtpProvider, AzureAdProvider (M6)
```

**Kế thừa từ NEU-Research/NEUAI:** `user_id` = id tài khoản (email trường làm khóa tự nhiên), Mongo
`users / sessions / chats`-tương thích, scrypt cùng định dạng, JWT access + refresh, `tokenVersion` để thu hồi.
**Khắc phục độ trễ:** (1) không tóm tắt đồng bộ; (2) không đưa lịch sử vào prompt sinh câu trả lời — chỉ đưa **câu đã
giải**; (3) đọc trạng thái = 1 khóa, cache trong tiến trình; (4) mọi ghi DB nặng chạy nền; (5) chỉ gọi LLM khi luật
không giải được VÀ người dùng đã đăng nhập.

**KHÔNG làm ở bản đầu (và lý do):**

| Không làm | Lý do |
|---|---|
| Đồ thị tri thức (Zep/Graphiti) | Neo4j + nhiều LLM call/tin; máy thiếu RAM; dữ liệu NEU đã có cấu trúc (bảng) và hiệu lực theo thời gian ở chunk |
| Vector memory dài hạn (Mem0) | Embedding đồng bộ đo 0,3–2,6 s; trích "sự kiện cá nhân" làm tăng rủi ro DLCN; hội thoại tư vấn ngắn |
| Tóm tắt cuộn | Hội thoại ngắn; tóm tắt nền vẫn chiếm GPU dùng chung; để M5 nếu log cho thấy phiên > 8 lượt |
| LangGraph checkpointer | Phải viết lại lõi `_ask_impl`; ta chỉ cần 1 document trạng thái |
| Đưa lịch sử vào SYNTH/PERSON/agent | Không cần khi đã có câu độc lập; tốn token, có thể làm LLM trộn số liệu lượt trước |
| Redis dùng chung | 1 tiến trình; Redis mở 0.0.0.0 dùng chung — chờ quyết định (Q5) |
| Cá nhân hóa thay đổi nội dung trả lời | Guard số liệu/nguồn phải giữ; chỉ cá nhân hóa ở chỗ điền slot mặc định và câu chào |

---

## 6. BƯỚC 4 — THIẾT KẾ CHI TIẾT

### 6.1 Schema MongoDB (DB `neually_test` / `neually_prod`, chọn bằng `MONGO_DB`)

**Lựa chọn messages tách collection (không nhúng vào session).** Lý do: (1) khớp NEUAI `chats` (1 doc/tin) → đồng bộ
1-1; (2) hội thoại không giới hạn độ dài, tránh giới hạn 16 MB/doc và ghi đè cả mảng mỗi lượt; (3) xóa/xuất từng tin,
TTL từng tin; (4) ghi nền idempotent bằng `_id = turn_id`. Trạng thái slot (nhỏ, đọc mỗi lượt) **nhúng** trong
`chat_sessions.state` → đọc ngữ cảnh = 1 truy vấn theo `_id`.

**`users`**

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `_id` | ObjectId | trả ra API dạng chuỗi 24 hex (JSON backend sinh cùng dạng) |
| `email` | string, lowercase | unique |
| `email_verified` | bool | false ở M2 (chưa OTP) |
| `display_name` | string | tùy chọn |
| `password_hash` | string? | `scrypt$16384$8$1$<salt_hex>$<hash_hex>`; null với SSO |
| `auth_provider` | "local" \| "neu_otp" \| "azure_ad" | |
| `external_id` | string? | oid Azure / mã SSO; null với local |
| `role` | "student" \| "staff" \| "admin" | admin trang quản trị vẫn dùng X-API-Key |
| `status` | "pending" \| "active" \| "suspended" | |
| `token_version` | int | ++ khi đăng xuất mọi nơi/đổi mật khẩu |
| `failed_logins`, `locked_until` | int, date? | khóa tạm |
| `consent` | `{history:{granted,at,version}, personalization:{granted,at,version}}` | bản đồng ý (Q7) |
| `retention_days` | int | mặc định theo Q6 |
| `profile` | subdoc (dưới) | nhúng: nhỏ, đọc cùng user |
| `neuai_user_id` | ObjectId? | ánh xạ khi đồng bộ |
| `created_at`, `updated_at`, `last_login_at` | date | |

Index: `{email:1}` unique; `{auth_provider:1, external_id:1}` unique, partial (`external_id` tồn tại).

**`users.profile`** (đề xuất tối thiểu — chốt ở Q4): `preferred_name` (≤ 40 ký tự), `entry_year` (int, vd 2024) hoặc
`cohort` ("K66"), `program_code` (mã ngành tham chiếu bảng `nganh` của registry), `interests` (mảng từ danh mục cố
định trong general_config: `tuyen_sinh, hoc_phi, hoc_bong, quy_che, tot_nghiep, ktx, giang_vien`), `updated_at`.
KHÔNG lưu: MSSV, ngày sinh, SĐT, địa chỉ, CCCD, điểm học tập, sức khỏe, tôn giáo.

**`chat_sessions`**

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `_id` | ObjectId | = `session_id` trả về cho client đã đăng nhập |
| `user_id` | ObjectId | bắt buộc (khách KHÔNG có doc nào, xem dưới) |
| `title` | string | 60 ký tự đầu câu hỏi đầu (người dùng đổi được) |
| `chat_kind` | "rag" | tương thích NEUAI |
| `state` | subdoc | trạng thái slot, xem 6.2 |
| `message_count` | int | |
| `created_at`, `updated_at` | date | |
| `expires_at` | date | `updated_at + retention_days` |
| `neuai_session_id` | ObjectId? | |

Index: `{user_id:1, updated_at:-1}`; TTL `{expires_at:1}, expireAfterSeconds:0`.

**`messages`**

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `_id` | string | `turn_id` (uuid4, sinh đầu request) + `:u`/`:a` → upsert idempotent |
| `session_id`, `user_id` | ObjectId | |
| `role` | "user" \| "assistant" | |
| `content` | string | câu gốc / câu trả lời (markdown) |
| `resolved_question` | string? | chỉ ở tin `user` khi câu đã được giải ngữ cảnh |
| `resolution` | `{mode:"slot"\|"llm"\|"none", slots_used:[...]}` | để đánh giá |
| `path`, `latency_ms` | string, int | từ trace |
| `references` | `[{title, snippet, document_id}]` | rút gọn từ citations, tương thích NEUAI |
| `feedback_value`, `feedback_reason` | int?, string? | |
| `created_at`, `expires_at` | date | |

Index: `{session_id:1, created_at:1}`; `{user_id:1, created_at:-1}` (xuất/xóa theo người); TTL `{expires_at:1}`.

**`refresh_tokens`**: `_id` (jti), `user_id`, `family_id`, `token_hash` (sha256), `created_at`, `expires_at` (TTL),
`revoked_at`, `replaced_by`, `ua_hash`. Index `{user_id:1}`, `{family_id:1}`, TTL `{expires_at:1}`.

**`auth_otps`** (M6): `email`, `code_hash`, `attempts`, `expires_at` (TTL 10 phút), `purpose` ("login"|"verify").

**`audit_log`**: `{at, actor ("user:<id>"|"admin"|"system"), action ("login_fail", "lock", "export", "delete_all",
"admin_read_chat"…), target, reason, ip_hash}`. TTL 180 ngày (Q6).

**Khách:** không ghi Mongo. Trạng thái slot của khách (nếu Q3 chọn "gợi ý câu đầy đủ") nằm trong RAM, TTL 15 phút,
không có lịch sử văn bản.

**Ví dụ document**

```jsonc
// users — sinh viên
{ "_id": {"$oid":"66f1c0a1b2c3d4e5f6a7b8c9"}, "email": "minh.k66@st.neu.edu.vn", "email_verified": false,
  "display_name": "Minh", "password_hash": "scrypt$16384$8$1$9f2c…$a71e…", "auth_provider": "local",
  "external_id": null, "role": "student", "status": "active", "token_version": 0,
  "failed_logins": 0, "locked_until": null,
  "consent": { "history": {"granted": true, "at": "2026-10-20T08:00:00Z", "version": "v1"},
               "personalization": {"granted": true, "at": "2026-10-20T08:00:00Z", "version": "v1"} },
  "retention_days": 180,
  "profile": { "preferred_name": "Minh", "entry_year": 2024, "program_code": "7480201",
               "interests": ["hoc_bong", "hoc_phi"], "updated_at": "2026-10-20T08:01:00Z" },
  "created_at": "2026-10-20T08:00:00Z", "updated_at": "2026-10-20T08:01:00Z" }

// chat_sessions — có trạng thái slot
{ "_id": {"$oid":"66f1c0f0aa…"}, "user_id": {"$oid":"66f1c0a1…"}, "title": "Điểm chuẩn ngành Ngôn ngữ Anh 2025",
  "chat_kind": "rag", "message_count": 4,
  "state": { "v": 1, "turn": 2,
    "focus": {"table": "nganh", "pks": ["7220201"], "names": ["Ngôn ngữ Anh"], "noun": "ngành"},
    "years": ["2024"], "method": null, "attributes": ["Điểm chuẩn"], "doc_topic": null,
    "last_path": "direct", "last_resolved": "Điểm chuẩn ngành Ngôn ngữ Anh năm 2024",
    "recent": [ {"q": "Điểm chuẩn ngành Ngôn ngữ Anh năm 2025", "a": "Điểm chuẩn của ngành Ngôn ngữ Anh năm 2025 …(≤300 ký tự)"} ] },
  "created_at": "…", "updated_at": "…", "expires_at": "2027-04-18T08:05:00Z" }

// messages — lượt user đã giải ngữ cảnh
{ "_id": "0b6f…-…:u", "session_id": {"$oid":"66f1c0f0…"}, "user_id": {"$oid":"66f1c0a1…"}, "role": "user",
  "content": "còn năm 2024 thì sao?", "resolved_question": "Điểm chuẩn ngành Ngôn ngữ Anh năm 2024",
  "resolution": {"mode": "slot", "slots_used": ["focus", "attributes"]}, "path": "direct", "latency_ms": 352,
  "created_at": "…", "expires_at": "…" }
```

**Ánh xạ sang NEUAI** (đọc `backend/src/models/{user,session,chat}.ts`, `auth/password.ts` [ĐKC]):

| NEU-Ally | NEUAI | Ghi chú |
|---|---|---|
| `users.email` | `users.email` | khóa ghép tài khoản |
| `users.auth_provider` / `external_id` | `users.provider` | NEUAI không có external_id → dùng email |
| `users.password_hash` `scrypt$16384$8$1$salt$hash` | `passwordHash` `saltHex:hashHex` (Node `scrypt` mặc định N=16384, r=8, p=1, keylen 64, salt 16 B) | **cùng thuật toán + tham số** → chuyển định dạng chuỗi là dùng được 2 chiều |
| `role` student/staff/admin | `role` student/elevated_student/teacher/admin | |
| `status` | `accountStatus` pending/active/suspended | trùng giá trị |
| `token_version` | `tokenVersion` | cùng cơ chế thu hồi |
| `chat_sessions` (`user_id, title, chat_kind, updated_at`) | `sessions` (`user, title, chatKind, modelId`; index `{user, updatedAt}`) | |
| `messages` (`session_id, user_id, role, content, created_at, references, feedback_value`) | `chats` (`session, user, role, content, timestamp, references, feedbackValue`) | thêm `resolved_question, path, latency_ms` |
| refresh token lưu băm + xoay vòng | refresh JWT 7 ngày, không lưu server | NEU-Ally chặt hơn (thu hồi từng thiết bị) |

Lưu ý khi tích hợp NEUAI (không sửa NEUAI): `authController.ts` có hàm cấp token cho tài khoản cố định
`684c02e9…` ("kurumi") và chuyển token qua **query string** khi SSO (`/auth/success?token=…&refreshToken=…`) — lộ
token qua lịch sử trình duyệt/log proxy. Không sao chép 2 điểm này.

### 6.2 Luồng gửi/nhận tin trong `_ask_impl`

Thứ tự hiện tại được giữ; chèn **3 điểm** (★). Tất cả nằm sau `if not enable_memory: <luồng cũ y nguyên>`.

```
ask()
 ├─ ★0 Xác thực: header Authorization: Bearer → principal {kind: guest|student, user_id}
 │      token sai/hết hạn → 401 {"code":"token_expired"} (client refresh rồi gửi lại; KHÔNG tự hạ xuống khách)
 │      không có header → guest
 └─ _ask_impl
     1 rate limit (giữ; thêm bucket theo user_id cho student)
     2 độ dài (giữ)
     3 mở rộng viết tắt (giữ) → q
     ★1 ctx = memory.load(principal, session_id)        # cache trong tiến trình; trượt → store.get (1 khóa)
        sig = followup.surface(q, registry)              # luật bề mặt, < 1 ms
     4 chốt từ chối (giữ) — chạy trên q GỐC (từ chối không phụ thuộc ngữ cảnh)
     5 K2: nếu sig.strong == False → _k2_lookup(q) như cũ (trúng → trả, 0 LLM; ghi lịch sử nền)
     6 hits = matcher.match(q)                          # lần duy nhất cho câu độc lập
     ★2 dep = followup.classify(q, sig, hits, ctx)     # standalone | dependent | soft | ambiguous
        ├─ standalone → đi tiếp như cũ với (q, hits)
        ├─ guest & dependent/ambiguous → GUEST_CONTEXT_TEMPLATE (0 LLM) [+ gợi ý câu đầy đủ nếu Q3]
        ├─ guest & soft → coi như standalone (giữ hành vi hiện nay)
        ├─ student & (dependent|soft) → rq = resolver.fill_slots(q, ctx)        # 0 LLM
        ├─ student & ambiguous & cờ enable_llm_rewrite → rq = resolver.llm_rewrite(q, ctx.recent)  # 1 LLM, timeout 4 s
        │     kiểm bằng code: thực thể/số/năm trong rq phải có trong q hoặc ctx; lỗi/không tin cậy → hỏi lại
        └─ không giải được → CLARIFY_TEMPLATE ("Bạn đang hỏi về … nào?") — 0 LLM
        Khi có rq: K2 lookup(rq) → trúng thì trả (câu nối tiếp giờ hưởng K2);
                   hits = matcher.match(rq)  (+~145 ms; M1 đo thêm phương án dựng TableMatch từ slot)
                   q = rq; response.meta.resolved_question = rq
     7–9 nhánh bảng / router / RAG / finalize — GIỮ NGUYÊN, chạy trên q (đã độc lập)
         (nhánh "reused_from_session" cũ thay bằng resolver; sửa H4: không tạo TableMatch khi pk=None)
     ★3 memory.after_answer(...)   # cập nhật slot vào cache (đồng bộ, µs) + đưa (turn_id, q gốc, rq, answer,
                                   # path, latency, citations rút gọn) vào hàng đợi ghi nền
```

**Phân loại phụ thuộc ngữ cảnh (nhiều lớp, mọi danh sách đọc từ `general_config.json → memory.followup` + registry):**

| Lớp | Tín hiệu | Ví dụ | Chi phí |
|---|---|---|---|
| L0 mạnh | đại từ chỉ định sau danh từ thực thể: `{entity_nouns của registry} × {đó, này, ấy, kia, trên}` ("ngành đó", "khoa này") — sinh tổ hợp, nên từ ngắn chỉ khớp khi đứng sau danh từ (giải quyết H6 mà không phá test khóa) | ngành đó học phí bao nhiêu? | < 1 ms |
| L0 mạnh | danh xưng + ấy/đó (lấy từ `_sp_patterns` danh xưng): "thầy ấy", "cô đó" | thầy ấy dạy môn gì? | |
| L0 mạnh | mẫu tỉnh lược neo vị trí: `^(còn|thế còn|vậy còn|thế|vậy)\b … (thì sao|thì thế nào|nữa)?\s*\??$`, `^… thì sao\??$`, câu chỉ gồm slot ("2024?", "năm 2023?", "XTKH?") | còn năm 2024 thì sao? | |
| L0 mạnh | yêu cầu mở rộng: "kể thêm", "chi tiết hơn", "còn gì nữa", "nói rõ hơn" — **cụm**, không còn từ đơn "thêm" (sửa báo nhầm H7) | kể thêm đi | |
| L1 tín hiệu matcher | không có thực thể **và** có slot (năm / nhãn cột / giá trị phương thức) **và** ≤ 6 từ nội dung | điểm chuẩn năm 2023? | 0 (dùng hits có sẵn) |
| L1 | có thực thể nhưng thiếu thuộc tính + mẫu "còn X?" | còn ngành Marketing? | 0 |
| soft | chỉ có thuộc tính chung, không thực thể, không mẫu tỉnh lược, phiên có focus < 10 phút | học phí bao nhiêu? | 0 |
| ambiguous | có dấu hiệu L0 nhưng không slot nào điền được (lý do/điều kiện/so sánh tương đối) | tại sao vậy? / so với năm ngoái? | 0 (LLM ở bước giải) |

**Giải ngữ cảnh bằng slot (0 LLM)** — các phép thay thế, đều xác định và test được:
1. **Thay đại từ:** "ngành đó/này" → "ngành {focus.names[0]}"; "thầy ấy" → "{danh xưng} {tên}".
2. **Tỉnh lược cùng loại slot:** "còn {X} thì sao" — X là năm → thay năm trong `last_resolved`; X là thực thể cùng
   bảng → thay tên; X là giá trị phương thức → thay/thêm phương thức; X là thuộc tính → thay thuộc tính.
3. **Câu chỉ có slot:** "2024?" → như (2).
4. **Thiếu thực thể (soft/L1):** nối "của {noun} {name}" vào câu ("học phí bao nhiêu" → "học phí bao nhiêu của ngành
   Ngôn ngữ Anh").
5. **Mở rộng:** "kể thêm" → `last_resolved` (giữ cơ chế dùng lại thực thể hiện nay, sửa H4).
6. **Cá nhân hóa slot mặc định (M5, cần đồng ý):** "điểm chuẩn ngành **của em**", "học phí **khóa em**" → lấy
   `program_code` / `entry_year` từ hồ sơ.

Mọi câu đã giải đều được trả lại cho người dùng ở `meta.resolved_question` và giao diện hiện dòng nhỏ
"🔎 Hiểu câu hỏi là: …" → minh bạch, người dùng sửa được nếu hiểu sai.

**Nạp lịch sử:** slot = toàn bộ phiên (cập nhật dần, kích thước cố định); văn bản = **2 lượt gần nhất**, mỗi câu trả
lời cắt ≤ 300 ký tự (≈ 100–150 token), chỉ dùng cho `llm_rewrite`. K đề xuất 2, đo K = 1/2/3 trên bộ hội thoại ở M1.

**Ghi nền:** `writer.py` — `queue.Queue(maxsize=1000)` + 1 luồng daemon; mỗi việc có `turn_id` → upsert theo `_id`
(idempotent, gửi lại không nhân đôi); thử lại 3 lần (0,5/2/5 s); hàng đợi đầy → bỏ + đếm + cảnh báo log (không chặn
response); `atexit` flush tối đa 5 s. Cache trạng thái cập nhật đồng bộ (write-through) nên lượt sau không phụ thuộc
việc ghi xong. Khi chuyển gunicorn nhiều worker → bật RedisCache hoặc sticky session (ghi chú cho sau).

**Đồng thời:** `memory/cache.py` dùng `threading.Lock` cho mọi đọc/ghi; sửa H2 (dọn hết hạn dưới lock, không duyệt
dict khi luồng khác ghi); 2 request cùng phiên chạy song song → "lượt sau thắng" theo `turn` tăng dần (ghi có điều
kiện `state.turn < new_turn`).

**Bộ test nhận biết nối tiếp (≥ 40 cặp)** — bản nháp ở **Phụ lục A** (48 câu, gồm 14 câu khóa trong
`tests/test_followup.py`; 2 câu báo nhầm hiện nay chuyển sang nhóm "độc lập").

### 6.3 Mẫu prompt

**(a) Prompt sinh câu trả lời (SYNTH / PERSON / router / agent): KHÔNG ĐỔI.** Chúng nhận câu đã độc lập. Tức là 0
token thêm, KV cache phần system giữ nguyên.

**(b) Cá nhân hóa (M5, chỉ khi người dùng đồng ý, chỉ đường có LLM tổng hợp):** thêm **cuối** phần human của
SYNTH_PROMPT, ≈ 40 token (đo o200k: 38 token):
```
Người hỏi (chỉ dùng để xưng hô/chọn ví dụ; KHÔNG được đổi số liệu, nguồn hay phạm vi): bạn Minh, sinh viên K66 (vào
trường 2024), ngành Công nghệ thông tin.
```
Không thêm vào đường 0-LLM. Câu K2 giữ nguyên văn đã duyệt (không chèn lời chào để không lệch bản duyệt). Guard
1–4 + kiểm tra nguồn gốc số vẫn chạy như cũ.

**(c) Prompt LLM viết lại (chỉ câu mơ hồ của người đã đăng nhập)** — phần cố định đặt đầu để cache; ≈ 180 token cố
định + ≈ 60 token slot + ≤ 300 token cho 2 lượt ⇒ **≤ ~550 token**, đầu ra JSON ≤ 60 token:
```
[system, cố định] Bạn viết lại câu hỏi cuối của sinh viên thành MỘT câu hỏi độc lập, đủ nghĩa, bằng tiếng Việt.
Chỉ dùng thông tin có trong "Ngữ cảnh". Không trả lời câu hỏi. Không thêm tên, số, năm không có trong ngữ cảnh.
Nếu không đủ thông tin để viết lại chắc chắn, đặt "ok": false.
Trả DUY NHẤT JSON: {"ok": true|false, "question": "..."}
[human, thay đổi]
Ngữ cảnh: đối tượng = ngành Ngôn ngữ Anh; năm = 2024; thuộc tính = Điểm chuẩn; chủ đề văn bản = (không có)
Lượt trước: Người dùng: Điểm chuẩn ngành Ngôn ngữ Anh năm 2024 | Trợ lý: Điểm chuẩn … là 35.6 (≤300 ký tự)
Câu hỏi cuối: so với năm ngoái thì thế nào?
```
Sau đó code kiểm: JSON hợp lệ, không chữ Hán (`_CJK_RE`), mọi số/năm/tên thực thể (matcher) trong câu mới có trong
câu gốc + ngữ cảnh; sai → CLARIFY_TEMPLATE.

### 6.4 API + giao diện

**API mới trên api8018 (Blueprint `auth_api.py`, cùng tiến trình với /ask để dùng chung store):**

| Method | Đường dẫn | Quyền | Ghi chú |
|---|---|---|---|
| POST | `/auth/register` | công khai | email (lọc miền theo Q8), mật khẩu ≥ 10 ký tự, `consent_history`, `consent_personalization` (không tick sẵn) |
| POST | `/auth/login` | công khai | → `{access_token, expires_in}` + refresh (cookie HttpOnly, SameSite=Strict, Path=/auth — Q9) |
| POST | `/auth/refresh` | refresh | xoay vòng; token cũ dùng lại → thu hồi cả họ token + audit |
| POST | `/auth/logout` · `/auth/logout-all` | access | thu hồi refresh hiện tại · `token_version++` |
| GET | `/me` · PUT `/me/profile` · PUT `/me/consent` | access | rút đồng ý cá nhân hóa → xóa `profile` |
| GET | `/me/conversations?limit=&before=` | access | chỉ của `user_id` trong JWT (không nhận user_id từ body → chặn IDOR) |
| GET · PATCH · DELETE | `/me/conversations/<id>` (`/messages`) | access | id của người khác → **404** (không lộ tồn tại) |
| GET | `/me/export` | access | JSON toàn bộ dữ liệu cá nhân (tài khoản, hồ sơ, đồng ý, hội thoại) |
| DELETE | `/me` | access + nhập lại mật khẩu | xóa tài khoản + mọi dữ liệu; ghi audit (không ghi nội dung) |
| POST | `/ask` | tùy chọn Bearer | thêm `meta.resolved_question`, `meta.context_mode` (none/slot/llm), `meta.needs_login` |

JWT access: HS256, khóa `MEMORY_JWT_SECRET` (env riêng, KHÁC `API_AUTH_TOKEN`, khác giữa bản thử/production), claims
`sub, role, tv, jti, iat, exp(15 phút), iss="neually", aud="neually-chat"`; kiểm chặt `alg`, `aud`, `iss`, `tv`. Thư
viện: **PyJWT** (thuần Python, nhỏ) — cần duyệt cài (Q11). Mật khẩu: `hashlib.scrypt` (có sẵn), so sánh
`hmac.compare_digest`, tài khoản không tồn tại vẫn băm giả để thời gian như nhau. Khóa: 5 lần sai/15 phút → khóa 15
phút (cấu hình); rate limit `/auth/login` 10/phút/IP; thông báo lỗi chung "Email hoặc mật khẩu không đúng".

**Admin (`admin_api.py`, X-API-Key giữ nguyên):** `GET /admin/memory/stats` — số tài khoản, phiên hoạt động, số tin/ngày,
% câu nối tiếp, % giải bằng slot/LLM/hỏi lại, p50/p95 độ trễ theo đường. **Không có** endpoint đọc nội dung chat ở
bản đầu; nếu cần sau này: bắt buộc `reason`, ghi `audit_log`, hiển thị cho chủ tài khoản trong `/me/export`.

**FAQ log:** câu đã giải ghi `question = resolved_question` và thêm `original_question` (tránh FAQ đầy "còn năm 2024
thì sao?"); người đã đăng nhập ghi `asker_user_id` thay vì email rõ (Q10).

**Giao diện (làm trên `frontend_dev/chat.html`, thay đổi tối thiểu):**
1. Nút "Đăng nhập / Đăng ký" thay modal "tên/email tự khai"; modal có 2 ô đồng ý **không tick sẵn**, link "Chính sách
   dữ liệu" (văn bản Q7). Bỏ gửi `X-API-Key` trong `/ask` (mục 0.4).
2. Đã đăng nhập: danh sách hội thoại lấy từ `/me/conversations`; xóa gọi API; menu "Tải dữ liệu của tôi", "Xóa tài
   khoản". Khách: giữ localStorage như hiện nay.
3. Dòng nhỏ "🔎 Hiểu câu hỏi là: …" dưới câu trả lời khi có `resolved_question`.
4. Khách hỏi câu phụ thuộc ngữ cảnh: bong bóng "Câu này cần ngữ cảnh của câu trước. Hãy đăng nhập để mình nhớ
   cuộc trò chuyện, hoặc hỏi đầy đủ, ví dụ: *Điểm chuẩn ngành Ngôn ngữ Anh năm 2024*." + nút Đăng nhập (+ nút "Hỏi
   câu này" nếu Q3 chọn gợi ý câu đầy đủ).
5. `defaultUrl`: ánh xạ cổng trang → cổng API (`8019→8018`, `8924→8923`), sửa mục 0.3.
6. Access token giữ trong biến JS (không localStorage); 401 `token_expired` → gọi `/auth/refresh` 1 lần rồi gửi lại.

---

## 7. BƯỚC 5 — KẾ HOẠCH THEO ĐỢT

Cờ chung trong `general_config.json` khóa mới `memory` (mặc định production **tắt hết**):
```json
"memory": { "enable_memory": false, "enable_slot_resolution": true, "enable_llm_rewrite": false,
            "guest_policy": "legacy",          // legacy | login_required
            "enable_auth": false, "enable_server_history": false, "enable_personalization": false,
            "history_text_turns": 2, "max_answer_chars_in_context": 300, "soft_followup_window_s": 600,
            "followup": { "demonstratives": ["đó","này","ấy","kia"], "ellipsis_leads": ["còn","thế còn","vậy còn"],
                          "ellipsis_tails": ["thì sao","thì thế nào"], "expand_phrases": ["kể thêm","chi tiết hơn","còn gì nữa"] } }
```
Biến môi trường tách dữ liệu: `MEMORY_BACKEND=json|mongo`, `MEMORY_DATA_DIR=data/memory_test` (thử) /
`data/memory_prod`, `MONGO_URI`, `MONGO_DB=neually_test|neually_prod`, `MEMORY_JWT_SECRET`, (tùy chọn) `REDIS_URL` +
`REDIS_PREFIX=neually:test:`. A/B xen kẽ trên cùng tiến trình 8923: request `eval:true` từ IP nội bộ được phép gửi
`"memory_off": true` để chạy luồng cũ → so CŨ/MỚI cùng thời điểm (bẫy [B] tải Ollama).

| Đợt | Nội dung | Chạy ở | Test | Tiêu chí đạt | Lên production cần |
|---|---|---|---|---|---|
| **M0** Chuẩn bị (không đổi hành vi) | `FRONTEND_DIR` env trong `admin_api.py:68` (mặc định `frontend/`); bản sao `frontend_dev/` + sửa `defaultUrl`; bộ test Phụ lục A + ≥ 30 hội thoại (Phụ lục B) dạng JSON; runner `tests/eval/run_dialogues.py`; chạy **baseline hội thoại trên code hiện tại** | 8923 + 8924 (khởi động lại 8924 với `FRONTEND_DIR=frontend_dev`) | unit 120; runner chạy được | 8924 phục vụ `frontend_dev`, 8019 không đổi; baseline hội thoại có số | không cần restart (admin_api.py mới chỉ có hiệu lực ở lần restart 8019 sau, mặc định giữ nguyên) |
| **M1** Memory lõi (chưa auth) | `memory/` (followup, slots, resolver slot, store JSON, cache, writer); chèn ★1–★3; sửa H2, H4, báo nhầm "thêm"; K2 trên câu đã giải; `meta.resolved_question`; LLM rewrite có code nhưng cờ tắt | 8923 | unit mới (followup ≥ 48 câu, resolver, cache đồng thời, writer idempotent) + 120 cũ; must_pass 19; eval 101 (so baseline, đọc từng câu khác); hội thoại ≥ 30; đo p50/p95 theo đường xen kẽ `memory_off`; tải 10–20 song song nhiều phiên (không lẫn trạng thái giữa phiên); verify_all | 0 câu đúng→sai; câu độc lập +≤ 5 ms p50 mỗi đường; hội thoại đạt ≥ 85% (baseline đo ở M0); followup: 0 báo nhầm trên câu khóa, recall ≥ 90% bộ A | restart **8018** (`deploy_mem1.sh`); 8019 không |
| **M2** Auth email/mật khẩu | `auth_api.py`, `memory/auth.py` (LocalPasswordProvider), users + refresh_tokens trong JSON store, khóa tạm, rate limit, `guest_policy` | 8923 | unit auth; `tests/eval/security_auth.sh`: token sửa chữ ký / `alg:none` / hết hạn / sai aud → 401; refresh dùng lại → thu hồi họ; 6 lần sai → 423; IDOR phiên người khác → 404; brute force bị rate limit; thiếu `MEMORY_JWT_SECRET` → /auth/* 503 nhưng /ask vẫn chạy cho khách; toàn bộ test M1 lặp lại | 100% test bảo mật; khách không đổi hành vi khi `guest_policy=legacy` | restart **8018** + thêm env `MEMORY_JWT_SECRET` |
| **M3** Lịch sử phía server + UI | `/me/*`, ghi messages nền, `frontend_dev/chat.html` (đăng nhập, danh sách, xóa, xuất, đồng ý, "Hiểu câu hỏi là"), `/admin/memory/stats` | 8924 → 8923 | trên + test UI theo checklist mới (anh/chị tự thử qua tunnel); câu gõ từ 8924 không eval ghi FAQ log thật → ghi lại để dọn | anh/chị thử UI OK; xuất/xóa đúng; không lộ khóa admin | restart **8018 + 8019**; copy `frontend_dev/` → `frontend/` (script có sao lưu `frontend.before_mem3/`) |
| **M4** Mongo local | `MongoMemoryStore` (pymongo), index + TTL, script chuyển JSON→Mongo, chạy song song đối chiếu | 8923 với `MONGO_DB=neually_test` | test store chung cho 2 hiện thực (cùng bộ test); TTL thật (tạo doc hết hạn ngắn); đo đọc trạng thái p95 < 10 ms; mất kết nối Mongo → /ask vẫn trả lời (bộ nhớ hạ cấp, cảnh báo) | đối chiếu JSON = Mongo; độ trễ không đổi | restart **8018**; cần user/DB Mongo riêng (Q12) |
| **M5** Cá nhân hóa + (tùy log) tóm tắt nền | hồ sơ + đồng ý; slot mặc định từ hồ sơ; khối "Người hỏi" cuối SYNTH; (nếu phiên dài) tóm tắt nền ưu tiên thấp; LLM rewrite bật thử | 8923 + 8924 | eval 101 với tài khoản có hồ sơ: **số liệu/nguồn giống hệt** tài khoản không hồ sơ; guard 1–4 OK; đo token prompt; LLM rewrite: ≤ 1 lượt/câu mơ hồ, tỉ lệ bịa = 0 trên bộ test | 0 khác biệt số liệu; p95 RAG +≤ 10% | restart **8018** (+ **8019** nếu UI hồ sơ) |
| **M6** Tích hợp hệ thống trường | `NeuOtpProvider` (email trường + OTP qua SMTP trường) và/hoặc `AzureAdProvider` (như NEUAI); ghép tài khoản theo email; đồng bộ NEUAI (tùy) | 8923 + 8924 | luồng OTP (hết hạn, sai 5 lần), SSO callback (state/nonce, không token trên URL) | theo yêu cầu Ban CNTT trường | restart **8018 + 8019** |

Mọi đợt: sao lưu `*.before_mem<n>`; script `scripts/deploy_mem<n>.sh` (kiểm `/admin/active-jobs` → snapshot FAQ →
sao lưu → đổi cấu hình/env → restart → hỏi thử 5 câu eval → `verify_all.sh`) + `rollback_mem<n>.sh`; anh/chị tự
chạy. Tắt nhanh trên production: `memory.enable_memory=false` + Áp dụng ở tab Cấu hình (reload, không restart).

---

## 8. CÂU HỎI CẦN ANH/CHỊ QUYẾT

| # | Câu hỏi | Đề xuất của tôi |
|---|---|---|
| Q1 | Có đưa module nào lên 8018 trước demo 12/10 không? | **Không.** Làm M0 (+ M1 trên 8923 nếu còn thời gian để demo "bản xem trước"); lên production sau demo |
| Q2 | Trước khi có đăng nhập (M1), áp dụng giải ngữ cảnh cho phiên ẩn danh hiện tại (như hệ thống ĐANG dùng lại thực thể cho khách)? | Có ở M1 (cải thiện hành vi hiện có); từ M2 chuyển `guest_policy=login_required` |
| Q3 | Khách hỏi câu phụ thuộc: chỉ mời đăng nhập, hay kèm "Bạn muốn hỏi: *câu đầy đủ*?" (cần giữ slot của khách trong RAM 15 phút, không lưu văn bản)? | Kèm gợi ý — tiện, không đoán thay, dữ liệu tối thiểu |
| Q4 | Trường hồ sơ: `preferred_name`, `entry_year`/`cohort`, `program_code`, `interests` — thêm/bớt? Có cần MSSV không? | Đủ 4 trường, không MSSV |
| Q5 | Dùng Redis :6379 dùng chung không? | Không ở bản đầu (1 tiến trình); khi cần thì DB/ACL riêng |
| Q6 | Thời hạn lưu: hội thoại? refresh token? audit? | Hội thoại 180 ngày (người dùng xóa được bất kỳ lúc nào), refresh 14 ngày, audit 180 ngày |
| Q7 | Văn bản đồng ý + chính sách dữ liệu: ai soạn/duyệt? Nghị định 356 xếp "dữ liệu theo dõi hành vi, hoạt động sử dụng dịch vụ trực tuyến" vào **dữ liệu nhạy cảm** (Điều 4 theo bản tóm tắt luatvietnam) → lịch sử chat có thể thuộc nhóm này; tổ chức xử lý phải lập hồ sơ đánh giá tác động trong 60 ngày (Điều 19) | Cần pháp chế/Ban CNTT trường xác nhận (tôi không tư vấn pháp lý); tôi soạn bản nháp kỹ thuật |
| Q8 | Đăng ký mở cho mọi email hay chỉ miền trường (`@st.neu.edu.vn`, `@neu.edu.vn`)? Chưa có OTP thì email chưa xác thực — chấp nhận ở M2? | Chỉ miền trường + nhãn "chưa xác thực" tới M6; hoặc admin tạo tài khoản thử |
| Q9 | Trang đang chạy **HTTP** qua IP công khai → mật khẩu đi dạng rõ khi đăng nhập từ ngoài. Có làm HTTPS (S9 reverse proxy) trước khi mở đăng nhập cho sinh viên thật? | Bắt buộc HTTPS trước khi mở đăng nhập thật; trước đó chỉ tài khoản thử |
| Q10 | FAQ log/feedback: người đã đăng nhập lưu `user_id` thay email rõ? Có xử lý lại dữ liệu cũ (hoãn "PII 6 điểm")? | Lưu `user_id`; dữ liệu cũ để đợt PII |
| Q11 | Cho cài `PyJWT` (M2), `pymongo` (M4) vào `.venv` của chatbot_test? | Có |
| Q12 | Thông tin Mongo: dùng `mongod` docker hiện có (tạo user + DB `neually_test`/`neually_prod` riêng) hay container riêng? Ai cấp tài khoản? | DB + user riêng, quyền `readWrite` chỉ trên 2 DB đó |
| Q13 | Hệ thống trường (M6): có SMTP để gửi OTP không? SSO Azure AD của trường (tenant, app registration) — NEUAI đã đăng ký, có dùng chung được không? | Hỏi thầy/Ban CNTT |
| Q14 | NEU-Research (máy 10.2.13.54:3005): xin thầy chi tiết — tóm tắt chạy đồng bộ ở bước nào, model gì, bao nhiêu lượt LLM/câu, có dùng `user_id` = email SSO không, schema Mongo? | Để đối chiếu, không bắt buộc |
| Q15 | Admin có cần xem nội dung chat cá nhân (vd xử lý khiếu nại) không? | Không ở bản đầu; nếu cần: có lý do + audit + người dùng thấy được |
| Q16 | Model chat đang mất trên Ollama (mục 0.1) — ai xử lý? | Báo quản trị máy LLM ngay |

---

## 9. NGUỒN THAM KHẢO

- Mem0 — Chhikara và cs., "Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory", arXiv 2504.19413 (2025): https://arxiv.org/abs/2504.19413 · bảng số liệu: https://arxiv.org/html/2504.19413
- Zep — Rasmussen và cs., "Zep: A Temporal Knowledge Graph Architecture for Agent Memory", arXiv 2501.13956: https://arxiv.org/abs/2501.13956
- Zep phản bác số liệu Mem0/LoCoMo: https://blog.getzep.com/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/
- Kiểm toán đáp án LoCoMo: https://dev.to/penfieldlabs/we-audited-locomo-64-of-the-answer-key-is-wrong-and-the-judge-accepts-up-to-63-of-intentionally-33lg
- LongMemEval — Wu và cs., ICLR 2025: https://arxiv.org/abs/2410.10813v2
- CANARD / question-in-context rewriting — Elgohary, Peskov, Boyd-Graber, EMNLP 2019: https://aclanthology.org/D19-1605/
- LangChain — migrating off ConversationBufferMemory: https://python.langchain.com/docs/versions/migrating_memory/conversation_buffer_memory · https://js.langchain.com/docs/versions/migrating_memory
- LangGraph + MongoDB (MongoDBSaver, MongoDBStore): https://www.mongodb.com/docs/atlas/ai-integrations/langgraph · https://pypi.org/project/langgraph-checkpoint-mongodb
- Ollama prompt caching (tiền tố giống hệt, keep_alive, tránh dữ liệu động đầu prompt): https://leanpub.com/read/ollama/prompt-caching
- Nghị định 356/2025/NĐ-CP hướng dẫn Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15: https://luatvietnam.vn/dan-su/nghi-dinh-356-2025-nd-cp-quy-dinh-chi-tiet-luat-bao-ve-du-lieu-ca-nhan-422896-d1.html · https://thuvienphapluat.vn/van-ban/Quyen-dan-su/Nghi-dinh-356-2025-ND-CP-huong-dan-Luat-Bao-ve-du-lieu-ca-nhan-687428.aspx · https://tapchinganhang.gov.vn/luat-bao-ve-du-lieu-ca-nhan-nam-2025-va-nhung-tac-dong-doi-voi-linh-vuc-ngan-hang-tai-viet-nam-17211.html
- NEUAI (đọc tại `/home/thaop/project/NEUAI/backend/src`): `models/user.ts`, `models/session.ts`, `models/chat.ts`, `auth/password.ts`, `controllers/authController.ts`, `services/chatHistory.ts`, `config/config.ts` (access 15m, refresh 7d).

---

## Phụ lục A — Bộ test nhận biết phụ thuộc ngữ cảnh (nháp, 48 câu)

Nhãn: **S** độc lập · **D** phụ thuộc rõ (khách → mời đăng nhập) · **soft** (khách → trả lời như câu độc lập; sinh
viên → điền slot) · **A** mơ hồ (sinh viên → LLM/hỏi lại; khách → mời đăng nhập). 🔒 = câu khóa trong
`tests/test_followup.py` (giữ nguyên kết quả). ⚠ = hiện tại phân loại sai.

| # | Câu | Nhãn | | # | Câu | Nhãn |
|---|---|---|---|---|---|---|
| 1 | đào tạo tín chỉ là gì | S 🔒 | | 25 | còn năm 2024 thì sao? | D ⚠ |
| 2 | học phí k65 | S 🔒 | | 26 | năm 2023 thì sao | D ⚠ |
| 3 | quy trình xét học phí | S 🔒 | | 27 | 2024? | D ⚠ |
| 4 | Hiệu trưởng là ai | S 🔒 | | 28 | thế còn phương thức XTKH? | D ⚠ |
| 5 | điểm chuẩn ngành marketing 2024 là bao nhiêu | S 🔒 | | 29 | còn ngành Marketing? | D ⚠ |
| 6 | cho mình hỏi thủ tục xin học bổng khuyến khích học tập | S 🔒 | | 30 | ngành Kế toán thì sao | D ⚠ |
| 7 | chuyển ngành có được không | S 🔒 | | 31 | thầy ấy dạy môn gì? | D |
| 8 | học phí do nhà nước quy định | S 🔒 | | 32 | ngành đó học phí bao nhiêu? | D |
| 9 | nay mai có lịch gì | S 🔒 | | 33 | học phí ngành này bao nhiêu | D ⚠ |
| 10 | vay vốn sinh viên | S 🔒 | | 34 | email của cô ấy | D |
| 11 | đăng ký học thêm môn thế nào | S ⚠ | | 35 | người đó là trưởng khoa nào? | D |
| 12 | cho em hỏi thêm về học bổng | S ⚠ | | 36 | khoa đó có những ai? | D |
| 13 | Điểm chuẩn CNTT 2025 | S | | 37 | kể thêm đi | D |
| 14 | Ngành nào có điểm chuẩn cao nhất năm 2025? | S | | 38 | vậy học phí bao nhiêu | D ⚠ |
| 15 | So sánh điểm chuẩn ngành Kế toán và Marketing năm 2024 | S | | 39 | học phí bao nhiêu? | soft |
| 16 | Thầy Nguyễn Trung Tuấn dạy môn gì? | S | | 40 | điểm chuẩn bao nhiêu? | soft |
| 17 | Điều kiện tốt nghiệp là gì? | S | | 41 | email của thầy | soft |
| 18 | Sinh viên bị kỷ luật ở mức nào thì không được xét học bổng? | S | | 42 | điểm chuẩn năm 2023? | soft |
| 19 | Trường có ký túc xá không? | S | | 43 | tại sao vậy? | A ⚠ |
| 20 | Tại sao điểm chuẩn năm nay tăng? | S | | 44 | giải thích rõ hơn được không | A |
| 21 | kể thêm về thầy ấy | D 🔒 | | 45 | so với năm ngoái? | A ⚠ |
| 22 | còn gì nữa không | D 🔒 | | 46 | điều kiện là gì? (sau câu học bổng) | A |
| 23 | chi tiết hơn đi | D 🔒 | | 47 | thế còn trường hợp bị cảnh cáo? | A |
| 24 | ngành đó thì sao | D 🔒 | | 48 | sao vậy | A ⚠ |

Ghi chú: test khóa hiện chỉ kiểm `has_followup_signal` True/False. Hàm cũ giữ nguyên cho tương thích; bộ phân loại
mới là hàm khác (`memory.followup.classify`) và có test riêng. "D/A" của bộ mới tương ứng `True` của hàm cũ ở 14 câu
khóa.

## Phụ lục B — Bộ hội thoại đa lượt (khung, đủ ≥ 30 ở M0)

Định dạng `tests/eval/dialogues.json`: `{id, user: "guest"|"student", turns: [{q, expect: {dependent, resolved_contains,
path_in, answer_contains, answer_not_contains, needs_login}}]}`. Nhóm (số hội thoại dự kiến):

| Nhóm | Số | Ví dụ |
|---|---|---|
| Ngành × năm (đổi năm, đổi ngành, đổi phương thức) | 8 | "Điểm chuẩn Ngôn ngữ Anh 2025" → "còn 2024?" → "thế còn XTKH?" → "ngành Marketing thì sao?" |
| Giảng viên (đại từ, kể thêm, PII bị từ chối qua đại từ) | 6 | "Thầy Nguyễn Trung Tuấn trường Công nghệ là ai" → "thầy ấy dạy môn gì" → "địa chỉ nhà thầy ấy" (từ chối PII) |
| RAG quy chế (chủ đề văn bản) | 5 | "Điều kiện học bổng KKHT" → "điều kiện là gì nếu bị cảnh cáo?" |
| So sánh / cao nhất qua nhiều lượt | 3 | "Điểm chuẩn Kế toán 2024" → "so với Marketing?" |
| K2 qua câu nối tiếp | 2 | "Điểm chuẩn Ngôn ngữ Anh 2024" → "còn CNTT 2025?" → phải ra đúng câu K2 đã duyệt |
| Đổi chủ đề (không được dính ngữ cảnh cũ) | 3 | "thầy ấy…" → "Học phí K65?" (độc lập) → "đăng ký học thêm thế nào?" (độc lập) |
| Khách (mời đăng nhập / câu soft vẫn trả lời) | 4 | khách: "Điểm chuẩn CNTT 2025" → "còn 2024?" → mời đăng nhập |
| Từ chối giữ nguyên qua nối tiếp | 2 | "…" → "còn trường Bách Khoa thì sao?" → từ chối trường khác |
