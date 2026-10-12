# Phương pháp nhớ ngữ cảnh và cá nhân hóa trong NEU-Ally — lựa chọn, lý do, so sánh với NEU-Research

*Cập nhật 09/10/2026. Số liệu đo trên bản thử 8923 và production 8018 của NEU-Ally (máy chủ trường, LLM vLLM
`qwen3.5-35b-a3b-int4`). Thiết kế chi tiết: `docs/MEM_bao_cao_thiet_ke_20261006.md`; kết quả từng đợt: `docs/MEM_ket_qua_M0_M1.md`,
`MEM_ket_qua_M2.md`, `MEM_ket_qua_M3.md`.*

> **Cập nhật 10/10 (đợt cq1 + m5, bản thử — chưa lên production):** thêm **lớp lai "luật trước — LLM khi cần — ký ức chạy nền"** cho câu
> nối tiếp khó và **cá nhân hóa tối thiểu**. Xem mục 3.5 và mục 4 (đã làm). Kết quả: `docs/MEM_ket_qua_cq1_m5.md`.

---

## 1. Trả lời ngắn

1. **Nhớ ngữ cảnh:** NEU-Ally dùng **theo dõi trạng thái hội thoại dạng slot** (slot-based dialogue state) kết hợp **viết lại câu
   nối tiếp thành câu độc lập** (contextual query rewriting). Phần này làm hoàn toàn bằng luật và dữ liệu, **không gọi LLM**.
   Ví dụ, sau câu "Điểm chuẩn ngành Ngôn ngữ Anh năm 2024", câu "còn năm 2023 thì sao?" được viết lại thành "Điểm chuẩn ngành
   Ngôn ngữ Anh năm 2023". Câu viết lại đi tiếp **pipeline cũ** (câu trả lời đã duyệt → tra bảng → RAG) như một câu hỏi mới,
   và giao diện hiện cho người dùng dòng "Hiểu câu hỏi là: …". Lịch sử được lưu cho người đã đăng nhập, **ghi nền bất đồng bộ**.
   **Không** đưa lịch sử hội thoại vào prompt, **không** tóm tắt, **không** dùng vector memory.
2. **Cá nhân hóa:** **chưa bật** trong phiên bản hiện tại. Đã làm xong phần nền: tài khoản, vai trò, ghi nhận đồng ý, quyền xem,
   xuất và xóa dữ liệu. Thiết kế cá nhân hóa (đợt M5) cũng đã chốt: chỉ dùng hồ sơ tối thiểu, có đồng ý riêng, để **điền slot
   mặc định** (ví dụ "học phí khóa em" → khóa của người hỏi). Hồ sơ **không** được chèn vào prompt và **không** được làm thay
   đổi số liệu trả lời.
3. **Quan hệ với NEU-Research:** NEU-Ally **kế thừa** mô hình dữ liệu (người dùng / phiên / tin nhắn kiểu MongoDB, email trường
   làm khóa tài khoản), cách băm mật khẩu và mô hình JWT + refresh của NEUAI. NEU-Ally **thay** cơ chế
   "Buffer + Summary + Vector Search chạy đồng bộ" bằng cơ chế slot 0-LLM. Lý do: dữ liệu NEU-Ally phần lớn là **bảng có cấu
   trúc**, trả lời bằng code không qua LLM, và mục tiêu số một là **không tăng độ trễ**. Kết quả đo ở mục 6: lớp nhớ ngữ cảnh
   chỉ thêm **dưới 1 ms** cho câu độc lập, và tỉ lệ hội thoại đa lượt trả lời đúng tăng từ **9/35 lên 36/36**.

---

## 2. Bài toán của NEU-Ally khác chatbot hỏi–đáp tổng quát ở đâu

Lựa chọn phương pháp xuất phát từ cấu trúc hệ thống thật, đo ngày 06/10, chứ không phải từ sở thích kỹ thuật:

| Đặc điểm của NEU-Ally | Hệ quả cho bài toán "nhớ ngữ cảnh" |
|---|---|
| Phần lớn câu hỏi (điểm chuẩn, học phí, chỉ tiêu, thông tin giảng viên…) đi **nhánh bảng dữ liệu**: **55/101** câu trong bộ đánh giá tổng hợp. Với bộ 84 câu hỏi dạng bảng, **72/84** câu được trả lời **hoàn toàn bằng code**: tra trực tiếp, so sánh nhiều ngành, câu đã duyệt (K2), từ chối. Các đường này **không gọi LLM**, p50 **0,0–0,3 s**. | Các đường này **không có prompt nào** để chèn lịch sử. Nếu nhớ ngữ cảnh bằng cách "đưa K lượt trước vào prompt" (Buffer Memory), câu "còn năm 2023 thì sao?" vẫn không tìm được ngành, vì bộ khớp thực thể (matcher) chỉ nhìn câu hiện tại. |
| Số liệu phải **chính xác tuyệt đối** (điểm chuẩn 35.6 hay 36.5). Hệ thống có cơ chế chống bịa số (grounding) và có câu trả lời đã được cán bộ duyệt. | Cơ chế nhớ không được để LLM "trộn" số liệu của lượt trước vào câu trả lời lượt này. Nếu đưa lịch sử vào prompt tổng hợp, mô hình nhìn thấy số liệu cũ và có thể dùng nhầm. |
| LLM chạy trên **máy chủ dùng chung** của trường. Mỗi lượt gọi tốn 0,5–3 s, và độ trễ dao động theo tải. | Mỗi lượt LLM thêm vào (tóm tắt, phân loại, trích sự kiện) là **độ trễ đồng bộ** cộng thêm cho mọi câu, đồng thời chiếm GPU của người khác. |
| Hội thoại tư vấn tuyển sinh thường **ngắn**, khoảng 2–5 lượt quanh 1 chủ đề (ngành / người / năm). | Thứ cần nhớ là "đang nói về ngành nào, năm nào, thuộc tính nào", chứ không phải toàn văn hội thoại dài. |
| Dữ liệu cá nhân thuộc phạm vi Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15 và Nghị định 356/2025/NĐ-CP. | Nên lưu **ít nhất có thể**, người dùng phải xem / xuất / xóa được, admin không đọc nội dung chat. |

**Đo hiện trạng trước khi làm (06/10):** cơ chế cũ chỉ nhận biết câu nối tiếp bằng danh sách từ khóa. Trên 13 câu nối tiếp thật,
cơ chế này **bỏ sót 9 câu**, và **báo nhầm 2 câu độc lập** (ví dụ "đăng ký học **thêm** môn thế nào" bị coi là câu nối tiếp chỉ vì có
chữ "thêm"). Chạy bộ 35 hội thoại đa lượt bằng luồng cũ thì chỉ **9/35** hội thoại đúng hoàn toàn.

---

## 3. Phương pháp nhớ ngữ cảnh đang dùng

### 3.1 Nguyên lý: "giải ngữ cảnh trước, pipeline giữ nguyên"
```
câu hỏi ─► [1] dấu hiệu bề mặt (< 1 ms) ─► [2] bộ khớp thực thể (matcher, có sẵn) ─► [3] phân loại + điền slot (0 LLM)
          │                                                                          │
          │      câu độc lập ────────────────────────────────────────────────────────┤ (giữ nguyên câu)
          │      câu nối tiếp ──► câu ĐỘC LẬP đã viết lại ("Điểm chuẩn ngành Ngôn ngữ Anh năm 2023")
          ▼                                                                          ▼
   pipeline cũ KHÔNG ĐỔI: câu đã duyệt (K2) → tra bảng / so sánh bằng code → RAG → tổng hợp
          ▼
   [4] cập nhật trạng thái slot (RAM, µs) + đưa lượt hỏi–đáp vào hàng đợi ghi nền (người đã đăng nhập)
```

- **Trạng thái hội thoại** (dialogue state) là một bản ghi nhỏ, có cấu trúc: thực thể đang nói tới (bảng, khóa chính, tên, danh
  từ chỉ loại như "ngành" hay "thầy/cô"), câu trước đã được giải, thời điểm. **Không** lưu văn bản câu trả lời vào trạng thái.
- **Nhận biết câu nối tiếp** dùng nhiều lớp tín hiệu. Mọi danh sách từ nằm trong `general_config.json` và registry, không viết cứng
  trong code:
  - đại từ đứng sau danh từ thực thể ("ngành **đó**", "thầy **ấy**"). Danh từ thực thể lấy từ registry nên bảng mới tự được hỗ trợ;
  - mẫu tỉnh lược tiếng Việt ("**còn** X **thì sao**", "**thế còn** …", "2025?");
  - yêu cầu mở rộng **dạng cụm** ("kể thêm", "chi tiết hơn"), không phải từ đơn "thêm", nhờ đó hết báo nhầm;
  - câu "mềm", tức chỉ có thuộc tính ("chỉ tiêu bao nhiêu?"), trong khoảng 10 phút kể từ khi phiên đang nói về 1 thực thể;
  - danh xưng trần ("kinh nghiệm làm việc của **thầy**" khi đang nói về một thầy cụ thể);
  - xung đột danh xưng ("**cô** ấy…" khi đang nói về một **thầy**) → **không** gán, để tránh trả lời nhầm người.
- **Viết lại** là phép thay thế xác định, kiểm thử được: thay đại từ bằng tên thực thể; thay năm, ngành hoặc phương thức trong câu
  trước đã giải; nối "của {ngành X}" vào câu mềm; mang theo năm của câu trước khi thuộc tính là cột của bảng có cột năm.
- **Giữ đúng thực thể theo khóa chính.** Ví dụ có 3 người cùng tên "Nguyễn Quang Huy": câu "email của thầy" phải về đúng người vừa
  hỏi, không về người trùng tên.
- **Minh bạch:** mọi câu đã viết lại được trả kèm trong `meta.resolved_question`, và giao diện hiện dòng "Hiểu câu hỏi là: …". Người
  dùng thấy ngay nếu hệ thống hiểu sai và có thể hỏi lại đầy đủ.

### 3.2 Lưu trữ và độ trễ
- Trạng thái phiên nằm trong **bộ nhớ đệm của tiến trình** (có khóa, có thời hạn). Đọc ngữ cảnh chỉ mất vài micro-giây; không dùng
  Redis dùng chung (quyết định Q5).
- Lịch sử của người đã đăng nhập được **ghi nền bất đồng bộ**: hàng đợi chạy luồng riêng, không chặn việc trả lời, ghi lại cùng một
  lượt không bị nhân đôi.
  - Lưu trữ hiện tại là JSON: tin nhắn ghi nối thêm (append-only), mỗi file của một người.
  - Tên trường giữ theo schema MongoDB đã thiết kế (`users`, `chat_sessions`, `messages`) để chuyển sang MongoDB ở đợt M4 mà không
    đổi giao diện lập trình.
- Sau restart máy chủ, trạng thái slot của người đăng nhập được nạp lại từ lịch sử đã lưu, nên vẫn hỏi tiếp được.

### 3.3 Khách và người đăng nhập (chính sách dữ liệu tối thiểu)
- **Khách:** câu tự đứng được thì trả lời bình thường. Câu nối tiếp thì mời đăng nhập, kèm gợi ý "Bạn muốn hỏi: *câu đầy đủ*?" và
  nút "Hỏi câu này" (0 LLM). Slot của khách chỉ giữ 15 phút trong RAM; **không lưu văn bản**.
- **Người đăng nhập:** được nhớ ngữ cảnh, có lịch sử 180 ngày, có thể mở lại, đổi tên, xóa, xuất dữ liệu (JSON), xóa tài khoản. Admin
  **không** đọc được nội dung hội thoại, chỉ xem số liệu tổng hợp.

### 3.5 Câu nối tiếp khó: lai luật + LLM + ký ức nền (đợt cq1, 10/10)
Luật (3.1) không phủ được câu suy luận tự do. Thay vì chuyển hẳn sang Buffer + Summary + Vector Search chạy đồng bộ như NEU-Research,
NEU-Ally **kế thừa từng thành phần nhưng đặt lại vị trí** để giữ 3 cam kết (câu thường không chậm, đường 0-LLM không đổi, LLM không
dùng nhầm số liệu lượt trước):

| Thành phần (NEU-Research) | Trong NEU-Ally | Chi phí |
|---|---|---|
| Buffer Memory | 12 câu hỏi gần nhất (+ đối tượng / văn bản của từng lượt) + 300 ký tự đầu của 2 câu trả lời gần nhất — CHỈ làm đầu vào cho bước **viết lại câu**, không vào prompt trả lời | 0 (RAM) |
| Summary Memory | Tóm tắt **chạy nền** (bộ ghi nền) khi phiên ≥ 6 lượt, 4 lượt/lần, chỉ làm ngữ cảnh viết lại; cờ `memory.enable_async_summary` | 0 trên đường /ask |
| Vector Search trên hội thoại | Danh sách lượt cũ có nhãn đối tượng → LLM tự chọn lượt được nhắc ("lúc nãy", "đầu tiên"); không nhúng vector đồng bộ (máy nhúng 0,3–2,6 s) | < 1 ms |
| LLM hiểu câu | **Tầng 1**: 1 lượt LLM ngắn (≤ 160 token, tắt thinking, timeout 3 s) → `{kind, question}`; câu viết lại đi lại pipeline cũ | p50 ≈ 0,4 s, CHỈ câu khó |
| — | **Tầng 2**: hỏi về chính câu trả lời trước ("tóm tắt lại", "ý thứ 2", "tại sao năm nay thấp hơn") → trả lời chỉ từ 2 câu trả lời trước, số mới bị chặn | 1 lượt LLM |

**Cổng 0-LLM** (`memory/llm_rewrite.hard_signal`): chỉ gọi LLM khi có ngữ cảnh + dấu hiệu khó (nhắc lượt trước, hỏi về câu trả lời
trước, so sánh / lý do khi câu chưa tự đủ, chỉ định mơ hồ). Câu đã tự đủ ("So sánh điểm chuẩn ngành Kế toán và Kiểm toán năm 2024") và
câu luật đã giải được KHÔNG gọi LLM. **Kiểm bằng code** mọi câu viết lại: thực thể / năm / số / văn bản phải có trong câu hỏi hoặc lịch sử
(năm ±1 khi người hỏi nói "năm ngoái/năm sau"); sai → hành vi cũ. Khách không có buffer (giữ chính sách). Tắt: `memory.enable_llm_rewrite`.

### 3.4 Lớp dự phòng bằng LLM (thiết kế ban đầu — nay là mục 3.5)
Với câu mơ hồ mà luật không giải được ("tại sao vậy?", "so với năm ngoái?"), thiết kế có một bước LLM viết lại câu. Bước này **chỉ
dành cho người đăng nhập**, có giới hạn thời gian 4 s, và phải **kiểm bằng code**: mọi thực thể, số, năm trong câu viết lại phải xuất
hiện trong câu hỏi hoặc trong ngữ cảnh. Cờ `memory.enable_llm_rewrite` đang **tắt** vì bộ kiểm thử hiện tại đạt 100% mà không cần bước
này. Hiện tại câu mơ hồ đi pipeline như câu độc lập, giữ đúng hành vi cũ.

---

## 4. Cá nhân hóa: hiện trạng và thiết kế

**Đã làm ở đợt m5 (10/10, bản thử):** hồ sơ 4 trường (tên gọi, năm nhập học → khóa, ngành, chủ đề quan tâm) trong "Hồ sơ của tôi";
đồng ý RIÊNG (mặc định tắt; tắt = xóa hồ sơ); điền slot "khóa em / ngành em / năm em nhập học" (0 LLM, hiện "(theo hồ sơ)"); 1 dòng
xưng hô ở cuối prompt đường có LLM (cấm đổi số liệu); gợi ý câu hỏi theo chủ đề quan tâm; học hồ sơ từ câu tự giới thiệu ("em là K66")
nhưng CHỈ đề xuất — người dùng bấm "Lưu" mới lưu; NEUAI gửi `profile` tùy chọn. Đường 0-LLM và câu đã duyệt giữ nguyên chữ.
Bảng dưới là thiết kế gốc (giữ để đối chiếu).

| Mục | Hiện trạng (09/10) | Thiết kế M5 (chưa làm, chờ duyệt sau demo) |
|---|---|---|
| Danh tính | Tài khoản email trường. Mật khẩu băm **scrypt cùng tham số NEUAI**. JWT 15 phút + refresh token 14 ngày, xoay vòng mỗi lần dùng, lưu dạng băm. Phiên đăng nhập kiểu SSO Microsoft để sau (M6). | Thêm đăng nhập SSO / OTP qua `AuthProvider`; schema không phải đổi. |
| Vai trò | Sinh viên / Sinh viên (nâng cao) / Giảng viên / Quản trị viên, tương thích NEUAI. Admin phân quyền và khóa tài khoản trên trang quản trị. | Dùng vai trò để phân quyền nội dung, ví dụ văn bản nội bộ chỉ cho giảng viên. |
| Hồ sơ | **Chưa thu thập.** Chỉ lưu đồng ý (điều khoản, lưu lịch sử); ô đồng ý cá nhân hóa mặc định là "không". | 4 trường (Q4): tên gọi, năm nhập học (suy ra khóa), mã ngành, sở thích theo danh mục cố định. **Không** lưu mã sinh viên, ngày sinh, số điện thoại. Có đồng ý riêng; rút đồng ý thì xóa hồ sơ. |
| Cách dùng hồ sơ | — | **Chỉ điền slot mặc định** ("học phí khóa em", "điểm chuẩn ngành của em") và câu chào. **Không** chèn hồ sơ vào prompt; không làm thay đổi số liệu hay nguồn trả lời; câu đã điền slot vẫn hiện "Hiểu câu hỏi là: …". |

Lý do chưa bật cá nhân hóa trước demo: chính sách dữ liệu đang là **bản nháp chờ pháp chế / Ban CNTT duyệt** (Q7) và hệ thống chưa có
HTTPS (Q9). Thu thập hồ sơ cá nhân trước các điều kiện này là không phù hợp.

---

## 5. So sánh với NEU-Research (hệ thống tham chiếu của giảng viên hướng dẫn)

*Thông tin về NEU-Research lấy từ mô tả của nhóm (Buffer + Summary + Vector Search; hồ sơ chèn vào `conversation_history`; MongoDB +
Redis; 8–15 s/câu). Chúng tôi **chưa đo trực tiếp** NEU-Research. Phần mã NEUAI thì đã đọc trực tiếp: `models/user.ts`, `session.ts`,
`chat.ts`, `auth/password.ts`, `services/chatHistory.ts` (nạp 48 tin gần nhất vào mô hình).*

| Khía cạnh | NEU-Research | NEU-Ally | Kế thừa / cải tiến / lý do |
|---|---|---|---|
| Ngữ cảnh ngắn hạn | Buffer Memory: đưa các lượt gần nhất vào prompt | Trạng thái slot + viết lại câu thành câu độc lập; prompt **không** nhận lịch sử | **Thay.** Buffer chỉ giúp được đường có LLM, trong khi phần lớn câu dạng bảng của NEU-Ally đi đường 0-LLM (72/84). Prompt không phình theo số lượt, không phá KV-cache của prompt hệ thống, không để LLM thấy số liệu cũ. |
| Ngữ cảnh dài hạn | Summary Memory: LLM tóm tắt **đồng bộ** | Không tóm tắt. Lịch sử đầy đủ lưu cho người dùng xem lại; slot là bản "tóm tắt có cấu trúc" luôn đúng | **Bỏ ở bản đầu.** Tóm tắt đồng bộ là nguồn độ trễ chính (+1 lượt LLM mỗi câu). Tóm tắt tiếng Việt bằng LLM cỡ vừa dễ mất hoặc sai số liệu. Hội thoại tư vấn ngắn. Sẽ cân nhắc **tóm tắt bất đồng bộ** nếu log cho thấy phiên dài trên 8 lượt. |
| Truy hồi ký ức | Vector Search trên hội thoại / ký ức | Không dùng vector cho bộ nhớ (vector chỉ dùng cho RAG tài liệu) | **Bỏ.** Đo trên máy embedding của trường: 0,28–2,63 s mỗi lần nhúng câu ngắn. Với mục tiêu "+≤ 5 ms" thì không chấp nhận được. Truy hồi ký ức theo độ tương đồng còn dễ kéo nhầm thực thể khác tên gần giống. |
| Cá nhân hóa | Hồ sơ (họ tên, email SSO làm `user_id`) **chèn vào `conversation_history`** trước khi gọi LLM | Chưa bật. Thiết kế: hồ sơ tối thiểu, có đồng ý, **chỉ điền slot**, không chèn vào prompt | **Kế thừa** ý tưởng email trường làm khóa tài khoản. **Cải tiến** về quyền riêng tư (không đưa họ tên / email vào prompt, đồng ý riêng, xuất / xóa được) và độ chính xác (hồ sơ không thể làm LLM đổi số liệu). |
| Lưu trữ | MongoDB + Redis cache | JSON (hiện tại) với schema giống MongoDB (`users / chat_sessions / messages`); bộ nhớ đệm trong tiến trình; Mongo ở M4 | **Kế thừa** mô hình dữ liệu; có bảng ánh xạ 1-1 sang NEUAI `users / sessions / chats`. Chưa dùng Redis vì chỉ chạy 1 tiến trình; cache trong tiến trình nhanh hơn, và Redis của máy là dùng chung. |
| Ghi lịch sử | Đồng bộ (theo mô tả) | **Bất đồng bộ**, idempotent, ngoài khóa; lỗi lưu không làm hỏng câu trả lời | **Cải tiến**: đo được Bearer +1,9 ms so với khách (mục 6). |
| Xác thực | SSO (Azure AD) | Email / mật khẩu (scrypt **cùng tham số NEUAI**: N=16384, r=8, p=1, khóa 64 byte) + JWT + refresh xoay vòng | **Kế thừa** thuật toán băm (đổi định dạng là dùng chung tài khoản được) và mô hình JWT + `tokenVersion`. **Cải tiến:** refresh token lưu băm và xoay vòng (NEUAI không lưu phía server); không chuyển token qua query string như luồng SSO của NEUAI. |
| Độ trễ | 8–15 s/câu (theo mô tả) | Lớp nhớ: < 1 ms. Tổng thời gian trả lời phụ thuộc đường xử lý: bảng p50 ≈ 0,2–0,3 s, RAG p50 ≈ 4 s | Khác biệt chủ yếu đến từ việc **không thêm lượt LLM đồng bộ** cho bộ nhớ. Hai hệ thống dùng mô hình và phần cứng khác nhau, nên chỉ so sánh được phần chi phí do cơ chế nhớ gây ra. |

**Điều NEU-Research làm tốt hơn (ghi nhận để công bằng):** Buffer kết hợp Summary hiểu được câu nối tiếp "lạ" mà luật chưa phủ, và nhớ
được các chi tiết diễn đạt tự do trong hội thoại dài. NEU-Ally bù cho phạm vi này bằng: (1) lớp LLM viết lại cho câu mơ hồ, đã thiết kế
và có cờ; (2) dòng "Hiểu câu hỏi là" để người dùng tự phát hiện khi hệ thống hiểu sai.

---

## 6. Kết quả trên hệ thống đang chạy

| Tiêu chí | Kết quả | Ghi chú đo |
|---|---|---|
| Hội thoại đa lượt trả lời đúng hoàn toàn | **36/36 hội thoại, 75/75 lượt** (có bộ nhớ) so với **9/35** (luồng cũ, cùng bộ, chạy xen kẽ) | `tests/eval/dialogues.json`. Mỗi lượt chấm theo đáp án số liệu và câu viết lại. Đạt ở cả 3 chế độ: khách, người đăng nhập, khách khi bật đăng nhập (mời đăng nhập đúng câu). |
| Nhận biết câu nối tiếp | **52/52** câu đúng loại; **0 báo nhầm** trên câu khóa | Bộ 48 câu thiết kế (Phụ lục A của báo cáo thiết kế) + 4 câu từ thử nghiệm của người dùng |
| Độ trễ thêm cho câu độc lập | **p50 0,4 ms, p95 0,6 ms** | 101 câu eval. 0/101 câu bị viết lại nhầm kể cả khi phiên đang nói về 1 ngành hoặc 1 giảng viên |
| Độ trễ thêm khi đã đăng nhập (kiểm JWT, mở phiên, đưa vào hàng đợi ghi) | **+1,9 ms** p50 thời gian tường | 23 câu 0-LLM × 3, xen kẽ khách và đăng nhập |
| Đường 0-LLM vẫn 0-LLM | Đúng: **0 câu đổi đường xử lý**, 0 câu 0-LLM đổi nội dung trên 101 câu | Câu nối tiếp còn được hưởng **câu trả lời đã duyệt (K2)**, ví dụ "còn CNTT năm 2025 thì sao?" → câu đã được cán bộ duyệt |
| Tính đúng số liệu (A/B câu hỏi dạng bảng) | **84/84 (100%)** | Đáp án tính bằng pandas từ CSV, chấm tự động |
| Đồng thời | 10 người đăng nhập hỏi song song, mỗi người một ngành: **10/10** đúng ngành của mình, lịch sử đúng người | `tests/eval/load_auth.py` |
| Bảo mật đăng nhập và dữ liệu | **46/46** ca | Token giả / hết hạn / `alg:none`, dùng lại refresh token, khóa sau 5 lần sai, IDOR (đọc / xóa hội thoại người khác → 404), XSS, log không chứa mật khẩu hay token |

Một **lỗi thiết kế** chính chúng tôi phát hiện và sửa trong quá trình đo (ghi lại để minh bạch): bản lưu trữ đầu tiên ghi lại toàn bộ
file lịch sử mỗi lượt trong lúc giữ khóa. Khi lịch sử dài (748 tin), mỗi câu của người đăng nhập chậm thêm khoảng **18 ms**. Đã chuyển
sang ghi nối thêm và ghi ngoài khóa; độ trễ thêm còn **1,9 ms**.

---

## 7. Tài liệu đã tham khảo và tác động lên thiết kế

| Nguồn | Nội dung chính | Tác động lên NEU-Ally |
|---|---|---|
| Elgohary, Peskov, Boyd-Graber — *Can You Unpack That? Learning to Rewrite Questions-in-Context*, EMNLP 2019 (bộ CANARD) — https://aclanthology.org/D19-1605/ | Định nghĩa bài toán viết lại câu hỏi trong ngữ cảnh thành câu độc lập | Chọn hướng **viết lại câu** thay vì đưa lịch sử vào prompt; câu đã viết lại tái dùng toàn bộ pipeline |
| Bài toán theo dõi trạng thái hội thoại dạng slot trong hệ thống hội thoại hướng tác vụ (ví dụ bộ MultiWOZ, Budzianowski và cs., EMNLP 2018) | Biểu diễn ngữ cảnh bằng tập slot – giá trị thay cho văn bản | Trạng thái gồm thực thể, năm, phương thức, thuộc tính. Slot **suy từ registry bảng**, nên không viết cứng tên bảng hay cột |
| Wu và cs. — *LongMemEval*, ICLR 2025 — https://arxiv.org/abs/2410.10813v2 | LLM ngữ cảnh dài và trợ lý thương mại giảm khoảng 30% độ chính xác khi phải nhớ qua hội thoại dài | Củng cố quyết định **không** dựa vào việc nhồi lịch sử dài vào prompt của mô hình nội bộ |
| Chhikara và cs. — *Mem0*, arXiv 2504.19413 (2025) — https://arxiv.org/abs/2504.19413 | Trích "sự kiện" bằng LLM (khoảng 2 lượt mỗi lượt hội thoại) + vector search; số liệu trên LoCoMo với GPT-4o-mini | Rút ra bài học "**giảm token và độ trễ so với full-context**". Không áp dụng vì cần embedding đồng bộ (0,3–2,6 s đo trên máy trường) và trích sự kiện cá nhân làm tăng rủi ro dữ liệu cá nhân |
| Zep — phản bác số liệu Mem0 / LoCoMo — https://blog.getzep.com/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/ ; kiểm toán đáp án LoCoMo (Penfield Labs) | Số liệu benchmark bộ nhớ còn tranh cãi, khó tái lập | Không dựa vào số liệu công bố. **Tự xây bộ kiểm thử theo dữ liệu NEU** (52 câu nhận biết, 36 hội thoại, 84 câu A/B) |
| Rasmussen và cs. — *Zep: A Temporal Knowledge Graph Architecture for Agent Memory*, arXiv 2501.13956 | Đồ thị tri thức có thời gian | Quá nặng (cơ sở dữ liệu đồ thị + nhiều lượt LLM mỗi tin). Ý tưởng "hiệu lực theo thời gian" đã có ở mức đoạn văn bản (RAG) |
| LangChain — hướng dẫn chuyển khỏi `ConversationBufferMemory` / Summary (đã deprecate) — https://python.langchain.com/docs/versions/migrating_memory/conversation_buffer_memory ; LangGraph + MongoDB (checkpointer / store) | Buffer và Summary Memory kiểu cũ đã bị loại bỏ; chuyển sang lưu trạng thái theo thread + kho dài hạn theo người dùng | Mượn **mô hình dữ liệu** ("trạng thái thread" ≈ `chat_sessions.state`, "kho theo người dùng" ≈ hồ sơ). Không viết lại lõi thành đồ thị LangGraph |
| Tài liệu prompt caching của Ollama / llama.cpp | KV-cache chỉ dùng lại được khi tiền tố prompt giống hệt | Không chèn lịch sử hay hồ sơ vào phần đầu prompt, nhờ đó giữ được cache |
| Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15, Nghị định 356/2025/NĐ-CP | Dữ liệu theo dõi hoạt động trực tuyến có thể thuộc nhóm nhạy cảm; quyền xem / xóa | Lưu tối thiểu; có đồng ý; xuất / xóa dữ liệu; admin không đọc chat; bản nháp chính sách chờ pháp chế duyệt |
| Mã nguồn NEUAI (đọc trực tiếp) | Schema users / sessions / chats, scrypt, JWT + refresh, nạp 48 tin vào mô hình | Kế thừa schema, cách băm, mô hình token; **không** kế thừa cách nạp lịch sử vào prompt |

---

## 8. Ưu điểm, hạn chế và hướng mở rộng

**Ưu điểm đã chứng minh bằng số liệu**
1. **Không tăng độ trễ**: dưới 1 ms cho câu độc lập, khoảng 2 ms khi đăng nhập. Không thêm lượt LLM nào cho bộ nhớ.
2. **Không làm sai số liệu**: câu nối tiếp được viết lại rồi tra bảng như câu mới; LLM không bao giờ nhìn thấy số liệu của lượt trước.
   Câu nối tiếp còn được hưởng câu trả lời đã được cán bộ duyệt.
3. **Minh bạch, kiểm thử được**: mỗi câu viết lại hiện cho người dùng; luật xác định nên chạy lại cho cùng kết quả, có bộ kiểm thử hồi quy.
4. **Không viết cứng theo dữ liệu**: danh từ thực thể, nhãn cột, giá trị phương thức suy từ registry; bảng mới đưa vào qua trang quản trị
   được hỗ trợ ngay.
5. **Riêng tư theo thiết kế**: khách không bị lưu văn bản; người đăng nhập tự quản dữ liệu; admin chỉ xem số tổng hợp.

**Hạn chế (nêu rõ)**
1. (Đã giảm ở cq1) Câu "lạ" có dấu hiệu nối tiếp nay qua Tầng 1 LLM; câu nối tiếp NGẦM không có dấu hiệu nào (vd sau câu về liêm chính
   học thuật hỏi "nếu vi phạm lần hai thì sao") vẫn xử lý như câu độc lập.
2. (Đã giảm ở cq1) Nhớ được "lúc nãy / đầu tiên / câu trả lời ở trên" trong phạm vi 12 lượt gần nhất; không nhớ chi tiết diễn đạt tự do
   ngoài phạm vi đó (tóm tắt nền chỉ là đoạn ngắn).
3. Cá nhân hóa (m5) mới ở bản thử; mở cho sinh viên thật cần chính sách dữ liệu được duyệt (Q7) và HTTPS (Q9).
4. Lưu trữ JSON phù hợp quy mô thử nghiệm; khi nhiều người dùng phải chuyển MongoDB (M4) và cache dùng chung khi chạy nhiều tiến trình.

**Hướng mở rộng (theo thứ tự đề xuất):** (1) bật LLM viết lại cho câu mơ hồ, đo trên log thật; (2) cá nhân hóa M5 khi chính sách được
duyệt; (3) tóm tắt **bất đồng bộ** chỉ khi log cho thấy phiên dài trên 8 lượt; (4) MongoDB và đồng bộ tài khoản với NEUAI (M4/M6).

---

## Phụ lục — ví dụ hội thoại thật (bản thử, có bộ nhớ)

| Lượt | Người dùng gõ | Hệ thống hiểu là | Trả lời (rút gọn) |
|---|---|---|---|
| 1 | Điểm chuẩn ngành Ngôn ngữ Anh năm 2024 | (câu độc lập) | 35.6 — tra bảng, 0 LLM |
| 2 | còn năm 2023 thì sao? | Điểm chuẩn ngành Ngôn ngữ Anh năm 2023 | 36.5 — tra bảng, 0 LLM |
| 3 | ngành đó học phí bao nhiêu? | ngành Ngôn ngữ Anh học phí bao nhiêu? | theo Quyết định học phí 2026–2027 |
| 4 | Thầy Nguyễn Trung Tuấn dạy môn gì? | (câu độc lập) | danh sách môn |
| 5 | cô ấy dạy môn gì? | (KHÔNG gán — danh xưng khác) | trả lời như câu độc lập, không nhầm sang thầy Tuấn |
| 6 | địa chỉ nhà riêng của thầy ấy | địa chỉ nhà riêng của thầy Nguyễn Trung Tuấn | **từ chối** (thông tin cá nhân) — chốt chặn vẫn hoạt động qua câu nối tiếp |
