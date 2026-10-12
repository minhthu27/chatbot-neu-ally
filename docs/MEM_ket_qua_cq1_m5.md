# cq1 + m5 — Câu nối tiếp KHÓ (lai luật + LLM + ký ức nền) và Cá nhân hóa tối thiểu (10/10/2026)

Trạng thái: **XONG trên bản thử 8923/8924. Production CHƯA có** (theo quyết định: lên production SAU demo). Release `release_cq1m5/`
+ `scripts/deploy_cq1m5.sh` (mặc định 2 tính năng TẮT; bật bằng `ENABLE_LLM_REWRITE=1`, `ENABLE_PERSONALIZATION=1`).
Kế hoạch đã duyệt: `~/.claude/plans/kh-ch-kh-ng-c-nh-glistening-axolotl.md`. Phương pháp: `docs/PHUONG_PHAP_NHO_NGU_CANH_VA_CA_NHAN_HOA.md` mục 3.5, 4.
Hướng dẫn test tay: `docs/HUONG_DAN_TEST_NHO_NGU_CANH.md` mục 13, 14.

## 1. Vấn đề
Luật slot (0 LLM) đạt 45/45 hội thoại nhưng **không hiểu câu nối tiếp tự do** ("so với năm ngoái?", "ngành em hỏi lúc nãy", "tóm tắt lại",
"ngành nào cao hơn?"). Đo trên bộ mới `tests/eval/dialogues_hard.json` (24 hội thoại: 18 câu khó + 6 câu độc lập dễ nhầm), code trước đợt:
**9/24 hội thoại** (câu khó **3/18**).

## 2. Cách làm — kế thừa NEU-Research nhưng đặt lại vị trí từng thành phần
| Thành phần NEU-Research | NEU-Ally (cq1) | Độ trễ đo được |
|---|---|---|
| Buffer Memory | `state.recent` (12 câu hỏi gần nhất + đối tượng/văn bản từng lượt + 300 ký tự đầu của 2 câu trả lời gần nhất) + `state.last_answer` — CHỈ là đầu vào cho bước viết lại câu, KHÔNG vào prompt trả lời | 0 (RAM) |
| Summary Memory | tóm tắt NỀN (bộ ghi nền) khi phiên ≥ 6 lượt, 4 lượt/lần, cờ `memory.enable_async_summary` | 0,7 s, ngoài đường /ask |
| Vector Search trên hội thoại | danh sách lượt cũ có nhãn → LLM chọn lượt được nhắc ("lúc nãy", "đầu tiên", "trước đó") | < 1 ms |
| LLM hiểu câu | **Tầng 1** `memory/llm_rewrite.py`: cổng 0-LLM → 1 lượt LLM vai trò `rewrite` (≤ 160 token, tắt thinking, timeout 3 s, không thử lại) → `{kind, question}` → **kiểm bằng code** → câu độc lập đi lại pipeline cũ | **p50 0,37 s, p95 0,62 s** (60 lượt) |
| — | **Tầng 2** (hỏi về chính câu trả lời trước: "tóm tắt", "ý thứ 2", "giải thích ghi chú ở trên") — LLM trả lời CHỈ từ 2 câu trả lời trước, số mới bị chặn (`_agent_nums`) | 1 lượt LLM |

- **Cổng** (`hard_signal`): chỉ người đăng nhập / client NEUAI + phiên có ngữ cảnh + dấu hiệu khó (nhắc lượt trước; hỏi về câu trả lời trước;
  so sánh / lý do khi câu chưa tự đủ — thiếu thực thể hoặc năm; chỉ định mơ hồ). Câu tự đủ ("So sánh … Kế toán và Kiểm toán năm 2024") và câu
  luật đã giải được KHÔNG gọi LLM. Danh sách từ: `general_config.json → memory.hard_followup` (mặc định trong code).
- **Kiểm bằng code** (`validate`): thực thể (theo khóa, hoặc theo tên khi trùng tên — chỉ giữ người đã nhắc), năm (± 1 khi "năm ngoái / năm sau"),
  số thập phân, số hiệu văn bản trong câu viết lại phải có trong câu hỏi / lịch sử; tự bỏ phần ngoặc chứa số LLM chép vào. Sai / quá hạn → hành vi cũ.
- **Phép tính mới bằng code** (`table_ops._compare_years`): 1 thực thể × 2 năm ("So sánh điểm chuẩn ngành X năm 2025 và năm 2024",
  "… tăng hay giảm …") → giá trị từng năm + chênh lệch; năm có điểm nhân hệ số (cột `cross_entity_exclude_nonnull`) → nói rõ **không so trực
  tiếp được** (vd Ngôn ngữ Anh 2024 hệ số 2 so với 2025). Bộ viết lại chuẩn hóa câu so sánh / "tại sao năm này thấp hơn" về dạng này → 0 LLM,
  ổn định (trước: rơi vào agent, dao động). Lợi cả cho câu độc lập cùng dạng.
- **Khách**: không có buffer / LLM viết lại (giữ chính sách, giống NEU-Research).

## 3. Cá nhân hóa (m5)
| Phần | Nội dung |
|---|---|
| Hồ sơ (Q4) | `memory/profile.py`: tên gọi (≤ 40, lọc ký tự điều khiển / `< >`), năm nhập học → khóa (`personalization.cohort_base_year` = 1958: 2024 → K66, 2026 → K68), mã ngành (phải có trong bảng ngành của registry), chủ đề quan tâm (danh mục cố định). Không MSSV / ngày sinh / SĐT |
| Đồng ý | `consent.personalization` riêng, mặc định TẮT; chưa đồng ý → không lưu được hồ sơ (403); tắt đồng ý → XÓA hồ sơ; audit `consent_personalization_on/off`, `profile_update/delete` |
| API | `GET/PUT/DELETE /me/profile`, `POST /me/consent/personalization` (Bearer, chỉ của chính mình); xuất dữ liệu đã có `profile` |
| Dùng hồ sơ | điền slot 0-LLM "khóa em / khóa mình / ngành em / ngành của mình / ngành em đang học / năm em nhập học" → "Hiểu câu hỏi là … **(theo hồ sơ)**"; thiếu hồ sơ → nhắc nêu rõ hoặc điền hồ sơ (không đoán); "ngành em HỎI lúc nãy", "ngành em MUỐN học" không bị coi là hồ sơ; 1 dòng xưng hô CUỐI prompt đường có LLM (cấm đổi số liệu); gợi ý câu hỏi ở màn chào theo chủ đề quan tâm |
| Học từ hội thoại | "em là sinh viên K66", "mình đang học ngành …", "em vào trường năm 2023", "gọi em là Minh" → `meta.profile_suggestion` → giao diện hiện "Lưu vào hồ sơ: …? [Lưu] [Bỏ qua]" — CHỈ lưu khi bấm |
| Giao diện | menu tài khoản → **Hồ sơ của tôi** (chỉ hiện khi máy chủ bật cá nhân hóa), ô đồng ý không tick sẵn, icon nét `user` |
| NEUAI | body `profile` {entry_year, program_code} tùy chọn → chỉ điền slot (`docs/TICH_HOP_NEUAI.md`) |
| Chính sách | bản nháp `docs/MEM_chinh_sach_du_lieu_NHAP.md` + `frontend_dev/chinh-sach-du-lieu.html`: thêm hồ sơ + bộ nhớ hội thoại ngắn |

## 4. Kết quả (bản thử, cả 2 tính năng bật: `MEMORY_LLM_REWRITE=1 MEMORY_PERSONALIZATION=1`)
| Kiểm | Trước | Sau |
|---|---|---|
| **Câu khó** `dialogues_hard` (đăng nhập, ×3) | 9/24 (câu khó 3/18) | **23/24 cả 3 lần** (câu khó 17/18, câu dễ nhầm 6/6); NEUAI 23/24 |
| Câu khó, khách (không LLM) | — | không gọi LLM (đúng chính sách) |
| Hội thoại 45 — đăng nhập / khách / NEUAI | 45/45 ×3 | **45/45 ×3** |
| `profile_e2e` (cá nhân hóa đầu-cuối) | — | **15/15** |
| Unit | 342 | **369/369** (+ `test_hard_followup` 17, `test_profile` 9, `table_ops` +1) |
| must_pass · 101 câu (so `after_q1_20261010_run2`) | — | 19/19 · **0 đổi đường · 0 câu 0-LLM đổi nội dung · 0 lộ gỡ lỗi** (#82 agent dao động như các lần trước) |
| A/B bảng · g1_scoped ×2 · g2_e2e · verify_all · security_test | | **84/84** (72 câu 0-LLM) · 16/16 · 9/9 · 0 FAIL · 6/6 |
| security_auth · load_auth · smoke NEUAI | | **52/52 · 10/10 · ĐẠT** |
| Độ trễ câu thường (đo XEN KẼ cùng lúc, 23 câu 0-LLM × 3, tường p50) | | khách **9,4 ms** (cờ tắt 8,6) · đăng nhập **14,1 ms** (cờ tắt 11,9; phiên 69 lượt) → **≤ +2,2 ms** |
| Độ trễ câu khó | | +0,37 s p50 / +0,62 s p95 (Tầng 1) |

Ghi chú đo: `m2_latency.py` chạy sau cả loạt test cho thời gian tường cao bất thường (~20–30 ms) cả khi tắt cờ trong cùng tiến trình đo; phép đo
xen kẽ 2 tiến trình (8923 bật cờ, 8925 tắt cờ) cùng thời điểm mới so sánh công bằng → số trong bảng.

## 4b. Sửa sau khi người dùng thử (10/10 chiều; production đang chạy bản 10:47 → cần chạy lại deploy)
| Lỗi người dùng gặp | Nguyên nhân | Sửa |
|---|---|---|
| "so với năm ngoái thì sao?" trả bảng so sánh 2026/2025 của mọi ngành | Lượt đó là **khách** (phiên đăng nhập đã hết); khách không có LLM viết lại; luật xếp "mơ hồ" → khách không bị mời đăng nhập → agent cả bảng | Khách hỏi câu khó khi phiên có ngữ cảnh → **mời đăng nhập** (như câu nối tiếp thường) |
| Câu trả lời của cuộc trò chuyện cũ (chậm) chèn vào cuộc trò chuyện mới và làm sai ngữ cảnh | Giao diện vẽ câu trả lời về muộn vào màn hình đang mở và **ghi đè session_id** | `chat.html`: đổi cuộc trò chuyện → câu trả lời muộn KHÔNG vẽ / KHÔNG đổi session_id; lưu đúng cuộc trò chuyện gốc + thông báo |
| "So sánh hai ngành đó năm 2025" → "So sánh hai ngành Kiểm toán năm 2025" | Luật thay đại từ bằng 1 thực thể đang nói | "hai / các / những … đó" → không gán 1 thực thể; người đăng nhập: LLM chọn các ngành từ lịch sử ("Marketing và Kiểm toán"); không được → hỏi lại |
| "ngành đó" khi chưa có ngữ cảnh → agent 24 s liệt kê mọi ngành | Đại từ không có ngữ cảnh đi pipeline | Hỏi lại ngay "ngành / đối tượng nào" (0 LLM, `answer_status=clarify`) |
Kiểm lại: unit 369/369; câu khó 26/27 (+3 ca mới đều đạt); 45/45 đăng nhập / khách / NEUAI; 101 câu 0 đổi đường, 0 câu 0-LLM đổi nội dung;
profile_e2e 15/15. Bản đã deploy lúc 10:47 giữ ở `release_cq1m5.deployed_1047/`.

## 5. Giới hạn đã biết
- Câu nối tiếp NGẦM không có dấu hiệu (hội thoại #110: sau câu liêm chính học thuật hỏi "nếu sinh viên vi phạm lần thứ hai thì bị xử lý thế nào?")
  vẫn là câu độc lập — cố ý không gắn văn bản cũ cho mọi câu không dấu hiệu (dễ gắn nhầm như mem4 #43, #22).
- Câu hỏi "tại sao" về số liệu được trả bằng so sánh số liệu (nêu khác biệt cách tính nếu dữ liệu có); hệ thống không suy đoán nguyên nhân ngoài dữ liệu.
- Tóm tắt nền chỉ bật khi đặt cờ; chưa đo trên log thật (phiên > 8 lượt).
- Cá nhân hóa chỉ cho tài khoản thử tới khi chính sách dữ liệu được duyệt (Q7) và có HTTPS (Q9).

## 6. File đổi / mới (sao lưu `*.before_cq1`, `*.before_m5`)
Sửa: `api8018.py`, `llm_factory.py` (vai trò `rewrite`), `table_ops.py`, `auth_api.py`, `memory/state.py` (`patch`),
`frontend_dev/chat.html`, `frontend_dev/css/chat.css`, `frontend_dev/chinh-sach-du-lieu.html`, `docs/TICH_HOP_NEUAI.md`,
`docs/MEM_chinh_sach_du_lieu_NHAP.md`, `docs/PHUONG_PHAP_…`, `docs/HUONG_DAN_TEST_…`, `tests/eval/run_dialogues.py` (`DLG_FILE`, `resolved_any`,
`llm`, `path_any`), `tests/test_table_ops.py`.
Mới: `memory/llm_rewrite.py`, `memory/profile.py`, `tests/test_hard_followup.py`, `tests/test_profile.py`, `tests/eval/dialogues_hard.json`,
`tests/eval/profile_e2e.py`, `scripts/deploy_cq1m5.sh`, `scripts/rollback_cq1m5.sh`.
`general_config.json` KHÔNG đổi (dùng chung với production; bản thử bật bằng biến môi trường).

## 7. Chạy bản thử / đưa lên production
```bash
# bản thử (8923) — cả 2 tính năng
MEMORY_PERSONALIZATION=1 MEMORY_LLM_REWRITE=1 MEMORY_ENABLE=1 MEMORY_AUTH_ENABLE=1 MEMORY_DATA_DIR=$PWD/data/memory_test \
  MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST API_PORT=8923 REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json \
  nohup .venv/bin/python api8018.py > logs/api8923_dev.<đợt>.log 2>&1 &
# (thêm MEMORY_ASYNC_SUMMARY=1 để thử tóm tắt nền)

# production — SAU demo, người dùng chạy
DRY_RUN=1 bash scripts/deploy_cq1m5.sh
ENABLE_LLM_REWRITE=1 bash scripts/deploy_cq1m5.sh                       # câu khó; cá nhân hóa vẫn tắt
ENABLE_LLM_REWRITE=1 ENABLE_PERSONALIZATION=1 bash scripts/deploy_cq1m5.sh   # khi đã duyệt chính sách + HTTPS
bash scripts/rollback_cq1m5.sh                                          # về bản trước
```
