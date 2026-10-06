# Kết quả kiểm thử Giai đoạn B (06/10/2026) — bản thử 8923/8924

Cấu hình MỚI: code trên đĩa + `REGISTRY_PATH=data/staging/gdB/registry_gdB.json`.
Baseline: `baseline_20261006_noscale.json` (+ `_run2`, `_run3`, cùng code cũ, cùng tiến trình).
Kết quả cuối: `after_gdB6_final.json` (code cuối có B6). Các lần trước: `after_gdB_run{1,2,3}.json`, `after_gdB_final.json`.

## Tiêu chí

| # | Tiêu chí | Kết quả |
|---|---|---|
| 1 | Unit test | 107/107 OK (72 cũ + 35 mới) |
| 2 | Eval 101 câu | 0 câu đúng→sai do code; 0 lỗi; 0 lọt log; 0 chữ Hán; 297 s → 269 s |
| 3 | Câu bắt buộc (`must_pass.py`) | 13/13 PASS |
| 4 | Tải 10 câu song song (`load_test.py`) | ĐẠT: 0 lọt log, log server đủ 10 TRACE |
| 5 | Bảo mật (`security_test.sh`) | 6/6 PASS (401×4, 400, 429) |
| 6 | `verify_all.sh` trên 8923/8924 | 22 PASS, 0 FAIL, FAISS 4636 = 4636 |

## Eval 101 câu so với baseline (3 lần)

- Giống ít nhất 1 trong 3 lần baseline: 58 câu.
- Khác ở câu VỐN dao động trong baseline (23): 11 13 14 18 21 22 25 37 51 53 55 61 64 66 69 72 73 75 77 85 88 89 90.
- Khác ở câu ổn định (20) — phân loại:

| Loại | Câu | Bằng chứng |
|---|---|---|
| Tốt hơn (có chủ đích) | #15 (B5: Chuẩn, bỏ dòng hệ số, có ghi chú), #13/#18/#25 (B5), #53 (B4: sang RAG, trích quy chế), #48 (B1: đối chiếu với tài liệu) | trace `table_ops` / `path=rag` / `person_gap` |
| B6 đổi câu chữ, số liệu giữ nguyên | #1 #2 #3 #4 #6 #7 #8 #10 #17 | đường trực tiếp, so số từng câu |
| LLM diễn đạt khác | #19 #56 #63 #65 | cùng nội dung |
| Thứ tự bản ghi đổi sau restart | #39 #49 | có sẵn (thứ tự set theo tiến trình), nội dung y hệt |
| Agent/LLM dao động | #38 #70 #76 | A/B xen kẽ trong tiến trình: CŨ và MỚI cho cùng tập câu trả lời (16/16 câu agent × 3 lần); #70 code CŨ cũng nói "chưa có thông tin" 2/3 lần; #76 CŨ = MỚI = baseline 3/3 |

"Mới nói không có thông tin": #70, #76, #89 → đều là dao động (bằng chứng trên; #89 vốn dao động).

## Lưu ý dữ liệu (không sửa code)
- Năm 2024, EP14 (LSIC) có điểm Chuẩn 36.42 mà KHÔNG có `GhiChuHeSo` — dòng duy nhất > 30 năm đó → khả năng thiếu ghi chú nhân hệ số. Câu "ngành cao nhất 2024" đang trả EP14.
- 2019–2022 có 11–12 dòng Chuẩn > 30 không có `GhiChuHeSo` (thang cũ) → câu "cao nhất" các năm đó có thể trộn thang.
