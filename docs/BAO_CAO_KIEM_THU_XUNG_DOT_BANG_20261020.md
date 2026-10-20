# Báo cáo kiểm thử: luồng nạp bảng có cấu trúc so với Hình 3.10 (20/10/2026)

Môi trường: bản sao cô lập `staging/xdbang/` (chatbot thử :8927, admin thử :8928). Không dùng 8018/8019/8923/8924/8926. Script: `staging/xdbang/kiem_thu/k1.py … k3.py`. Dữ liệu: `thu_nghiem/du_lieu_thay_doi/test_giangvien_change.csv` (1006 dòng, 21 cột).

## Kết luận
Luồng chạy được từ đầu đến cuối, cả với bảng đã có lẫn bảng mới. Sơ đồ khớp hệ thống ở các bước chính. Có 3 điểm lệch cần biết, trong đó 1 lỗi thật (mất số 0 đầu).

## Kết quả theo kịch bản
| KB | Nội dung | Kết quả |
|---|---|---|
| K1 | File giangvien_change nạp vào `giangvien` (khóa `email`) | Phân nhóm: **0 mới / 1003 trùng / 3 thay đổi** (khác ước tính thô 997 thay đổi: sau chuẩn hóa chỉ còn 3). 10 cảnh báo chéo. Apply lúc chưa kiểm tra sẵn sàng: **409**. Readiness đạt 113/113 (100%). Apply: ghi 1055 dòng, sao lưu `.bak`, nhật ký có sự kiện, reload gọi **8927**. `giu_moi` / `giu_ca_2` / `giu_cu` hoạt động đúng; `giu_ca_2` cho dòng cũ `valid_to` = 2026-10-20 và dòng mới `valid_from` = 2026-10-20 (trùng khóa). Khôi phục từ backup: bảng thử trở về đúng bản production (sha256 trùng). |
| K2 | Cùng file, tên mới `giangvien_thu` | Không `force_new`: **tự gộp vào `giangvien`** (tỉ lệ cột 1.0), đúng như dự đoán. `force_new` thiếu khóa: lỗi "bảng MỚI cần chỉ định khóa chính". `force_new` + `email`: **1006 dòng mới**, chưa đối chiếu chéo (đúng sơ đồ). Readiness với metadata rỗng: chưa đạt (thiếu 5 mục). Có metadata: đạt 120/120. Apply: tạo CSV + mục registry, chatbot thử nạp lại. |
| K3 | Bảng mới khác hẳn `phongban_thu` (5 dòng, khóa `ma`) | Phân tích, readiness, apply đều đạt. Chatbot thử trả lời từ bảng mới (citation `phongban_thu.csv`, pk `PB002`). |
| K4a | Nạp lại phiên bản sửa | 1 mới, 2 trùng, 2 thay đổi (`dien_thoai`, `ten_phong` hoa/thường khác); dòng vắng trong file mới **không bị xóa**. |
| K4b | Khóa trùng ngay trong file | Có cảnh báo khóa; readiness **chặn** ở mục `pk_unique`. |

## Đối chiếu Hình 3.10
Khớp: xem trước, chuẩn hóa + gán khóa, so khớp 3 nhóm, đối chiếu chéo (chỉ dòng mới/thay đổi, có corpus), quyết định từng dòng thay đổi, dòng mới tự thêm, kiểm tra sẵn sàng chặn Áp dụng, sao lưu, nhật ký, reload, khôi phục.

## Điểm lệch / lỗi phát hiện (chưa sửa code)
1. **Mất số 0 đầu khi nạp bảng mới (lỗi thật).** Ở bước phân tích, file staging đã đúng (`0912345678`), nhưng khi Áp dụng `structured_data_pipeline.py:322` đọc lại staging bằng `pd.read_csv(staging_path)` không ép kiểu nên thành `912345678`. Ảnh hưởng số điện thoại / mã có số 0 đầu ở bảng mới. Gợi ý: đọc lại với `dtype=str` hoặc theo `column_dtypes`. Chưa xác minh với bảng đã có.
2. **Đối chiếu chéo với RAG có thể báo "không có cảnh báo" sai.** Ở bước kiểm tra chéo lại (K2), LLM báo lỗi "length limit reached" (512 token) nhưng kết quả vẫn là "Không có cảnh báo chéo". Người dùng không biết bước đã lỗi. Gợi ý: tăng giới hạn token hoặc báo lỗi rõ ra giao diện.
3. **Sơ đồ ghi "xem cả danh sách", thực tế dòng thay đổi ít hơn dự kiến.** Số liệu thật phụ thuộc chuẩn hóa; với file này chỉ 3 dòng, nên cảnh báo chéo cũng chỉ liên quan 3 dòng.
Ngoài ra: khóa `email` của production có 1 khóa trùng (48 dòng trống email); hệ thống đã cảnh báo, và so khớp chỉ xét dòng đầu mỗi khóa trùng.

## Bằng chứng không ảnh hưởng production
- Mọi 37 file baseline (registry, general_config, CSV bảng, log JSONL) giữ nguyên sha256 sau kiểm thử (`staging/xdbang/BASELINE_prod_truoc.sha256`).
- Log quyết định production vẫn 2169 dòng; không có file backup/phân tích mới trong thư mục production.
- `git status` giữ nguyên danh sách file đã sửa từ trước; PID 8018/8019/8923/8924/8926 không đổi.
- Giới hạn: bước chéo LLM của K1 chạy trên 3 dòng thay đổi thật, không phải 1006 dòng; chưa thử với bảng `nganh` (`test_nganh_change.csv`).

## Cập nhật: bản vá đã viết trên staging (chưa đưa lên production)
Vá tại `staging/xdbang/` (bản gốc: `*.before_vabang`; toàn bộ thay đổi: `staging/xdbang/vabang.patch`). Production 8018/8019 chưa đổi file nào.

| Lỗi | Cách vá | Kiểm chứng |
|---|---|---|
| 1. Mất số 0 đầu khi Áp dụng bảng mới | `scd.doc_staging_df()` đọc lại staging dạng chuỗi, ép theo `column_dtypes` (registry hoặc metadata vừa khai), cột còn lại chỉ đổi số khi mọi giá trị là số và không có số 0 đầu; dùng ở apply và recheck (`structured_data_pipeline.py`) | Bảng mới `phongban_thu2`: 5/5 số điện thoại giữ `0…`; nạp lại v2 vẫn phân đúng 1 mới/2 trùng/2 thay đổi |
| 2. Cảnh báo chéo trống sai khi LLM lỗi | Nâng trần token riêng cho bước trích xuất (512 → 2048, `bind(max_tokens)`), gom lỗi LLM và trả `canh_bao_he_thong` ra kết quả phân tích/kiểm tra chéo; giao diện hiện banner đỏ | Hết lỗi "length limit reached"; test đơn vị cho tóm tắt lỗi |
| 3. (mới phát hiện) Bảng mới không map được thuộc tính văn bản → cột vì kiểm tra chéo không nhận nhãn cột | `recheck-cross-rag` nhận thêm `column_labels` (giao diện đã gửi `meta.column_labels`); nếu vẫn không map được cái nào thì báo "chưa khai nhãn cột" | Bảng mini 9 dòng: không nhãn → báo thiếu nhãn (0 cảnh báo); có nhãn → **10 cảnh báo chéo**, giống bảng `giangvien` |

Hồi quy: K1 (giangvien_change → giangvien) cho kết quả y hệt (0/1003/3, readiness 100%, `giu_moi`/`giu_ca_2`/`giu_cu` đúng, `mobile`, `dob` không đổi định dạng); 43 test đơn vị trong staging đều đạt (gồm `tests/test_vabang.py` mới 6 test).
Lưu ý: nâng trần token và gọi LLM thật khiến kiểm tra chéo cả 1006 dòng lâu hơn nhiều (>10 phút) so với trước (trước đó LLM lỗi nên trả về rất nhanh) — nên kiểm tra chéo bảng lớn theo từng phần hoặc chạy nền.
Triển khai: sau khi duyệt, cần chép 4 file lên production và restart admin (8019) — người dùng tự chạy; chưa có script deploy cho đợt này.
