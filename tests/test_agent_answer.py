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

    def test_ollama_unchanged(self):
        self.assertEqual(self._run("ollama", "Năm 2020 (35.60) cao hơn năm 2019 (33.65)."), OBS)


if __name__ == "__main__":
    unittest.main()
