"""Test Batch 3 — G1-1 (9 câu hỏi missing_numbers) + G1-4 (SĐT đúng/bịa)."""
import json
import sys
from pathlib import Path

# ════════════════════════════════════════════════════════════
# G1-1: TRƯỚC / SAU
# ════════════════════════════════════════════════════════════
print("=" * 70)
print("G1-1: 9 câu hỏi trước đây bị warning missing_numbers")
print("=" * 70)

faq_path = Path("data/processed/conflict/faq_log.json")
faq = json.loads(faq_path.read_text(encoding="utf-8"))

# ───── TRƯỚC: liệt kê từ faq_log.json ─────
cases_before = []
for k, v in faq.items():
    for w in v.get("answer_warnings") or []:
        if w.get("type") == "missing_numbers":
            cases_before.append({
                "question": v.get("question_display") or k,
                "missing": w.get("missing"),
                "count": v.get("count"),
            })
            break

print(f"\n--- TRƯỚC: {len(cases_before)} câu có missing_numbers ---")
for i, c in enumerate(cases_before, 1):
    print(f"  [{i}] {c['question'][:80]}")
    print(f"      missing: {c['missing']}")

# ───── SAU: chạy lại qua ask() với eval=true ─────
from api8018 import app, ask, _get_warnings

print(f"\n--- SAU: chạy lại {len(cases_before)} câu qua ask() ---")
results_after = []
for i, c in enumerate(cases_before, 1):
    q = c["question"]
    with app.test_request_context(
        "/ask", method="POST",
        json={"prompt": q, "session_id": f"g11_{i}", "eval": True},
        environ_base={"REMOTE_ADDR": "127.0.0.1"},
    ):
        r = ask()
    warns = _get_warnings() or []
    warn_types = [w.get("type") for w in warns]
    has_missing = "missing_numbers" in warn_types
    results_after.append({"question": q, "warnings": warn_types,
                          "has_missing": has_missing})
    print(f"  [{i}] {q[:60]}")
    print(f"      warnings: {warn_types}")

# ───── Kết luận G1-1 ─────
n_still_missing = sum(1 for r in results_after if r["has_missing"])
n_with_ungrounded = sum(1 for r in results_after
                        if any("ungrounded" in w for w in r["warnings"]))

print(f"\n--- KẾT QUẢ G1-1 ---")
print(f"  TRƯỚC: {len(cases_before)} câu có missing_numbers")
print(f"  SAU:   {n_still_missing} câu còn missing_numbers (kỳ vọng 0)")
print(f"         {n_with_ungrounded} câu có ungrounded_* (được phép, khác bản chất)")
if n_still_missing == 0:
    print("  ✅ PASS G1-1")
else:
    print(f"  ❌ FAIL G1-1")


# ════════════════════════════════════════════════════════════
# G1-4: SĐT đúng / bịa — unit test _check_grounding
# ════════════════════════════════════════════════════════════
print()
print("=" * 70)
print("G1-4: SĐT đúng / bịa — unit test _check_grounding")
print("=" * 70)

from api8018 import _check_grounding

# Case 1: SĐT trong answer CÓ trong source
ans1 = "Số điện thoại của PGS.TS Bùi Đức Thọ là 0986426633."
struct1 = "SĐT: 0986426633"
w1 = _check_grounding(ans1, struct1, [], "số điện thoại của Bùi Đức Thọ")
phone_warns1 = [w for w in w1 if w.get("type") == "ungrounded_phone"]
if not phone_warns1:
    print("  ✅ Case 1 (SĐT đúng): không báo ungrounded_phone")
else:
    print(f"  ❌ Case 1 FAIL: {phone_warns1}")

# Case 2: SĐT trong answer KHÔNG có trong source
ans2 = "Số điện thoại của PGS.TS Bùi Đức Thọ là 0111111111."
struct2 = "SĐT: 0986426633"
w2 = _check_grounding(ans2, struct2, [], "số điện thoại của Bùi Đức Thọ")
phone_warns2 = [w for w in w2 if w.get("type") == "ungrounded_phone"]
if phone_warns2 and phone_warns2[0]["value"] == "0111111111":
    print(f"  ✅ Case 2 (SĐT bịa): báo đúng → {phone_warns2[0]['signature']}")
else:
    print(f"  ❌ Case 2 FAIL: {w2}")

# Case 3: Source có SĐT không 0 đầu, answer có 0 đầu → coi là cùng
ans3 = "SĐT: 0986426633"
struct3 = "SĐT cũ: 986426633"
w3 = _check_grounding(ans3, struct3, [], "số điện thoại")
phone_warns3 = [w for w in w3 if w.get("type") == "ungrounded_phone"]
if not phone_warns3:
    print("  ✅ Case 3 (SĐT lệch 0 đầu): không báo (đã normalize 2 phía)")
else:
    print(f"  ❌ Case 3 FAIL: {phone_warns3}")