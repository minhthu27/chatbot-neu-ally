# A/B — Bảng có cấu trúc vs "gộp bảng ngành vào RAG" (08/10/2026)

**Câu hỏi của người dùng:** tách bảng riêng mà vẫn sai, có nên gộp hết bảng vào dữ liệu phi cấu trúc (RAG) không?
**Trạng thái:** đã đo xong — **CHỜ NGƯỜI DÙNG duyệt** trước khi làm G2b.

## 1. Cách đo
- Tiến trình riêng (`import api8018`, Flask test client, `eval:true`), registry staging. KHÔNG sửa code / dữ liệu / registry / FAISS
  trên đĩa, không ghi FAQ, không đụng 8018/8019/8923. Script: `tests/eval/ab_table_vs_rag.py`; chấm lại: `tests/eval/ab_regrade.py`.
- **A** = bảng có cấu trúc, code hiện tại (không vá). **B** = "gộp vào RAG": 1.313 dòng `nganh.csv` → 148 chunk bảng markdown
  (mỗi mã ngành 1 bảng, ≤ 14 dòng/chunk, có tiêu đề tên ngành + mọi tên theo năm), embed bằng đúng model đang dùng, thêm vào index
  trong RAM; ép đi RAG (matcher không khớp, router → rag); RAG giữ nguyên mọi cải tiến L0b. **A′** = A + vá tách dấu câu của
  matcher — **chỉ là mô phỏng**, không phải code.
- 42 câu × 3 đường × 2 lượt (thứ tự xen kẽ) = 252 lượt hỏi; bộ câu `tests/eval/ab_nganh_cases.json` sinh từ CSV (nhóm 1–5 chỉ dùng
  ngành tên không dấu câu, không trùng tên giữa các mã) + 12 câu tên khó bắt buộc.
- **Đáp án = pandas trên CSV** (Manganh, Tennganh, Nam, LoaiXetTuyen, Diemchuan, GhiChuHeSo). ĐẠT = có ĐỦ mọi điểm mong đợi, KHÔNG có
  điểm nào ngoài tập mong đợi, đúng thực thể, không lộ log. Max/min: đúng ngành + đúng điểm, không nêu điểm vượt cực trị.
  Từng câu lưu expected/actual trong `tests/eval/ab_table_vs_rag_20261008.json`.
- Bộ chấm đã được soát tay; 3 lỗi của bộ chấm/đề đã sửa trước khi chốt số (số cuối câu "27.2.", "**40** sinh viên" là chỉ tiêu,
  số trong mã "EP12"; câu DSEB 2024 không nêu phương thức → đáp án phải gồm mọi phương thức).

## 2. Kết quả
| Nhóm (12 lượt/nhóm, tên khó 24) | A (bảng, hiện tại) | B (gộp vào RAG) | A′ (A + vá dấu câu, mô phỏng) |
|---|---|---|---|
| 1. Tra 1 điểm | **100%** | **100%** | 100% |
| 2. Nhiều năm ("từ năm X đến năm Y") | **0%** | **100%** | 0% |
| 3. Nhiều phương thức | **100%** | 67% | 100% |
| 4. So sánh 2–3 ngành | 33% | **83%** | 42% |
| 5. Max/min | **100%** | **0%** | 100% |
| 6. Tên khó (ngoặc, &, /, -, bí danh, đổi tên) | 54% | **88%** | 83% |
| **Tổng** | 63% (53/84) | 75% (63/84) | 73% (61/84) |

| | A | B | A′ |
|---|---|---|---|
| Độ trễ p50 / p95 | **0,17 s** / 26,5 s | 2,1 s / 4,0 s | 0,17 s / 17,4 s |
| LLM / câu (TB) · câu 0-LLM | 1,32 · 52/84 | 0,98 · 2/84 | 0,92 · 58/84 |
| Kiểu lỗi chính | thiếu dòng 29, thừa dòng 20, "chưa có dữ liệu" 11, sai thực thể 6, lộ log 2 | thiếu dòng 16, sai thực thể/cực trị 14, "chưa có dữ liệu" 8, thừa/gán sai dòng 5 | thiếu 23, thừa 13, "chưa có" 10 |

**A theo đường đi thực tế:** trả trực tiếp từ bảng (0 LLM) 30/48 đúng — 24/24 lượt trượt ở nhóm 2 là CÙNG 1 lỗi (mục 3.1);
agent LLM trên bảng 19/28; table_ops 2/2; câu bị chặn nhầm "trường khác" 0/2.

## 3. Đọc kết quả — lỗi của mỗi đường là loại gì
**A sai do lỗi CODE xác định, sửa 1 chỗ là đúng cho mọi ngành (không vá từng câu):**
1. **Khoảng năm:** `patterns.YEAR_RANGE` nhận "2018-2022", "2018 đến 2022" nhưng KHÔNG nhận "từ năm 2021 đến **năm** 2024" →
   chỉ lấy 2 năm đầu–cuối; kèm theo bộ lọc "phương thức Chuẩn" trong câu không được áp ở đường trả trực tiếp → thừa dòng XTKH.
   Toàn bộ 0% của nhóm 2 là lỗi này.
2. **Tách dấu câu của matcher:** tên kết thúc bằng ")" không bao giờ khớp (23/115 tên ngành) → rơi xuống agent/RAG; Actuary bị khóa
   ngắn "Bảo hiểm" cướp. A′ cho thấy vá phần này: nhóm tên khó 54% → 83%.
3. **Từ khóa "trường khác" ghi cứng `"thuong mai"`** (để chặn ĐH Thương mại) → MỌI câu có ngành *Thương mại điện tử* / *Kinh
   doanh thương mại* bị từ chối — ở CẢ A và B.
4. **Agent LLM toàn bảng** (khi không nhận ra ngành / so sánh 3 ngành): nói "chưa có dữ liệu" khi CSV có, hoặc in log thô
   (`agent_structured_answer` trả nguyên Observation).
5. Chưa có bí danh: "E-SOM 2025", "BBAE 2026" (không gõ tên đầy đủ) → không nhận ra.

**B sai do bản chất "LLM đọc vài đoạn văn rồi tự chép số" — không sửa được bằng code xác định:**
1. **Max/min 0%:** RAG chỉ thấy ~10–30 đoạn trong 148 → không thể xét đủ 115 ngành; còn chọn điểm nhân hệ số (36,15) làm "cao
   nhất" dù câu hỏi đã loại trừ.
2. **Gán sai dòng:** "Kiểm toán 2024" → thêm "XTKH3: 27,17" (Kiểm toán 2024 KHÔNG có XTKH3; 27,17 là số của dòng khác).
3. **Kém ổn định:** cùng câu, 2 lượt cho kết quả khác nhau (vd "Actuary EP02 2025": lượt 1 đúng, lượt 2 sai); "mã EP02 năm 2026"
   sai cả 2 lượt.
4. Luôn tốn 1 lượt LLM (2/84 câu 0-LLM), chậm hơn ~12 lần ở p50.
B thắng ở nhóm 2/4/6 **chỉ vì A đang có các lỗi code ở trên**, không phải vì RAG chính xác hơn về bản chất.

## 4. Kết luận và đề xuất
- **Không gộp bảng vào RAG.** Gộp sẽ mất hẳn khả năng max/min/tổng hợp trên toàn bảng (0% ở B), mất đường 0-LLM nguyên văn và thêm
  kiểu lỗi "gán số sai dòng" không kiểm soát được — đúng cảnh báo của tài liệu ngoài (làm phẳng bảng thành chunk phá cấu trúc
  bảng; RAG chỉ ổn với tra cứu từng điểm). Bảng nhỏ nằm sẵn trong văn bản (vd học phí) vẫn để RAG lo như hiện nay.
- **Sửa A (G2b mở rộng)** — mỗi mục là 1 lỗi tổng quát, có số đo trước/sau từ chính bộ A/B này:
  - F0 khoảng năm "từ năm X đến (năm) Y" + áp bộ lọc phương thức nêu trong câu cho đường trả trực tiếp (nhóm 2);
  - F1 tách dấu câu khi khớp tên; F2 bí danh tự sinh từ cấu trúc tên (trong ngoặc / bỏ ngoặc / bỏ đuôi "/…"), chỉ nhận khi duy nhất —
    nhập nhằng thì hỏi lại, KHÔNG đoán bằng fuzzy;
  - F3 agent trượt kiểm tra → không in log; nói "chưa xác định chắc chắn" + gợi ý tên (người dùng chọn);
  - F6 chặn "trường khác" chỉ khi có ngữ cảnh trường ("Đại học / Trường / ĐH Thương mại"), không chặn khi cụm đó là tên ngành có trong bảng;
  - F4 nhãn giangvien; F5 readiness thử thêm bí danh + tên từng năm.
  Mục tiêu đo lại bằng đúng bộ A/B: nhóm 2 và 6 ≥ B, nhóm 1/3/5 giữ 100%; ước tính (CHƯA đo) khi có F0+F1: ~87% tổng; phần còn lại là
  đường agent cho câu so sánh nhiều ngành — đề xuất chuyển sang table_ops (tính bằng code) ở bước sau nếu người dùng đồng ý.
- **Dữ liệu (chờ người dùng):** còn mã gõ "0" thay "-" (E0BBA, ACT0ICAEW, E0BDB, E0MQI, AUD0ICAEW, E0 PMP); tên có ký tự rác
  "Quản trị khách sạn**", "Khoa học dữ liệu*"; 2 chương trình cùng tên "Quản trị khách sạn" (7810201, POHE1), "Kế toán" (7340301, TT1).

## 5. Đo lại sau G2b (08/10, cùng bộ câu, cùng bộ chấm) — chi tiết `docs/MEM_ket_qua_G2b.md`
| Nhóm | A trước | **A sau G2b** | B (RAG) |
|---|---|---|---|
| Tra 1 điểm · Nhiều năm · Nhiều phương thức | 100 · 0 · 100% | **100 · 100 · 100%** | 100 · 100 · 75% |
| So sánh · Max/min · Tên khó | 33 · 100 · 54% | **92 · 100 · 100%** | 83 · 0 · 83% |
| **Tổng** · p50 · câu 0-LLM | 63% · 0,17 s · 52/84 | **99% · 0,02 s · 66/84** | 75% · 2,0 s · 0/84 |
Kết quả: file `tests/eval/ab_table_vs_rag_final_A_20261008.json` (A), `tests/eval/ab_table_vs_rag_after_g2b_20261008.json` (A+B).
