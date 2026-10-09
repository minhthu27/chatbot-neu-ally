# M3 — Lịch sử phía server + giao diện đăng nhập + thống kê admin (08/10/2026)

Trạng thái: **XONG trên 8923/8924 — CHỜ NGƯỜI DÙNG #M3** (thử giao diện theo `docs/MEM_huong_dan_kiem_thu.md` mục 4.3).
Production (8018/8019 = bản G) không đổi. Duyệt 08/10: thẻ thống kê nhỏ trong admin (chỉ admin có khóa); hồ sơ / cá nhân hóa
(Q4, `/me/profile`, `/me/consent`) để M5; thư viện JS chép vào `frontend_dev/vendor/`, bỏ CDN.

## 1. Đã làm
| File | Nội dung |
|---|---|
| `auth_api.py` | `GET /me/conversations?limit=&before=` · `GET/PATCH/DELETE /me/conversations/<id>` · `DELETE /me/conversations` (xóa hết) · `GET /me/export` (tệp JSON đính kèm) · `DELETE /me` (nhập lại mật khẩu, 5 lần / 15 phút). Chỉ dữ liệu của user trong JWT; id của người khác / không có → **404**. Rate limit `/me/*` 60/phút/user (tách `/ask`). Xóa hội thoại / tài khoản → gọi hook bỏ trạng thái slot trong RAM (không còn làm ngữ cảnh). Audit: `delete_all`, `export`, `delete_account` (chỉ id). |
| `memory/store.py` | Đổi tên phiên, phản hồi vào tin (chỉ tin trả lời của chính user), xuất dữ liệu (không băm mật khẩu / token / IP), xóa tài khoản (user + refresh + hội thoại). **Sửa cách lưu M2** (xem mục 3): tin nhắn nối thêm vào `conv/<id>.messages.jsonl`, phiên ở `conv/<id>.sessions.json`; ghi đĩa ngoài khóa chung theo vé thứ tự từng người; dạng cũ tự chuyển. |
| `memory/state.py` | `StateCache.drop_where` (xóa có lock). |
| `memory/stats.py` (mới) | Thống kê CHỈ SỐ từ `MEMORY_DATA_DIR` (chỉ đọc): tài khoản, khóa tạm, phiên (tổng / 7 ngày), tin/ngày, % câu nối tiếp đã giải, p50/p95 độ trễ theo đường, refresh còn hạn, sự kiện bảo mật. Không email / câu hỏi / tiêu đề / id. |
| `admin_api.py` | `GET /admin/memory/stats` — X-API-Key bắt buộc; chưa đặt `API_AUTH_TOKEN` → 503 (không mở khi khóa rỗng). 8924 chạy thêm env `MEMORY_DATA_DIR`. |
| `api8018.py` | Hook `_mem_forget` (xóa slot + phiên RAM khi xóa hội thoại/tài khoản); `meta.message_id` cho người đăng nhập; `/feedback` có Bearer + `message_id` → ghi 👎 vào tin trong lịch sử. |
| `frontend_dev/chat.html` | Modal **Đăng nhập / Đăng ký** (2 ô đồng ý KHÔNG tick sẵn, link trang chính sách nháp). Access token chỉ trong biến JS, refresh trong `sessionStorage`; 401 → refresh 1 lần rồi gửi lại; refresh hỏng → về khách, KHÔNG tự gửi lại dưới tư cách khách. Đã đăng nhập: danh sách hội thoại từ server, mở lại (kèm 🔎), đổi tên, xóa, menu Tải dữ liệu · Xóa toàn bộ lịch sử · Đăng xuất · Đăng xuất mọi nơi · Xóa tài khoản. Khách: localStorage như cũ; câu nối tiếp → nút **Hỏi câu này** + **Đăng nhập**. Máy chủ tắt auth (`/me` 404) → giao diện như bản G (ô tên/email tự khai). Cảnh báo "sai API key" chỉ còn cho `/admin/`. |
| `frontend_dev/admin.html` | Tab **Thống kê đăng nhập** (thẻ số + bảng; mọi giá trị qua `escHtml`). |
| `frontend_dev/vendor/` (mới) | `marked-9.1.2.min.js`, `purify-3.1.6.min.js` — sha256 khớp cả cdnjs + jsdelivr + unpkg (`vendor/README.md`). `chat.html`, `admin.html` không còn gọi CDN (admin trước đây tải `marked` bản "mới nhất" không ghim). |
| `frontend_dev/chinh-sach-du-lieu.html` (mới), `docs/MEM_chinh_sach_du_lieu_NHAP.md` (mới) | Bản nháp Điều khoản + Chính sách dữ liệu — ghi rõ "chờ pháp chế / Ban CNTT duyệt" (Q7). |
| Test | `tests/test_me_api.py` (13), `tests/test_store.py` +4 (`TestM3Storage`); `security_auth.py` +12 ca M3; `load_auth.py`, `security_auth.py` đọc lịch sử qua `read_conv`. |

**Chống XSS trên `chat.html`** (điều kiện duyệt M2): tên / email người dùng → `textContent`; tiêu đề, id, lỗi, nguồn, 🔎 → `escHtml`
(thoát cả `"` `'` nên dùng được trong thuộc tính); câu trả lời → `marked` → DOMPurify (cả khi nạp lại từ server); câu hỏi → `escHtml`
rồi DOMPurify; chữ gợi ý câu đầy đủ → `textContent`. Rà tĩnh 11 chỗ `innerHTML`: đều thuộc các nhóm trên hoặc là SVG hằng số.

## 2. Kết quả kiểm thử
| Tiêu chí | Kết quả |
|---|---|
| Unit | **279/279 PASS** (262 sau M2 + 17 mới) |
| Cú pháp JS (`node --check` các khối `<script>`) | chat.html, admin.html OK |
| security_auth.sh | **46/46 PASS** (34 M2 + 12 M3: B đọc / đổi tên / xóa hội thoại của A → 404 ×3, A còn nguyên, danh sách B không có của A, không token → 401, xuất của B không chứa dữ liệu A / băm / token, tiêu đề chứa HTML lưu dạng dữ liệu, xóa hội thoại → ngữ cảnh mất theo, `/admin/memory/stats` không key / sai key / Bearer người dùng → 401 ×3, thống kê không có email / câu hỏi / id phiên) |
| Cờ TẮT (code M3, không `MEMORY_AUTH_ENABLE`) | `/auth/login`, `/me`, `/me/conversations` → 404 · must_pass **19/19** · hội thoại khách legacy **36/36 (75/75)** · verify_all **0 FAIL** · security_test 6/6 · giao diện tự về chế độ cũ (`/me` 404) |
| Cờ BẬT | must_pass **19/19** (×2) · hội thoại người đăng nhập **36/36** (×2) · khách `login_required` **36/36** (×2) · A/B bảng **84/84 (100%)** · readiness nganh 60/60, giangvien 115/115 · g2_e2e **9/9** · g1_scoped **8/8** · verify_all **0 FAIL** · security_test 6/6 · load_test ĐẠT · load_auth **10/10** (trước và sau đổi cách lưu) |
| Hồi quy 101 câu so `after_g2c` | BẬT (`after_m3on`) và TẮT (`after_m3off`): 0 lỗi · **0 câu đổi đường** · **0 câu đường 0-LLM đổi nội dung** · 41 / 39 câu khác chữ (đường LLM). 33 câu khác ở cả 2 lượt: 31 câu G2c cũng đã khác G2b (dao động sẵn có); #24 agent dao động "A01" ↔ "A01; D01; D09; D10" (lượt M2 ra lại "A01"); #89 cùng ý. **0 câu đúng→sai.** |
| Phát hiện (không do M3) | #88 "Ngôn ngữ Trung Quốc… 2024": lượt BẬT agent pandas **lộ dòng gỡ lỗi** ("Số dòng chứa 'Trung': 0 …") — nội dung vẫn đúng (không có ngành), nhưng lỗi "agent lộ bản in" (G2b) chưa hết hẳn. Chờ người dùng quyết có sửa trước demo không. |
| Độ trễ | Trong tiến trình như M2 (Bearer 0,08 ms). HTTP xen kẽ khách ↔ Bearer sau sửa cách lưu: tường p50 8,7 / **10,6 ms** (+1,9 ms ≤ 5 ms) — xem mục 3 |

## 3. Sửa trong M3 cho phần M2: ghi lịch sử làm chậm `/ask` có Bearer
Đo xen kẽ khách ↔ Bearer (23 câu 0-LLM × 3) lần đầu ở M3: thời gian tường p50 khách 12,7 ms / Bearer **30,7 ms** (+18 ms), dù thời gian
trong server bằng nhau. Nguyên nhân: M2 lưu cả lịch sử 1 người trong 1 file JSON và ghi lại nguyên file (kèm fsync) **trong khi giữ khóa
chung** — tài khoản thử đã có 748 tin (830 KB, ~25 ms/lần ghi) → `/ask` kế tiếp chờ khóa ở `ensure_session`. Lỗi tăng theo độ dài lịch sử
(lần đo ở M2 file còn nhỏ nên không lộ). Sửa: tin nhắn nối thêm (2 dòng/lượt), file phiên nhỏ; I/O ngoài khóa chung, theo vé thứ tự từng
người (thay đổi sau không bị bản cũ ghi đè); nạp: cùng `_id` lấy bản `_v` mới nhất, bỏ tin của phiên đã xóa, bỏ dòng dở dang. Sau sửa:
khách 8,7 ms / Bearer **10,6 ms** (+1,9 ms ≤ 5 ms). Có test: ghi đĩa chậm của user không chặn `ensure_session` (kể cả của chính user đó).

## 4. Lưu ý / bẫy mới
- 8924 phải chạy kèm `MEMORY_DATA_DIR` (cùng thư mục với 8923) thì thẻ thống kê mới có số.
- Khi deploy giao diện M3 (chỉ khi người dùng yêu cầu): chép `chat.html`, `admin.html`, `chinh-sach-du-lieu.html` **và thư mục `vendor/`**
  (`deploy_g.sh` hiện chỉ chép `frontend_dev/*.html`).
- `sessionStorage`: đóng tab là đăng xuất phía trình duyệt (refresh token còn trên server tới khi hết hạn 14 ngày / bị thu hồi).
- Không thử được trình duyệt tự động (cài trình duyệt headless phải ghi ra ngoài `~/chatbot_test`) → giao diện do người dùng thử (mục 4.3).
- Chưa mở cho sinh viên thật: cần HTTPS (Q9) + chính sách dữ liệu được duyệt (Q7).

## 5. Vòng sửa giao diện 09/10 (góp ý người dùng sau khi thử: 20/23 bước đạt)
| Góp ý | Xử lý |
|---|---|
| Bấm Enter không gửi mà xuống dòng | **Lỗi do M3**: khi thay khối "gửi câu hỏi" đã cắt mất đoạn gắn sự kiện (Enter, tự giãn ô nhập, ô tìm kiếm hội thoại, đóng sidebar khi đổi cỡ). Gắn lại; Enter gửi, Shift+Enter xuống dòng, không gửi khi bộ gõ tiếng Việt đang ghép chữ (`isComposing`). |
| F5: thoáng hiện lịch sử khách rồi mới ra hội thoại của tài khoản | Khi tab có phiên đăng nhập (refresh token trong sessionStorage), danh sách hiện "Đang tải…" tới khi khôi phục xong — không vẽ lịch sử localStorage của khách. |
| Giao diện đăng nhập theo mẫu NEU AI | Hộp đăng nhập hiện ngay khi mở trang (máy chủ bật đăng nhập, chưa đăng nhập, chưa chọn "khách" trong tab): tiêu đề + mô tả, nút (?) hướng dẫn, Tên đăng nhập (gõ mã SV không cần @ → tự thêm @st.neu.edu.vn), Mật khẩu, Đăng nhập, HOẶC, **Đăng nhập bằng Microsoft** (hiện nhưng chưa bấm được — chờ Ban CNTT cấp ứng dụng Azure AD, M6/Q13), **Tiếp tục với tư cách khách**; giữ Đăng ký (link "Chưa có tài khoản? Đăng ký"). Chữ tiếng Việt cho thống nhất với trang. |
| Ẩn chức năng Admin với khách / người chưa được phân quyền | `users.role` = student / staff / admin; `scripts/mem_set_role.py` đổi vai trò (thu hồi phiên cũ, audit `set_role`). Khi máy chủ bật đăng nhập: menu chỉ hiện **Admin** cho vai trò admin; `admin.html` ẩn toàn bộ nội dung tới khi xác minh (refresh → `/me` → `role == "admin"`), không đạt → màn "Cần đăng nhập" / "Không có quyền truy cập"; đăng nhập admin từ màn này tự quay lại trang quản trị; thanh trên hiện tên admin. Máy chủ tắt đăng nhập (production hiện tại) → như bản G. |
| Tài khoản `11236212@st.neu.edu.vn` làm admin | Đã tạo trong `data/memory_test` (tên hiển thị "Dang Minh Thu", vai trò admin) bằng script, mật khẩu qua stdin — không ghi vào file nào (chỉ có băm scrypt). Nên đổi mật khẩu khi dùng thật vì mật khẩu đã gửi qua khung chat. |
| Icon chuyên nghiệp hơn (bỏ kiểu 🔎) | Bộ icon nét đơn sắc dùng chung (`common.css` → `.ico .ico-<tên>`: search, scan, check-circle, shield-check, alert, lock, eye, eye-off, save, book, trash, help; màu theo chữ, đi qua DOMPurify được). Thay toàn bộ emoji màu trong `chat.html`, `admin.html` (~40 chỗ), trang chính sách; chỗ chỉ là chữ thuần (alert, placeholder, option, textContent) thì bỏ emoji/thay bằng "Lưu ý:". Giữ ký hiệu chữ ✓ ✗ ✕ →. |

**Giới hạn của chốt quyền admin:** chốt nằm ở giao diện (ẩn menu + chặn trang). Lớp chặn phía máy chủ của API quản trị vẫn là
`X-API-Key` như trước (script, `verify_all`, deploy dùng khóa này). Bắt buộc JWT vai trò admin cho cả API quản trị là thay đổi lớn hơn
(mọi endpoint admin + production 8019 + các script) — đề xuất làm sau demo nếu cần.
Kiểm: unit **280/280** (+1 `TestSetRole`); `node --check` các khối script chat.html / admin.html; API: tài khoản admin đăng nhập ra
`role=admin`; 8924 phục vụ đủ trang/CSS mới. Giao diện: người dùng thử theo `MEM_huong_dan_kiem_thu.md` mục 4.4.

## 6. Vòng sửa 2 (09/10): danh sách người dùng + phân vai trò, giao diện thống kê
| Việc | Chi tiết |
|---|---|
| Vai trò | Theo mẫu NEUAI: `student` (Sinh viên) · `elevated_student` (Sinh viên nâng cao) · `teacher` (Giảng viên) · `admin` (Quản trị viên); `staff` cũ = `teacher`. Hiện chỉ `admin` có quyền riêng; các vai trò khác là nhãn cho M5/M6. Trạng thái: `active` / `suspended` (khóa bởi admin) / `pending` (chờ duyệt — chưa dùng). |
| API (8923, `auth_api.py`) | `GET /admin/users` (tìm, lọc vai trò / trạng thái, phân trang 10/20/50/100, đếm theo nhóm) · `PATCH /admin/users/<id>` (`role` / `status`) · `POST /admin/users/bulk`. **Chặn phía máy chủ**: cần CẢ `X-API-Key` VÀ Bearer của tài khoản đang là admin (đọc lại vai trò từ kho mỗi request); không tự hạ quyền / tự khóa; luôn còn ≥ 1 admin hoạt động (kiểm trong khóa); đổi vai trò / khóa → `token_version`+1 + thu hồi refresh (bị đăng xuất ngay); khóa → bỏ trạng thái hội thoại RAM; audit `set_role` / `suspend` / `unsuspend` (actor = id admin). Không trả băm mật khẩu / token / đồng ý / nội dung chat. |
| Đăng nhập tài khoản bị khóa | Đúng mật khẩu → 403 "Tài khoản đã bị quản trị viên khóa…"; sai mật khẩu → vẫn lỗi chung (không lộ trạng thái). |
| Giao diện admin | Tab **Người dùng** theo mẫu (5 thẻ số có icon nền màu, bảng avatar / tên / email, ô vai trò, nhãn trạng thái, ngày tạo, nút Khóa / Mở khóa, chọn nhiều + thao tác hàng loạt, tìm / lọc, "Hiển thị a - b trong N kết quả", Số dòng, phân trang có "…"). Tab **Thống kê sử dụng** làm lại: thẻ số có icon, biểu đồ cột tin nhắn theo ngày, bảng độ trễ theo đường (tên tiếng Việt, ms / s), ô sự kiện bảo mật tô màu khi có rủi ro. Dữ liệu tài khoản vào trang bằng `textContent`. |
| Chính sách dữ liệu (nháp) | Bổ sung: quản trị viên xem danh sách tài khoản (email, tên, vai trò, trạng thái, ngày tạo) để phân quyền / khóa; không đọc nội dung hội thoại. |
| Kiểm | Unit **285/285** (+5 `TestAdminUsers`: quyền key + Bearer admin, 403 với tài khoản thường, tự đổi / admin cuối, khóa → đăng xuất + 403 khi đăng nhập, hàng loạt); thử API thật trên 8923 với tài khoản admin (đổi vai trò, khóa, mở khóa, 401 / 403, tự hạ quyền bị chặn); `security_auth` **46/46**; `node --check` admin.html. |

## 7. Gộp tab + deploy (09/10)
- Trang admin: 2 tab gộp thành **"Người dùng & thống kê"** (số liệu + bảng tài khoản ở trên, thống kê sử dụng ở dưới).
- `release_m3/` (35 file + `MANIFEST.sha256`) · `scripts/deploy_m3.sh` (mặc định auth TẮT; `ENABLE_AUTH=1` bật đăng nhập + nhớ ngữ cảnh,
  dữ liệu `data/memory_prod`; chép `chat.html`, `admin.html`, `chinh-sach-du-lieu.html`, `css/*`, `vendor/*` sang `frontend/`; kiểm `/me`
  404/401 sau restart) · `scripts/rollback_m3.sh` (code `release_g/`, giao diện từ bản sao lưu, cờ về như trước). `DRY_RUN` đạt cả 2 chế độ.
