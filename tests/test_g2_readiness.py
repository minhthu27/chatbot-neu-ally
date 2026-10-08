"""[G2] Gợi ý metadata, bảng kiểm bắt buộc, dấu vân tay, chặn Áp dụng khi chưa ĐẠT kiểm tra sẵn sàng. Không gọi LLM/mạng."""
import sys
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import table_readiness as T

PEOPLE = pd.DataFrame({"ma_cb": ["C1", "C2", "C3"], "ho_ten": ["Trần Văn A", "Lê Thị B", "Phạm C"],
                       "email": ["a@x.vn", "b@x.vn", "c@x.vn"], "que_quan": ["Hà Nội", "Huế", "Vinh"]})
SERIES = pd.DataFrame({"ma": ["N1", "N1", "N2", "N2"], "ten": ["Toán", "Toán", "Lý", "Lý"],
                       "nam_hoc": [2023, 2024, 2023, 2024], "diem": [25.1, 26.0, 24.0, 24.5]})
GOOD = {"description": "Danh sách cán bộ", "table_kind": "nguoi", "name_columns": ["ho_ten"],
        "column_labels": {"ma_cb": "Mã cán bộ", "ho_ten": "Họ tên", "email": "Email", "que_quan": "Quê quán"},
        "pii_columns": [], "hidden_columns": [], "pii_confirmed": True}


class TestSuggest(unittest.TestCase):
    def test_label_split(self):
        self.assertEqual(T.suggest_label("linh_vuc_chuyen_sau"), "Linh vuc chuyen sau")
        self.assertEqual(T.suggest_label("diemChuan2024"), "Diem Chuan 2024")
        self.assertEqual(T.suggest_label("Quê quán"), "Quê quán")

    def test_kind(self):
        self.assertEqual(T.guess_kind(PEOPLE, "ma_cb"), "nguoi")
        self.assertEqual(T.guess_kind(SERIES, "ma"), "chuoi_thoi_gian")
        self.assertEqual(T.year_column(SERIES), "nam_hoc")
        self.assertEqual(T.guess_kind(PEOPLE.drop(columns=["email"]), "ma_cb"), "thuc_the")

    def test_suggest_keeps_existing_labels(self):
        s = T.suggest_metadata(PEOPLE, "ma_cb", {"column_labels": {"que_quan": "Quê quán"}})
        self.assertEqual(s["column_labels_suggest"]["que_quan"], "Quê quán")
        self.assertEqual(s["column_labels_suggest"]["ho_ten"], "Ho ten")


class TestChecklist(unittest.TestCase):
    def ok_ids(self, meta, df=PEOPLE, pk="ma_cb"):
        return {i["id"]: i["ok"] for i in T.checklist(meta, df, pk)}

    def test_good(self):
        self.assertTrue(all(self.ok_ids(GOOD).values()))

    def test_missing_items_block(self):
        r = self.ok_ids({**GOOD, "column_labels": {"ho_ten": "Họ tên"}, "pii_confirmed": False, "description": ""})
        self.assertFalse(r["labels"]); self.assertFalse(r["pii_confirmed"]); self.assertFalse(r["description"])

    def test_pii_column_needs_no_label(self):
        meta = {**GOOD, "pii_columns": ["email"], "column_labels": {k: v for k, v in GOOD["column_labels"].items() if k != "email"}}
        self.assertTrue(self.ok_ids(meta)["labels"])

    def test_entity_nouns_required_for_non_person(self):
        meta = {**GOOD, "table_kind": "thuc_the"}
        self.assertFalse(self.ok_ids(meta)["entity_nouns"])
        self.assertTrue(self.ok_ids({**meta, "entity_nouns": ["cán bộ"]})["entity_nouns"])

    def test_series_needs_disambiguating(self):
        meta = {"description": "x", "table_kind": "chuoi_thoi_gian", "name_columns": ["ten"], "entity_nouns": ["môn"],
                "column_labels": {"ma": "Mã", "ten": "Tên", "nam_hoc": "Năm học", "diem": "Điểm"}, "pii_confirmed": True}
        self.assertFalse(self.ok_ids(meta, SERIES, "ma")["disambiguating"])
        self.assertTrue(self.ok_ids({**meta, "disambiguating_columns": ["nam_hoc"]}, SERIES, "ma")["disambiguating"])

    def test_pk_duplicate_blocks(self):
        df = pd.concat([PEOPLE, PEOPLE.head(1)])
        self.assertFalse(self.ok_ids(GOOD, df)["pk_unique"])

    def test_empty_pk_is_warning_not_block(self):
        df = PEOPLE.copy(); df.loc[3] = [None, "Ngô D", "d@x.vn", "Huế"]; df.loc[4] = [None, "Hà E", "e@x.vn", "Vinh"]
        self.assertTrue(self.ok_ids(GOOD, df)["pk_unique"])
        self.assertTrue(any("trống khóa chính" in w for w in T.warnings(GOOD, {}, "t", df, "ma_cb")))

    def test_warnings(self):
        w = T.warnings({**GOOD, "column_labels": {"a": "Tên", "b": "tên"}, "entity_nouns": ["ngành"]},
                       {"nganh": {"entity_nouns": ["ngành"]}}, "moi")
        self.assertEqual(len(w), 2)


class TestFingerprint(unittest.TestCase):
    def test_changes(self):
        a = T.fingerprint("t", b"csv", GOOD)
        self.assertEqual(a, T.fingerprint("t", b"csv", dict(GOOD)))
        self.assertNotEqual(a, T.fingerprint("t", b"csv2", GOOD))
        self.assertNotEqual(a, T.fingerprint("t", b"csv", {**GOOD, "description": "khác"}))


class TestAdminGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import admin_api
        cls.a = admin_api

    def test_blocks_then_allows(self):
        a = self.a
        fake = ("data/x.csv", PEOPLE, "ma_cb", GOOD, GOOD, True, b"rows")
        with mock.patch.object(a, "_trd_sources", return_value=fake), \
                mock.patch.object(a, "_trd_cfg", return_value={"enabled": True, "min_score": 0.95}), \
                a.app.app_context():
            a._readiness_ok.clear()
            r = a._trd_gate("upload", "moi", "x.csv", ["ma_cb"], GOOD)
            self.assertIsNotNone(r)
            self.assertEqual(r[1], 409)
            a._readiness_ok[T.fingerprint("moi", b"rows", GOOD)] = {"score": 1.0}
            self.assertIsNone(a._trd_gate("upload", "moi", "x.csv", ["ma_cb"], GOOD))
            # đổi metadata sau khi kiểm tra -> chặn lại
            self.assertIsNotNone(a._trd_gate("upload", "moi", "x.csv", ["ma_cb"], {**GOOD, "description": "đổi"}))
            a._readiness_ok.clear()

    def test_disabled_flag(self):
        with mock.patch.object(self.a, "_trd_cfg", return_value={"enabled": False}):
            self.assertIsNone(self.a._trd_gate("upload", "moi", "x.csv", [], {}))


if __name__ == "__main__":
    unittest.main()
