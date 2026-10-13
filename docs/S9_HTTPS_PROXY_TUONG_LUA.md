# S9 — HTTPS + proxy + tường lửa cho NEU-Ally (soạn 12/10/2026, làm SAU demo, cần quyền sudo)

Người đọc: quản trị máy chủ có sudo (tài khoản `thaop06` có nhóm sudo nhưng cần mật khẩu; Claude không chạy các lệnh này).

## 1. Hiện trạng đã kiểm (12/10)
- 8018 (chatbot) và 8019 (admin + giao diện tĩnh) nghe ở `0.0.0.0` và **mở thẳng ra Internet** qua IP công khai 101.96.66.222
  (log 11–12/10: ~15 IP lạ dò quét TLS, `/health`). Trang chat ngoài mạng đang gọi thẳng `http://<host>:8018` và `:8019` (HTTP, không mã hóa —
  mật khẩu đăng nhập và token đi trần).
- Máy dùng chung nginx 1.24 (80/443) cho nhiều tên miền `*.neu.edu.vn`, chứng chỉ `/etc/nginx/ssl/fullchain.pem`.
  **Đã có** `chatts.neu.edu.vn` (HTTPS) → `proxy_pass http://127.0.0.1:8018` (chỉ API chatbot, chưa có giao diện / admin).
- Đợt y2030 đã sửa phía ứng dụng: sau proxy cục bộ, 8018 lấy IP thật từ `X-Real-IP` (chỉ khi kết nối đến từ 127.0.0.1;
  không tin `X-Forwarded-For` vì client tự thêm được) — trước đó mọi request qua chatts bị coi là "nội bộ" (eval:true được miễn rate limit, không ghi FAQ) và chung 1 hạn mức.
  Cấu hình chatts hiện có đã gửi `X-Real-IP $remote_addr`, không cần sửa. Proxy mới PHẢI có dòng này.

## 2. Mục tiêu
Người dùng chỉ vào `https://<tên miền>` (443). Cổng 8018/8019 chỉ nhận từ máy này (nginx) và mạng docker của NEUAI (172.30.0.0/16).

## 3. Các bước (sau demo, theo thứ tự)
1. **Chọn tên miền** cho giao diện: dùng luôn `chatts.neu.edu.vn` (đề xuất) hoặc tên mới (cần DNS trỏ 101.96.66.222).
2. **Giao diện gọi API cùng origin** (việc của Claude, đợt riêng, thử trên 8923/8924 trước): khi trang mở qua 443, `chatUrl` =
   `https://<tên miền>/api`, `adminUrl` = `https://<tên miền>` (hiện `defaultUrl(port)` trong `frontend*/chat.html`, `admin.html`
   ghép `:8018` / `:8019`). Lý do cần tiền tố `/api`: cả 8018 và 8019 đều có đường `/admin/*`.
3. **Sửa site nginx** (thay `location /` của chatts; giữ nguyên phần `ssl_*` và `add_header` hiện có):
   ```nginx
   # API chatbot (8018) — bỏ tiền tố /api
   location /api/ {
       proxy_pass http://127.0.0.1:8018/;
       proxy_set_header Host $host;
       proxy_set_header X-Real-IP $remote_addr;
       proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
       proxy_set_header X-Forwarded-Proto $scheme;
       proxy_http_version 1.1;
       proxy_set_header Connection '';
       proxy_buffering off;
       proxy_read_timeout 300s;
       client_max_body_size 2m;
   }
   # Giao diện + admin API (8019)
   location / {
       proxy_pass http://127.0.0.1:8019;
       proxy_set_header Host $host;
       proxy_set_header X-Real-IP $remote_addr;
       proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
       proxy_set_header X-Forwarded-Proto $scheme;
       proxy_read_timeout 3600s;          # job OCR / dựng index dài
       client_max_body_size 200m;         # tải tài liệu lên tab Tài liệu
   }
   ```
   NEUAI (`backend/src/services/agents/neu.agent.ts`) gọi thẳng `http://host.docker.internal:8018` (trong docker) hoặc
   `http://101.96.66.222:8018` (ngoài docker) — KHÔNG qua chatts. Trước khi đóng cổng ở bước 5 phải chắc NEUAI chạy kiểu docker
   (hoặc thầy đổi URL sang `https://<tên miền>/api`). Nếu còn ai dùng `chatts.neu.edu.vn/ask` (đường gốc) thì giữ thêm
   `location = /ask { proxy_pass http://127.0.0.1:8018; … }`.
   Kiểm rồi nạp lại (không gián đoạn các site khác): `sudo nginx -t && sudo systemctl reload nginx`.
4. **Thử** qua `https://<tên miền>/` (đăng nhập, hỏi, admin, tải tài liệu) — vẫn còn đường cũ `:8018/:8019` để quay lui.
5. **Đóng cổng trực tiếp** (chỉ sau khi bước 4 đạt; ưu tiên chặn ở tường lửa/NAT của trường cho cổng 8018, 8019 — nếu dùng ufw trên máy):
   ```bash
   sudo ufw status verbose                      # xem trước — nếu ufw đang TẮT, bật sẽ ảnh hưởng MỌI dịch vụ của máy: hỏi quản trị trước
   sudo ufw allow from 127.0.0.1 to any port 8018,8019 proto tcp
   sudo ufw allow from 172.30.0.0/16 to any port 8018 proto tcp     # docker NEUAI
   sudo ufw allow from 10.2.13.0/24 to any port 8018,8019 proto tcp # mạng nội bộ (SSH tunnel / thử)
   sudo ufw deny 8018/tcp
   sudo ufw deny 8019/tcp
   ```
   Cách không cần tường lửa (đổi ứng dụng, đợt riêng): cho 8018/8019 nghe `127.0.0.1` + IP bridge docker của NEUAI thay vì `0.0.0.0`.
6. Sau khi đóng cổng: bỏ cờ `MEMORY_REFRESH_COOKIE` sang bật (cookie `Secure` chỉ chạy được trên HTTPS), cập nhật C1/C2 và
   `docs/TICH_HOP_NEUAI.md` (URL mới).

## 4. Quay lui
Bước 3: khôi phục file site cũ (`sudo cp /etc/nginx/sites-available/chatts.neu.edu.vn.bak … && sudo nginx -t && sudo systemctl reload nginx`
— nhớ sao lưu trước khi sửa). Bước 5: `sudo ufw delete deny 8018/tcp`, `sudo ufw delete deny 8019/tcp`.
