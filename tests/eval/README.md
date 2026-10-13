# Đánh giá hồi quy (so trước / sau)

Chạy 101 câu `test_questions.csv` với `eval:true` (không ghi FAQ log, không dính rate limit
khi gọi từ IP nội bộ), lưu JSON, rồi so từng câu.

- Qua HTTP (server đang chạy, vd bản thử 8923):
  `python tests/eval/run_eval_http.py http://127.0.0.1:8923/ask out.json tests/eval/test_questions.csv`
- Trong tiến trình (code trên đĩa, không cần server):
  `.venv/bin/python tests/eval/run_eval_inproc.py out.json tests/eval/test_questions.csv`
- So sánh: `python tests/eval/compare.py tests/eval/baseline_20261005_n1.json out.json`
  (đánh dấu câu MỚI nói "không có thông tin" / hết "không có").

`baseline_20261005_n1.json` = code sau N1, TRƯỚC N1.5 (05/10). `subset_bang.csv` = 30 câu
đi nhánh bảng. Câu đi agent/RAG thay đổi giữa các lần chạy do LLM — phải đọc từng câu,
không chỉ đếm số câu khác.
