# S9 — HTTPS + tường lửa cho NEU-Ally (HOÃN — cập nhật 13/10/2026)

Người đọc: người dùng (minhthu27) và quản trị máy có sudo. Claude không chạy lệnh sudo.

## QUYẾT ĐỊNH 13/10: HOÃN phần tên miền / HTTPS / tường lửa
Người dùng chốt: chưa cần tên miền ở thời điểm hiện tại → **giữ nguyên như đang chạy** (8018/8019 mở như cũ, `chatts.neu.edu.vn` không
đổi, hệ thống của thầy không bị tác động). Bảo vệ hiện có nằm ở tầng ứng dụng (mục 2). KHÔNG đóng riêng cổng 8019/8018 khi chưa có
site HTTPS thay thế — người dùng ngoài mạng đang vào giao diện qua `:8019` và gọi `:8018`, đóng là mất truy cập. Các bước ở mục 3 để
dành cho khi có tên miền + người có sudo.

## 0. Nguyên tắc (người dùng chốt 13/10)
Hệ thống của thầy gọi API 8018 phải chạy **y như cũ, không đổi gì phía thầy**. Vì vậy:
- KHÔNG sửa site nginx `chatts.neu.edu.vn` đang chạy, KHÔNG đổi cổng / địa chỉ nghe của 8018.
- Mọi thay đổi chỉ là THÊM (site nginx mới, luật cho phép trước luật chặn), làm theo từng bước, mỗi bước có quay lui.
- Chưa chặn cổng 8018 từ Internet cho tới khi có bằng chứng không ai bên thầy còn gọi qua IP công khai.

## 1. Hiện trạng đã kiểm (12–13/10)
- 8018 (chatbot) và 8019 (admin + giao diện tĩnh) nghe `0.0.0.0`, mở ra Internet qua IP công khai 101.96.66.222 (log 11–12/10:
  ~15 IP lạ dò quét). Trang chat ngoài mạng gọi thẳng `http://<host>:8018` / `:8019` (HTTP — mật khẩu và token đi trần).
- **Ai đang gọi 8018** (đếm `POST /ask` trong mọi log 8018): 127.0.0.1 (thử nghiệm cục bộ + proxy chatts), trình duyệt người dùng
  ngoài mạng (14.x), **172.30.2.2 / .3 / .4 — mạng docker trên chính máy này** (bridge `172.30.2.1`), đúng đường
  `http://host.docker.internal:8018` trong `NEUAI/backend/src/services/agents/neu.agent.ts`. Không thấy NEUAI gọi qua IP công khai
  (`101.96.66.222:8018` là nhánh dự phòng trong code của thầy).
- nginx chung 1.24 (80/443, chứng chỉ `/etc/nginx/ssl/fullchain.pem`); `chatts.neu.edu.vn` (HTTPS) → `127.0.0.1:8018`, gửi sẵn
  `X-Real-IP`. Từ y2030, 8018 lấy IP thật từ `X-Real-IP` khi request đến từ 127.0.0.1 (không tin `X-Forwarded-For`).

## 2. Đã làm ở tầng ứng dụng (không sudo, không ảnh hưởng thầy)
Đăng nhập + JWT, API quản trị cần `X-API-Key` (+ Bearer admin cho `/admin/users*`), rate limit theo IP / theo người dùng NEUAI,
khóa tài khoản sau 5 lần sai, chặn câu bẻ khóa / PII, IP thật sau proxy (y2030). Các IP quét chỉ nhận 404/400.

## 3. Các bước (sau demo, cần sudo — làm lần lượt, dừng ở bước nào cũng được)
**Bước 1 — Site HTTPS MỚI cho giao diện (chỉ THÊM, không đụng chatts).** Tên miền mới (đề xuất `neually.neu.edu.vn`, nhờ Phòng CNTT trỏ
DNS về 101.96.66.222; chứng chỉ `*.neu.edu.vn` hiện có dùng được nếu là wildcard). File mới `/etc/nginx/sites-available/neually.neu.edu.vn`:
```nginx
server {
    listen 443 ssl;
    server_name neually.neu.edu.vn;
    ssl_certificate     /etc/nginx/ssl/fullchain.pem;
    ssl_certificate_key /etc/nginx/ssl/mykey_web.pem;      # như các site khác trên máy
    location /api/ {                                       # API chatbot 8018 (bỏ tiền tố /api — 8018 và 8019 cùng có /admin/*)
        proxy_pass http://127.0.0.1:8018/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;           # BẮT BUỘC (8018 lấy IP thật từ đây)
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_http_version 1.1; proxy_set_header Connection ''; proxy_buffering off;
        proxy_read_timeout 300s; client_max_body_size 2m;
    }
    location / {                                           # giao diện + admin API 8019
        proxy_pass http://127.0.0.1:8019;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s; client_max_body_size 200m;
    }
}
```
`sudo ln -s ../sites-available/neually.neu.edu.vn /etc/nginx/sites-enabled/ && sudo nginx -t && sudo systemctl reload nginx`
(reload không ngắt các site khác; `nginx -t` lỗi thì KHÔNG reload). Quay lui: xóa symlink rồi reload.
Kèm 1 đợt nhỏ phía Claude (thử 8923/8924 trước): trang mở qua 443 thì `chatUrl = https://<miền>/api`, `adminUrl = https://<miền>`;
mở qua `:8019` như cũ thì không đổi gì.

**Bước 2 — Quan sát 1–2 tuần.** Người dùng mới vào HTTPS; đường cũ `:8018/:8019` vẫn chạy. Theo dõi log 8018: IP nào còn gọi thẳng
cổng 8018 từ ngoài (ngoài 127.0.0.1 và 172.30.x).

**Bước 3 — Thu hẹp cổng 8019 trước (không liên quan thầy).** 8019 chỉ phục vụ giao diện/admin của mình. Ưu tiên chặn ở tường lửa của
trường (NAT 101.96.66.222:8019); nếu dùng ufw trên máy: hỏi quản trị trước (`sudo ufw status verbose` — nếu ufw đang TẮT, bật lên
ảnh hưởng MỌI dịch vụ của máy, KHÔNG tự bật), rồi:
```bash
sudo ufw allow from 127.0.0.1 to any port 8019 proto tcp
sudo ufw allow from 10.2.13.0/24 to any port 8019 proto tcp      # mạng nội bộ / SSH tunnel
sudo ufw deny 8019/tcp
```

**Bước 4 — Cổng 8018: CHỈ khi bước 2 cho thấy không còn ai bên ngoài gọi thẳng** (và hỏi thầy NEUAI có chạy kiểu ngoài docker không).
Luật CHO PHÉP đặt TRƯỚC luật chặn để NEUAI (docker) không bị ảnh hưởng:
```bash
sudo ufw allow from 127.0.0.1 to any port 8018 proto tcp
sudo ufw allow from 172.30.0.0/16 to any port 8018 proto tcp     # docker NEUAI (host.docker.internal)
sudo ufw allow from 10.2.13.0/24 to any port 8018 proto tcp
sudo ufw deny 8018/tcp
```
Kiểm ngay: smoke NEUAI (`node integration/neuai/smoke_test.mjs`), hỏi thử trên giao diện thầy. Có vấn đề: `sudo ufw delete deny 8018/tcp`.
Lưu ý: luật ufw cho cổng do docker publish có thể bị docker bỏ qua; 8018 là tiến trình trên máy (không phải container) nên ufw áp dụng.

## 4. Nếu chưa có sudo / chưa có tên miền
Giữ nguyên như hiện tại — hệ thống của thầy không bị tác động. Rủi ro còn lại: HTTP không mã hóa khi người dùng ngoài mạng đăng nhập
qua `:8019` → hạn chế cho sinh viên đăng nhập thật cho tới khi có bước 1 (đã ghi ở Q7/Q9).
