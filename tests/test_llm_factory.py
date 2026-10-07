"""[L0-MODEL-SWITCH 07/10] Test llm_factory — tạo client cho CẢ HAI backend, không gọi mạng."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import llm_factory as lf

_CLEAN_ENV = {k: v for k, v in os.environ.items()
              if not k.startswith(("LLM_", "CHAT_MODEL", "AGENT_MODEL", "CONFLICT_LLM", "OLLAMA_SECKEY"))}


class TestBackendSelect(unittest.TestCase):
    def test_default_is_vllm(self):
        with mock.patch.dict(os.environ, _CLEAN_ENV, clear=True):
            self.assertEqual(lf.backend(), "vllm")

    def test_ollama_and_invalid(self):
        with mock.patch.dict(os.environ, {**_CLEAN_ENV, "LLM_BACKEND": "Ollama"}, clear=True):
            self.assertEqual(lf.backend(), "ollama")
        with mock.patch.dict(os.environ, {**_CLEAN_ENV, "LLM_BACKEND": "gpt"}, clear=True):
            with self.assertRaises(ValueError):
                lf.backend()


class TestVllm(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {**_CLEAN_ENV, "LLM_SECKEY": "k-test"}, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_synth_params(self):
        c = lf.make_chat("synth", "vllm")
        self.assertEqual(c.model_name, lf.DEFAULT_VLLM_MODEL)
        self.assertEqual(c.max_tokens, 1024)
        self.assertEqual(c.max_retries, 1)
        self.assertEqual(c.request_timeout, 60)
        self.assertEqual(c.temperature, 0)
        self.assertEqual(c.extra_body, {"chat_template_kwargs": {"enable_thinking": False}})
        self.assertEqual(c.default_headers.get("x-ollama-seckey"), "k-test")
        self.assertNotIn("response_format", c.model_kwargs)
        self.assertIsNone(c.stop)              # stop tokens của Ollama không áp cho vLLM

    def test_router_json_and_caps(self):
        r = lf.make_chat("router", "vllm")
        self.assertEqual(r.model_kwargs.get("response_format"), {"type": "json_object"})
        self.assertEqual(r.max_tokens, 128)
        self.assertEqual(r.request_timeout, 15)
        a = lf.make_chat("agent", "vllm")
        self.assertEqual(a.max_tokens, 512)
        self.assertTrue(a.truncate_after_action)
        self.assertTrue(a.disable_streaming)
        sy = lf.make_chat("synth", "vllm")
        self.assertFalse(sy.truncate_after_action)
        self.assertFalse(sy.disable_streaming)
        self.assertEqual(a.extra_body["chat_template_kwargs"]["enable_thinking"], False)
        cf = lf.make_chat("conflict", "vllm")
        self.assertEqual(cf.model_kwargs.get("response_format"), {"type": "json_object"})
        md = lf.make_chat("metadata", "vllm")
        self.assertEqual((md.model_kwargs.get("response_format"), md.max_tokens), ({"type": "json_object"}, 512))

    def test_env_overrides(self):
        with mock.patch.dict(os.environ, {"LLM_CHAT_MODEL": "m-x", "LLM_AGENT_MODEL": "m-a",
                                          "LLM_MAX_TOKENS_SYNTH": "300", "LLM_BASE_URL": "http://h/v1"}):
            c = lf.make_chat("synth", "vllm")
            self.assertEqual((c.model_name, c.max_tokens, c.openai_api_base), ("m-x", 300, "http://h/v1"))
            self.assertEqual(lf.make_chat("router", "vllm").model_name, "m-a")
            self.assertEqual(lf.model_name("agent", "vllm"), "m-a")

    def test_old_chat_model_env_ignored_by_vllm(self):
        # .env cũ còn CHAT_MODEL=qwen2.5 → vLLM KHÔNG được gọi model đó
        with mock.patch.dict(os.environ, {"CHAT_MODEL": "qwen2.5:14b-instruct-ctx16k"}):
            self.assertEqual(lf.make_chat("synth", "vllm").model_name, lf.DEFAULT_VLLM_MODEL)

    def test_key_falls_back_to_ollama_seckey(self):
        with mock.patch.dict(os.environ, {**_CLEAN_ENV, "OLLAMA_SECKEY": "old-k"}, clear=True):
            self.assertEqual(lf.make_chat("synth", "vllm").default_headers["x-ollama-seckey"], "old-k")

    def test_describe_has_no_key(self):
        self.assertNotIn("k-test", lf.describe())

    def test_think_filtered_in_result(self):
        c = lf.make_chat("synth", "vllm")
        resp = {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "<think>nháp</think>\nĐiểm chuẩn là 25.89."}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
        res = c._create_chat_result(resp)
        self.assertEqual(res.generations[0].message.content, "Điểm chuẩn là 25.89.")
        self.assertEqual(res.generations[0].text, "Điểm chuẩn là 25.89.")


class TestTruncateAfterAction(unittest.TestCase):
    def test_cut_hallucinated_continuation(self):
        t = ("Thought: lọc dữ liệu\nAction: python_repl_ast\nAction Input: print(df.head())\n"
             "Thought: thấy 35.6\nFinal Answer: 35.6")
        self.assertEqual(lf.truncate_after_action(t),
                         "Thought: lọc dữ liệu\nAction: python_repl_ast\nAction Input: print(df.head())")

    def test_prose_before_thought_kept(self):
        # văn xuôi rồi mới "Thought: …\nAction:" (eval #22) — KHÔNG được cắt mất Action
        t = "Lỗi cú pháp, sửa lại.\n\nThought: chạy lại\nAction: python_repl_ast\nAction Input: print(1)"
        self.assertEqual(lf.truncate_after_action(t), t)

    def test_final_only_untouched(self):
        t = "Thought: đủ dữ liệu\nFinal Answer: Năm 2020 cao hơn."
        self.assertEqual(lf.truncate_after_action(t), t)

    def test_applied_in_result(self):
        with mock.patch.dict(os.environ, {**_CLEAN_ENV, "LLM_SECKEY": "k"}, clear=True):
            a = lf.make_chat("agent", "vllm")
        resp = {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant",
                    "content": "Action: python_repl_ast\nAction Input: print(1)\nObservation: 1\nFinal Answer: 1"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
        self.assertEqual(a._create_chat_result(resp).generations[0].message.content,
                         "Action: python_repl_ast\nAction Input: print(1)")


class TestOllamaUnchanged(unittest.TestCase):
    """Nhánh ollama phải y tham số trước L0 (api8018.py.before_l0:735–752)."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {**_CLEAN_ENV, "LLM_BACKEND": "ollama"}, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_synth(self):
        c = lf.make_chat("synth")
        self.assertEqual(c.model, lf.DEFAULT_OLLAMA_MODEL)
        self.assertEqual(c.stop, ["<|im_end|>", "<|endoftext|>", "User:"])
        self.assertEqual(c.num_predict, -1)
        self.assertEqual(c.temperature, 0)
        self.assertEqual(c.client_kwargs["headers"]["x-ollama-seckey"], "research")

    def test_agent_router_conflict(self):
        a = lf.make_chat("agent")
        self.assertEqual(a.keep_alive, "30s")
        self.assertIsNone(a.format)
        r = lf.make_chat("router")
        self.assertEqual(r.format, "json")
        cf = lf.make_chat("conflict")
        self.assertEqual(cf.format, "json")
        md = lf.make_chat("metadata")
        self.assertEqual((md.format, md.model, md.keep_alive), ("json", lf.DEFAULT_OLLAMA_MODEL, None))

    def test_models_from_env(self):
        with mock.patch.dict(os.environ, {"CHAT_MODEL": "c1", "AGENT_MODEL": "a1"}):
            self.assertEqual(lf.make_chat("synth").model, "c1")
            self.assertEqual(lf.make_chat("router").model, "a1")
            self.assertEqual(lf.model_name("synth"), "c1")


class TestStripThink(unittest.TestCase):
    def test_cases(self):
        self.assertEqual(lf.strip_think("abc"), "abc")
        self.assertEqual(lf.strip_think("<think>x\ny</think>  Kết quả"), "Kết quả")
        self.assertEqual(lf.strip_think("<think>bị cắt giữa chừng"), "")
        self.assertIsNone(lf.strip_think(None))


if __name__ == "__main__":
    unittest.main()
