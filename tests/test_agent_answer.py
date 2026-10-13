"""[L0-MODEL-SWITCH 07/10] agent_structured_answer: chỉ vLLM mới dùng Final Answer, và chỉ khi khớp Observation."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import api8018 as A

OBS = "Nam  Diemchuan LoaiXetTuyen\n4  2019      33.65        Chuẩn\n5  2020      35.60        Chuẩn"


def _res(output, obs=OBS):
    return {"output": output, "intermediate_steps": [(SimpleNamespace(tool_input="x"), obs)]}


class TestAgentAnswer(unittest.TestCase):
    def _run(self, backend, output, obs=OBS):
        with mock.patch.dict(os.environ, {"LLM_BACKEND": backend}):
            return A.agent_structured_answer(_res(output, obs), "")

    def test_vllm_verified_final_answer(self):
        out = "Năm 2020 (35.60) cao hơn năm 2019 (33.65)."
        self.assertEqual(self._run("vllm", out), out)

    def test_vllm_fabricated_number_falls_back(self):
        self.assertEqual(self._run("vllm", "Năm 2020 là 36.10, cao hơn năm 2019."), OBS)

    def test_vllm_dropped_numbers_falls_back(self):
        self.assertEqual(self._run("vllm", "Hiện chưa có thông tin về điểm chuẩn."), OBS)

    def test_vllm_bad_output_falls_back(self):
        self.assertEqual(self._run("vllm", "Agent stopped due to iteration limit or time limit."), OBS)

    def test_vllm_count_with_row_index_noise(self):
        obs = "Số giảng viên tên Huy: 16\n11  Bùi Hữu Huy\n232  Hoàng Việt Huy"
        self.assertEqual(self._run("vllm", "Trường có 16 giảng viên tên Huy.", obs), "Trường có 16 giảng viên tên Huy.")

    def test_vllm_ignores_parse_error_steps(self):
        res = {"output": "Agent stopped due to iteration limit or time limit.",
               "intermediate_steps": [(SimpleNamespace(tool="python_repl_ast", tool_input="x"), OBS),
                                      (SimpleNamespace(tool="_Exception", tool_input="t"), "Thought: tôi đã có dữ liệu")]}
        with mock.patch.dict(os.environ, {"LLM_BACKEND": "vllm"}):
            self.assertEqual(A.agent_structured_answer(res, ""), OBS)

    def test_vllm_small_count_must_match(self):
        # eval #37 07/10: stdout có "16", LLM chỉ thấy danh sách rồi tự đếm 15 → không dùng Final Answer
        obs = "Số giảng viên tên Huy: 16\n15  Lê Huy Đức  duclh@neu.edu.vn"
        self.assertEqual(self._run("vllm", "Trường có 15 giảng viên tên Huy.", obs), obs)

    def test_vllm_list_numbering_ok(self):
        obs = "Tổng: 2\nBùi Huy Nhượng | Phó giám đốc\nVũ Huy Thông | Trưởng khoa"
        out = "Có 2 người:\n1. Bùi Huy Nhượng - Phó giám đốc\n2. Vũ Huy Thông - Trưởng khoa"
        self.assertEqual(self._run("vllm", out, obs), out)

    def test_vllm_question_numbers_allowed(self):
        with mock.patch.dict(os.environ, {"LLM_BACKEND": "vllm"}):
            out = "Trong 3 năm gần nhất, năm 2020 (35.60) cao hơn 2019 (33.65)."
            self.assertEqual(A.agent_structured_answer(_res(out), "", "trong 3 năm gần nhất tăng hay giảm"), out)

    def test_vllm_dataframe_jargon_replaced(self):
        out = self._run("vllm", "Năm 2020 có 35.60 trong dataframe `df`, năm 2019 là 33.65.")
        self.assertEqual(out, "Năm 2020 có 35.60 trong dữ liệu, năm 2019 là 33.65.")

    def test_vllm_pair_difference_allowed(self):
        out = "Năm 2020 (35.60) cao hơn năm 2019 (33.65) là 1.95 điểm."
        self.assertEqual(self._run("vllm", out), out)
        self.assertEqual(self._run("vllm", "Năm 2020 cao hơn năm 2019 là 1.97 điểm (35.60)."), OBS)

    def test_vllm_years_must_be_in_source(self):
        obs = "Các năm có dữ liệu: [2018 2019 2020 2021 2022 2023 2024 2025 2026]"
        self.assertEqual(self._run("vllm", "Dữ liệu chỉ có các năm từ 2015 đến 2025.", obs), obs)
        ok = "Dữ liệu có các năm từ 2018 đến 2026."
        self.assertEqual(self._run("vllm", ok, obs), ok)

    # [q1] dòng siêu dữ liệu agent tự in (eval #88, #19) không bao giờ tới người dùng
    def test_vllm_meta_lines_not_shown(self):
        obs = "Số dòng chứa 'Trung': 0\nKhông tìm thấy ngành nào chứa từ 'Trung' trong dataframe."
        out = self._run("vllm", "Agent stopped due to iteration limit or time limit.", obs)
        self.assertNotIn("Số dòng", out)
        self.assertNotIn("dataframe", out)
        self.assertIn("chưa xác định chắc chắn", out)
        out = self._run("vllm", "Agent stopped due to iteration limit or time limit.", "Số dòng sau khi lọc: 5")
        self.assertIn("chưa xác định chắc chắn", out)

    def test_vllm_meta_line_removed_rest_kept(self):
        obs = "Số dòng sau khi lọc: 2\n" + OBS
        self.assertEqual(self._run("vllm", "Agent stopped due to iteration limit or time limit.", obs), OBS)
        out = "Số lượng dòng: 2\nNăm 2020 (35.60) cao hơn năm 2019 (33.65)."
        self.assertEqual(self._run("vllm", out), "Năm 2020 (35.60) cao hơn năm 2019 (33.65).")

    def test_vllm_meta_number_not_a_source(self):
        # "13" chỉ có ở dòng đếm → Final Answer nói "13 năm" không được coi là có nguồn
        obs = "Số dòng sau khi lọc: 13\n" + OBS
        self.assertEqual(self._run("vllm", "Có 13 năm, năm 2020 là 35.60, năm 2019 là 33.65.", obs), OBS)

    def test_count_of_entities_kept(self):
        obs = "Số giảng viên tên Huy: 16\n11  Bùi Hữu Huy"
        self.assertEqual(A._agent_strip_meta(obs), obs)
        self.assertEqual(A._agent_strip_meta("Tổng số bản ghi: 3\nShape: (3, 4)\nlen(df) = 3\nX"), "X")

    def test_ollama_unchanged(self):
        self.assertEqual(self._run("ollama", "Năm 2020 (35.60) cao hơn năm 2019 (33.65)."), OBS)


class TestDebugObservationY2030(unittest.TestCase):
    """[y2030] bản in gỡ lỗi "Kết quả lọc năm 2030: … ? False" (production 12/10) không được hiện cho người dùng."""
    def test_filter_debug_print_blocked(self):
        obs = ("Kết quả lọc năm 2030:\nKhông tìm thấy dữ liệu.\n"
               "Có năm 2030 trong bất kỳ ngành nào không? False")
        self.assertRegex(obs, A._AGENT_DEBUG_RE)
        out = A._agent_safe_observation(obs, "Điểm chuẩn Công nghệ thông tin 2030")
        self.assertNotIn("False", out)
        self.assertNotIn("Kết quả lọc", out)

    def test_normal_text_not_flagged(self):
        for t in ("Điểm chuẩn ngành Công nghệ thông tin năm 2025 là 25.89.",
                  "Câu trả lời: Đúng/Sai tùy phương thức", "Có 16 giảng viên tên Huy."):
            self.assertIsNone(A._AGENT_DEBUG_RE.search(t), t)


if __name__ == "__main__":
    unittest.main()
