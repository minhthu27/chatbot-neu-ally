# Thư viện JS chép cục bộ (M3, 08/10/2026) — không phụ thuộc CDN

| File | Phiên bản | Giấy phép | sha256 (đối chiếu khớp cdnjs + jsdelivr + unpkg) |
|---|---|---|---|
| `marked-9.1.2.min.js` | marked 9.1.2 | MIT | `b512fc2e8b2d42a00871a5eac88925e4f72bb0696a35050aaaa8c2216225e5b8` |
| `purify-3.1.6.min.js` | DOMPurify 3.1.6 | Apache-2.0 / MPL-2.0 | `c0845096a7c4a6741f362ac506c94c1c7d27dc603bcc1bf64a587f76f2dbe3a1` |

Kiểm lại: `sha256sum frontend_dev/vendor/*.js`. Đổi phiên bản = tải bản mới, đối chiếu hash ≥ 2 CDN, cập nhật bảng này.
Khi deploy giao diện: chép cả thư mục `vendor/` sang `frontend/`.
