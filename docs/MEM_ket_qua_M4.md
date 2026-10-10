# M4 — Kho MongoDB cho tài khoản / lịch sử hội thoại (10/10/2026)

Trạng thái: **XONG trên dev 8923/8924, CHỈ là tùy chọn** (`MEMORY_STORE=mongo`). **Production vẫn JSON** (`data/memory_prod`) —
chưa có release / deploy cho M4; chuyển production sang Mongo là quyết định của người dùng (xem mục 5).
Mongo dùng: `MONGODB_URI` trong `.env` (cluster Atlas CỦA NGƯỜI DÙNG, không phải của thầy), DB **`neually_test`**. Không tạo
user / quyền Mongo nào; tài khoản Mongo không có quyền `dropDatabase` (bài test dọn bằng xóa từng collection).

## 1. Đã làm
| File | Nội dung |
|---|---|
| `memory/mongo_store.py` (mới) | `MongoMemoryStore` — cùng interface công khai với `JsonMemoryStore` (users, refresh token, audit, phiên, tin, phản hồi, xuất, xóa tài khoản, dọn quá hạn, `_lock` mà `memory/auth.py` dùng). Collection `users · refresh_tokens · audit · chat_sessions · messages` (tên trường giữ nguyên schema 6.1). Index: `email` unique; `(auth_provider, external_id)` unique partial; `chat_sessions {user_id, updated_ts}`; `messages {session_id, created_ts}` + `{user_id, created_ts}`; `refresh_tokens token_hash` unique + `user_id` + `family_id`; `audit ts/actor/target`; **TTL** trên `_ttl` cho phiên, tin, refresh, audit. `ping()` chỉ trả được/không, không in URI |
| `memory/store_factory.py` (mới) | `open_store()` chọn theo `MEMORY_STORE=json` (mặc định) \| `mongo` (`MONGO_DB`, mặc định `neually_test`) — auth_api, script, test đều mở ĐÚNG kho máy chủ đang dùng |
| `auth_api.py` | mở kho qua `open_store`; Mongo không kết nối được → `/auth/*` 503 "Dịch vụ tài khoản tạm thời gián đoạn" (thử lại sau 30 s, không chờ 5 s mỗi request); lỗi kho trong request `/auth/*`, `/me*`, `/admin/users*` → 503 JSON; `/ask` có Bearer khi kho lỗi → 401 (trang tự về chế độ khách), **khách không bị ảnh hưởng** |
| `memory/stats.py` | tách phần tính chỉ số (`_aggregate`) dùng chung; nguồn Mongo `compute_stats_mongo` (projection chỉ trường số liệu — không nội dung / email / tiêu đề). 8924 cần cùng `MEMORY_STORE=mongo` |
| `scripts/mem_json_to_mongo.py` (mới) | chuyển JSON → Mongo: mặc định XEM TRƯỚC, `--apply` mới ghi; upsert theo `_id` (audit theo băm nội dung) → chạy lại không nhân đôi; email trùng khác `_id` → bỏ qua + báo; chỉ in số lượng |
| `scripts/mem_create_test_user.py`, `scripts/mem_set_role.py` | dùng `open_store` (với Mongo không cần `MEMORY_DATA_DIR`) |
| `tests/test_store_contract.py` (mới) | **hợp đồng chung** 10 ca chạy cho CẢ HAI kho: JSON luôn chạy; Mongo khi `MEMORY_TEST_MONGO=1` (DB `neually_unittest`, xóa collection khi xong) |
| `tests/eval/security_auth.py`, `tests/eval/load_auth.py` | đọc lịch sử / audit / tài khoản qua kho đang dùng (trước: đọc thẳng file JSON); chờ bộ ghi nền theo vòng (Mongo từ xa mất vài giây) |
| `requirements.txt` | `pymongo==4.18.3`, `dnspython==2.9.0` (cài bằng `.venv/bin/python -m pip`). Chỉ import khi `MEMORY_STORE=mongo` |

Sao lưu: `auth_api.py.before_m4`, `memory/stats.py.before_m4`, `admin_api.py.before_m4` (không đổi), `requirements.txt.before_m4`,
`scripts/mem_{create_test_user,set_role}.py.before_m4`, `tests/eval/{security_auth,load_auth}.py.before_m4`.

## 2. Độ trễ — vì sao /ask không chậm đi
Atlas cách máy chủ **~28 ms / lượt đi-về** (ping p50 28,0 ms). Thiết kế để đường `/ask` không chờ DB:
- **user** (kiểm Bearer mỗi request): cache RAM ghi xuyên; < 5 s dùng luôn; 5–300 s trả bản cache NGAY và nạp lại ở nền
  (stale-while-revalidate); > 300 s mới đọc DB. Đăng xuất mọi nơi / đổi mật khẩu / admin khóa / đổi vai trò qua máy chủ có hiệu lực
  NGAY (ghi xuyên); qua script ở tiến trình khác: từ request thứ 2 sau ≥ 5 s.
- **phiên**: nạp 1 lần / người; `ensure_session` chỉ RAM; lượt hỏi–đáp ghi bằng **bộ ghi nền** (~65 ms, ngoài đường /ask).
- **refresh / đăng nhập / audit**: gọi DB trực tiếp (không ở /ask) — đăng nhập chậm thêm ~0,1 s, chấp nhận được.

| Đo trong tiến trình (p50) | JSON | Mongo |
|---|---|---|
| get_user (cache) | 0,023 ms | 0,014 ms |
| get_user (đọc DB) | — | 28,6 ms (chỉ khi cache > 300 s) |
| ensure_session (phiên có sẵn) | 0,010 ms | 0,012 ms |
| append_turn (bộ ghi nền) | 0,6 ms | 64,7 ms |

`m2_latency` phần 2 (23 câu 0-LLM × 3, tường p50 / p95): **Mongo khách 8,6 / 32,2 ms · Bearer 9,7 / 25,7 ms**; JSON (q1) khách 9,3 /
33,5 · Bearer 11,3 / 28,9 → **không tăng** (yêu cầu ≤ +5 ms).

## 3. Kết quả kiểm thử (dev 8923/8924, `MEMORY_STORE=mongo MONGO_DB=neually_test`, dữ liệu `memory_test` đã chuyển sang)
| Kiểm | Kết quả |
|---|---|
| Chuyển JSON → Mongo (`memory_test`: 20 tài khoản, 181 refresh, 150 audit, 530 phiên, 1780 tin) | **khớp đủ**; chạy `--apply` lần 2: 0 bản ghi mới (idempotent) |
| Unit (JSON) | **342/342** (10 ca Mongo bỏ qua khi không đặt cờ) |
| Hợp đồng kho với Mongo thật (`MEMORY_TEST_MONGO=1`) | **19/19** (gồm đua refresh 1 lần thắng, 8 lượt song song cùng phiên, xóa phiên không bị lượt ghi muộn tái tạo, cache stale-while-revalidate) |
| must_pass | 19/19 |
| Hội thoại 45 — đăng nhập / khách login_required / NEUAI | **45/45 · 105/105** mỗi chế độ |
| 101 câu (so `after_q1_20261010_run2.json`) | **0 đổi đường · 0 câu 0-LLM đổi nội dung · 0 lỗi · 0 lộ gỡ lỗi** |
| security_auth | **52/52** (IDOR phiên, lịch sử ghi đúng người, audit, refresh dùng lại → thu hồi họ, đổi mật khẩu, khóa JWT riêng…) |
| security_test · verify_all · load_auth · smoke NEUAI | 6/6 · 0 FAIL · **10/10** (10 người song song, lịch sử đủ, đúng người) · ĐẠT |
| Thống kê admin (8924 đọc Mongo) | `store: mongo`, 20 tài khoản, 618 phiên, 1092 lượt hỏi, sự kiện bảo mật đủ loại |
| Bộ ghi nền | 0 lỗi trong cả lượt chạy |
| Mongo mất kết nối (cổng tạm 8925, URI trỏ cổng đóng) | `/auth/login` 503 (lần đầu chờ 5 s, các lần sau ~10 ms); khách `/ask` 200 bình thường; Bearer 401; log không có URI |
| Quay lại JSON (cấu hình như production) | security_auth 52/52 · hội thoại đăng nhập 45/45 (mục 3b) |

## 3b. Đường JSON sau M4
Dev 8923/8924 đã trả về JSON (cấu hình như production; code có M4): **security_auth 52/52**, **hội thoại đăng nhập 45/45 ·
105/105**, unit 342/342 → đường JSON không hồi quy. Code M4 KHÔNG nằm trong `release_q1/` (production hiện chạy q1): lần
deploy kế tiếp phải kèm `auth_api.py`, `memory/stats.py`, `memory/store_factory.py`, `memory/mongo_store.py` (pymongo đã có trong .venv).

## 4. Giới hạn / lưu ý
- 1 tiến trình ghi (8018 / 8923) như JSON store: `_lock` là khóa trong tiến trình; chạy nhiều worker ghi cùng DB cần chuyển các
  thao tác đọc–kiểm–ghi (admin_update "luôn còn ≥ 1 admin", change_password) sang transaction Mongo.
- `_id` là chuỗi 24 hex (không ObjectId) và `expires_at` là số epoch (+ `_ttl` Date cho TTL) — khác thiết kế 6.1 ở kiểu dữ liệu,
  giữ để chuyển 1-1 và không đổi API. Khi đồng bộ với `chats` của NEUAI cần ánh xạ kiểu.
- Index TTL của Mongo xóa ~60 s/lần; `purge_expired` của bộ ghi nền (1 giờ/lần) dọn ngay cùng tiêu chí.
- DB `neually_test` hiện chứa bản sao dữ liệu `memory_test` (tài khoản thử, hội thoại thử). Dev 8923/8924 đã trả về JSON sau kiểm
  thử, nên từ giờ hai kho sẽ lệch nhau — muốn thử lại Mongo thì chạy lại `mem_json_to_mongo.py --apply` (idempotent).

## 5. Chạy bản thử với Mongo / đưa production lên Mongo (người dùng quyết)
```bash
# bản thử
MEMORY_STORE=mongo MONGO_DB=neually_test MEMORY_ENABLE=1 MEMORY_AUTH_ENABLE=1 MEMORY_DATA_DIR=$PWD/data/memory_test \
  MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST API_PORT=8923 REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json \
  nohup .venv/bin/python api8018.py > logs/api8923_dev.<đợt>.log 2>&1 &
MEMORY_STORE=mongo MONGO_DB=neually_test MEMORY_DATA_DIR=$PWD/data/memory_test FRONTEND_DIR=frontend_dev ADMIN_API_PORT=8924 \
  API8018_BASE_URL=http://127.0.0.1:8923 nohup .venv/bin/python admin_api.py > logs/admin8924_dev.<đợt>.log 2>&1 &
MEMORY_TEST_MONGO=1 .venv/bin/python -m unittest tests.test_store_contract      # hợp đồng kho với Mongo thật
```
Production (chưa làm — đề xuất SAU demo): `MEMORY_DATA_DIR=$PWD/data/memory_prod MONGO_DB=neually_prod python
scripts/mem_json_to_mongo.py` (xem trước) → `--apply` → release + deploy script khởi động 8018/8019 với `MEMORY_STORE=mongo
MONGO_DB=neually_prod`; rollback = bỏ biến `MEMORY_STORE` (JSON cũ vẫn nguyên, nhưng lịch sử ghi trong lúc chạy Mongo không có ở JSON).
Trước khi dùng thật: Atlas đặt Network Access chỉ cho IP máy chủ, tài khoản Mongo quyền `readWrite` trên đúng DB đó.
