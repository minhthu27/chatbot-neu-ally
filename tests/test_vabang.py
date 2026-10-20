"""[vabang 20/10] Đọc lại staging không mất số 0 đầu; cảnh báo khi LLM lỗi / không map được nhãn."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import structured_conflict_detection as scd


class DocStaging(unittest.TestCase):
    def _csv(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8"); f.write(text); f.close(); return f.name

    def test_giu_so_0_dau_khong_khai_dtype(self):
        p = self._csv("ma,sdt,nam\nA1,0912345678,2020\nA2,0987654321,2021\n")
        df = scd.doc_staging_df(p)
        self.assertEqual(list(df["sdt"]), ["0912345678", "0987654321"])
        self.assertTrue(str(df["nam"].dtype).startswith(("int", "Int")))

    def test_theo_dtype_khai_bao(self):
        p = self._csv("ma,sdt\nA1,0912345678\n")
        df = scd.doc_staging_df(p, {"sdt": "string"})
        self.assertEqual(df["sdt"].iloc[0], "0912345678")

    def test_o_trong_la_NaN(self):
        p = self._csv("ma,x\nA1,\nA2,5\n")
        df = scd.doc_staging_df(p)
        self.assertTrue(df["x"].isna().iloc[0])


class CanhBaoHeThong(unittest.TestCase):
    def test_khong_loi_thi_none(self):
        scd.reset_loi_llm(); self.assertIsNone(scd.tom_tat_loi_llm())

    def test_loi_llm(self):
        scd.reset_loi_llm(); scd.LLM_LOI_GAN_NHAT.append({"thuc_the": "A", "loi": "length limit reached"})
        self.assertIn("length limit reached", scd.tom_tat_loi_llm())

    def test_thieu_nhan_chi_bao_khi_khong_map_duoc_gi(self):
        scd.reset_loi_llm(); scd.KHONG_MAP_GAN_NHAT.append("Chức vụ")
        self.assertIn("nhãn cột", scd.tom_tat_loi_llm())
        scd.DA_MAP_GAN_NHAT.append("position"); self.assertIsNone(scd.tom_tat_loi_llm())


if __name__ == "__main__":
    unittest.main()
