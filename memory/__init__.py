"""[M1] Bộ nhớ hội thoại của NEU-Ally — giải ngữ cảnh câu nối tiếp bằng slot (0 LLM).

Thiết kế: docs/MEM_bao_cao_thiet_ke_20261006.md mục 6.2. Câu nối tiếp được VIẾT LẠI thành câu độc lập rồi đi tiếp
pipeline cũ (K2 → matcher → bảng/RAG) như câu mới; prompt sinh câu trả lời không đổi.
Cấu hình: general_config.json khóa "memory" (cờ enable_memory, danh sách từ trong "followup").
"""
