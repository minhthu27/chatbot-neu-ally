# Đợt adtq (27/10/2026) — chức vụ + đơn vị, vị trí đơn vị, đại lượng bảng không có, học kỳ, nối tiếp

Staging: `staging/adtq` (tạo từ gốc SAU deploy p1p4; `data/processed` chép mới từ gốc lúc ~07:50 — gồm index dựng lại 06:16).
8923 chạy từ đây (SERVE_CHAT_HTML=1, log `staging/adtq/logs/api8923_adtq.log`). 8924 không đụng. 8018/8019/gốc không đổi.
Release: `deploy/releases/release_adtq` + `scripts/deploy_adtq.sh` / `scripts/rollback_adtq.sh` (chỉ 8018, general_config KHÔNG đổi; DRY_RUN đã đạt).

## Sửa (đều tổng quát, có cờ tắt nhanh trong general_config; mặc định BẬT trong code)
| # | Lỗi | Sửa | Cờ |
|---|---|---|---|
| AD-006 | "giám đốc TT Ứng dụng CNTT" -> Bùi Thị Sen (cụm "giam doc trung tam" khớp mảnh đầu "Giám đốc Trung tâm thư viện"); cũng sai với phó GĐ / TT Đào tạo từ xa / TT Ngoại ngữ… | matcher: cụm chức vụ là MẢNH DỞ và chồng lên tên đơn vị (span đơn vị nới theo khóa đơn vị) -> thử 1 lần cụm chức vụ không chồng; nhánh chức vụ đơn lẻ bỏ cụm mảnh dở chồng tên đơn vị. Chức vụ TRỌN ("Giám đốc Đại học") giữ nguyên | matcher.enable_role_unit_overlap |
| AD-003/004 | "phòng X ở chỗ nào", "viện Y là đơn vị như thế nào" -> liệt kê giảng viên | table_query: "nào" của chỗ/thế/nơi/lúc/khi/hồi nào không bật liệt kê ngầm; câu chỉ lọc đơn vị + hỏi vị trí/mô tả -> lý do subunit_of_unit (RAG) | (matcher.enable_subunit_to_rag sẵn có) |
| F3-004/005 | "ngành X bao nhiêu tín chỉ" -> bảng / agent in DataFrame thô | table_query.unknown_measure: đại lượng sau "bao nhiêu/mấy" không là CỤM nào của bảng (nhãn/tên cột/đồng nghĩa/danh từ) -> cổng câu mở bỏ hit, RAG (chèn mục của thực thể) | matcher.enable_unknown_measure_to_rag |
| F1-003 | "EP16 học những môn gì" chỉ thấy 2/8 học kỳ | nhóm mục anh em ĐÁNH SỐ (HỌC KỲ 01…08, ≤ 2 tầng dưới mục được nêu) có từ câu hỏi -> chèn đủ nhóm (trong trần ký tự) | rag.enable_section_numbered_group |
| E2-002 | "còn marketing năm đó chỉ tiêu…" giữ ngành QTKD | "còn X" đầu câu là điểm neo của khóa tên 1 từ | matcher.weak_key_contrast_anchor |
| (AD-004 lượt 2, F3-009, H-008, K-A01, K-X07, A-004, A-007, AD-008) | lượt sau bị lọc chặt theo văn bản không liên quan (QĐ 2269/501/713/830/289) | văn bản chủ đạo: nguồn ĐẦU là tài liệu không số hiệu -> tỉ lệ tính trên mọi trích dẫn | memory.doc_topic.share_over_all_docs |
| gt5 AD-001 | "Còn Khoa Thống kê thì văn phòng ở đâu?" -> chưa đủ căn cứ (cos 0,545) | câu đem embed bỏ từ nối ở cấu trúc "còn X thì Y" (không áp "thì sao", câu ngắn) | rag.enable_discourse_strip |

Đã thử và BỎ: (1) chặn bản in DataFrame cả khi đã khớp thực thể — làm hỏng 7 test hành vi cố ý (Observation đã lọc đúng thực thể); (2) chèn trọn mục nhỏ — đổi 140 câu, context ×2; (3) tỉ lệ văn bản chủ đạo trên mọi trích dẫn cho mọi câu — đổi 442 câu.

## Kiểm 0 LLM (A/B từng cờ trên 979 câu thử: 101 + hội thoại + câu khó + held-out gt2–gt7 kể cả câu đã giải)
matcher chức vụ: 2 câu đổi (đúng). table_query: 14 câu "đơn vị ở đâu/chỗ nào/thế nào" đổi (đúng), 0 câu liệt kê đổi. đại lượng: 4 câu (đúng).
học kỳ: 2 câu (đúng). neo "còn X": 4 câu; replay 859 lượt hội thoại: chỉ E2-002 đổi (đúng). văn bản chủ đạo: 166 cặp lượt RAG -> 8 đổi, cả 8 bỏ kế thừa SAI.
embed bỏ từ nối: 10 câu "còn X thì Y", 1 qua cổng (đúng), 0 bị chặn mới. Unit 715 OK (5 file test mới).

## Kiểm có LLM ở 8923 (383 / 600 lời gọi đã duyệt; gồm ~19 do unit test)
- Item liên quan (adtq_items1–3): AD-003, AD-004, AD-006, F3-004, F3-005, F1-003, E2-002, gt6 F1-005, gt5 AD-001/AD-008/A-004/A-007, H-008, K-A01 ĐẠT.
  Còn trượt, CÓ TỪ TRƯỚC (cùng kết quả trên code p1p4): K-X02/K-X05/K-B05/H-026/K-X07 (truy xuất "Khoa X ở đâu" không lấy đoạn số phòng,
  cùng họ A-002/G3-005), F3-009 (đã đúng mục LSIC, thiếu tên môn).
- Hồi quy đầy đủ (245 lời gọi): must_pass 19/19; 101 câu 0 đổi đường; hội thoại 105/105 ×3; câu khó 58/59 (= p5); 0 lượt xấu đi; độ trễ như p5.
- G3-006: người dùng xác nhận dữ liệu 2 địa chỉ Viện ĐTQT đều đúng -> không sửa.

## Chưa làm
Held-out gt8 (~230 lời gọi) — vượt ngân sách còn lại (~217) -> chờ duyệt. F1-005/012 (câu mô tả có năm/mã giữ bảng — rủi ro câu bảng),
truy xuất "Khoa X ở đâu" / A-002 / G3-005, F3-009 nội dung, "giám đốc trung tâm là ai" không nêu đơn vị (mơ hồ: nay liệt kê các giám đốc).

## Held-out gt8 (chạy MỘT lần, sha a129e753…, 80 item / 109 lượt, 170 lời gọi; tổng đợt ~553 / 615) — từ nay gt8 ĐÃ NHIỄM
Chấm máy 64/80. Đạt mục tiêu: A 7/8, B 5/5, C 4/4, F3 6/6, G1 4/5, G3 4/4, I 5/6. Chưa đạt: D+DN 12/14 (86% < 90), E2 2/4, F1 5/8, H 6/8, J 2/4, K 2/4.
Trung vị A 2,1 s · B 0,2 s · F1 4,1 s · F3 2,6 s.
Đọc tay 16 item trượt (KHÔNG đổi kết quả máy):
- Chấm chặt, đáp án đúng: DN-004 (nhắc 110% của loại xuất sắc khi so sánh), I-002 (mô tả đúng, kèm tên giám đốc) — agent đã nêu trước.
- "học những môn gì / có những môn nào" -> bảng trả TỔ HỢP MÔN (sai): F1-003 (IHME), F1-005 (EP16) — họ F1-005/012.
- Số tín chỉ: J-004 "tổng số tín chỉ bao nhiêu" -> agent BỊA "6285"; J-002 "tổng bao nhiêu tín" -> agent nói không có, không lùi RAG.
- Nối tiếp kế thừa ý hỏi: H-002 "còn phó giám đốc thì sao", H-007 "phó trưởng phòng đó là ai", K-002 "còn Luật" (sau trưởng khoa), E2-003 "còn kế toán" (sau điểm 2026).
- Truy xuất "Khoa X ở phòng nào": K-003, A-004 (có từ trước).
- Khác: DN-001 l2 "còn điều kiện về học lực thì sao" -> chưa đủ căn cứ (không do đợt này: trích dẫn đầu QĐ 267); E2-001 "logistics" 1 từ -> lấy điểm CLC;
  F1-002 đúng mục LSIC, thiếu môn; G1-002 lẫn phương thức XTKH (đề lấy phương thức Chuẩn).
Không item nào trượt do 7 sửa của đợt adtq.

---
# Đợt adtq2 (27/10 chiều) — sửa các lỗi gt8 (adtq đã deploy 09:09)
Release: `deploy/releases/release_adtq2` + `scripts/deploy_adtq2.sh` / `rollback_adtq2.sh` (nền = bản adtq đang chạy; DRY_RUN đạt, unit 727 OK).
Đổi: api8018.py, multi_entity_matcher.py, table_query.py, table_ops.py, memory/resolver.py (+ test_adtq_followup.py, test_adtq_ops.py mới).

| Lỗi gt8 | Nguyên nhân | Sửa (cờ) |
|---|---|---|
| J-004 BỊA "6285 tín chỉ"; J-002 | "tổng số…/có bao nhiêu…" bị coi là ý tính toán -> giữ bảng trước khi xét đại lượng; agent cộng cột chỉ tiêu | xét đại lượng TRƯỚC ý tính toán/chữ số; bắt đại lượng đứng trước "bao nhiêu"; "học mấy năm"; chốt chặn trước MỌI đường vào Pandas agent: bảng không có cột -> câu "không có" nguyên văn -> lùi RAG (matcher.enable_unknown_measure_to_rag, matcher.enable_agent_measure_guard) |
| F1-003/005 (gt8), F1-005/012 (gt7) | "môn" chỉ là từ giữa nhãn "Tổ hợp môn xét tuyển" | đối tượng "(những/các) X gì/nào" phải là ĐẦU cụm của bảng, hoặc câu có phần còn lại của nhãn / động từ tuyển sinh |
| H-002, H-007, K-002 | nối tiếp đổi chức vụ / đổi đơn vị sau câu về 1 người | memory.followup.role_unit_followup (đơn vị lấy từ dữ liệu của người vừa trả lời) |
| E2-003 "còn kế toán" | 2 mã cùng tên = "nhiều thực thể" | memory.followup.same_name_one_entity |
| K-003 l2, (gt4 M-076, gt7 AD-002) | "còn <đơn vị khác>" không giữ ý hỏi | memory.followup.unit_swap_followup |
| K-003, A-004 (+ H-026, K-B05, K-X02, K-X05 cũ) | đoạn liên hệ không chứa tên khoa -> không được chọn | rag.enable_location_contact (đoạn "địa chỉ / thông tin liên hệ" của tài liệu khớp tên đơn vị; ranh giới tên để không lấy Khoa CNTT cho "TT Ứng dụng CNTT") |
| F1-002, F3-009 (LSIC) | "học gì" không trùng tiêu đề mục con; "lsic" thiếu điểm neo | rag.enable_section_intent_children; matcher.weak_key_upper_anchor |
| E2-001 "điểm chuẩn logistics 2025" | từ đầu tên dùng chung 2 chương trình | matcher.enable_head_word_keys (từ vay mượn không dấu ≥ 6 chữ, 2–3 thực thể, cần điểm neo -> nêu cả hai) |
| G1-002 | "năm nào … cao nhất, năm nào thấp nhất" (không nêu năm) không vào table_ops -> agent lẫn phương thức | mọi năm có dữ liệu, phương thức mặc định (table_ops) |
| DN-001 l2 | văn bản chủ đạo = trích dẫn ĐẦU (QĐ 267, 1/6); tìm chặt bằng câu cụt | memory.doc_topic.top_by_share (khi nguồn đầu có số hiệu, câu không về đơn vị); rag.enable_doc_prev_query |

Kiểm: mỗi cờ quét A/B 0 LLM trên 1.078 câu thử (101 + hội thoại + câu khó + held-out gt2–gt8) và replay 968 lượt hội thoại — chỉ các câu mục tiêu
(và vài câu cùng họ) đổi, đã đọc từng câu. Chạy lại có LLM 25 item (adtq_items4–5): 23 đạt; 2 còn lại chấm chặt (DN-004, I-002).
Hồi quy đầy đủ (245 lời gọi): must_pass 19/19; 101 câu 0 đổi đường; hội thoại 105/105 ×3; câu khó 56/59 — 2 lượt khác lần trước, đọc tay:
125 "So sánh hai ngành đó năm 2025" Tầng 1 LLM lần này chọn hỏi lại (dao động LLM; trượt cả ở p4); 116 "thế còn cái kia thì sao"
(câu mơ hồ) trả học phí QĐ 985 có tên chương trình "…Marketing" -> khớp cụm cấm (chấm chặt). LLM cả đợt (adtq + adtq2): ~874 / 925.
Lưu ý: gt8 đã bị dùng để sửa -> ĐÃ NHIỄM, chỉ còn giá trị hồi quy.

## Hạn chế của hệ thống (đưa vào Chương 5)
1. Câu hỏi tham chiếu nhiều đối tượng ("hai ngành đó") phụ thuộc Tầng 1 LLM viết lại; kết quả có thể dao động giữa các lần (lúc viết lại, lúc hỏi lại).
2. Câu mơ hồ không nêu đơn vị ("giám đốc trung tâm là ai") được trả bằng danh sách các giám đốc, không hỏi lại.
3. Nhận diện đại lượng/đối tượng không có trong bảng dựa trên so khớp cụm từ (nhãn cột, đồng nghĩa); cách hỏi quá khác thường có thể lọt —
   chốt chặn trước agent giảm rủi ro nhưng không thay được việc khai báo đồng nghĩa cột khi thêm bảng mới.
4. Đoạn liên hệ của đơn vị được nhận theo cụm "địa chỉ / thông tin liên hệ / văn phòng" và tên tài liệu khớp tên đơn vị; tài liệu mới
   không theo quy ước này cần khai báo `rag.contact_chunk_cues`.
5. Tên rút gọn dùng chung nhiều chương trình chỉ được nhận với từ vay mượn (Logistics…); tên tiếng Việt rút gọn ("thương mại") vẫn cần đủ tên.
6. Dữ liệu tự mâu thuẫn giữa văn bản và bảng (số GS/PGS khoa, số giảng viên) không tự hòa giải; câu trả lời nêu theo nguồn.
7. Chấm máy bằng khớp chuỗi có ca chặt/lỏng (nhắc số/tên hợp lệ khi so sánh); kết quả chính thức cần chấm tay.
