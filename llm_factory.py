"""[L0-MODEL-SWITCH 07/10] Tạo client LLM chat dùng chung cho api8018.py và conflict_detection.py.

Ollama `qwen2.5:14b-instruct-ctx16k` đã mất trên 10.2.13.58 (06/10) → mặc định chuyển sang vLLM
`qwen3.5-35b-a3b-int4` (OpenAI-compatible). Nhánh Ollama GIỮ NGUYÊN tham số cũ để quay lại được
mà không sửa code: đặt `LLM_BACKEND=ollama` (+ `CHAT_MODEL`/`AGENT_MODEL` cũ) rồi restart.
Xem docs/MEM_doi_model_LLM.md.

Vai trò (role):
  - "synth"    câu trả lời cuối (llm trong api8018)
  - "agent"    pandas agent (agent_llm)
  - "router"   router chọn bảng/RAG, cần JSON (router_llm)
  - "conflict" phân tích xung đột văn bản (conflict_detection), cần JSON
  - "metadata" trích metadata văn bản khi nạp PDF (pipeline_pdf), cần JSON

Biến môi trường:
  chung  : LLM_BACKEND = vllm (mặc định) | ollama
  vllm   : LLM_BASE_URL, LLM_SECKEY (header x-ollama-seckey), LLM_CHAT_MODEL, LLM_AGENT_MODEL,
           LLM_MAX_TOKENS_<ROLE>, LLM_TIMEOUT_<ROLE>, LLM_MAX_RETRIES
  ollama : OLLAMA_SERVER, OLLAMA_SECKEY, CHAT_MODEL, AGENT_MODEL, AGENT_KEEP_ALIVE (như trước L0)
Tên model của vLLM dùng biến RIÊNG (LLM_CHAT_MODEL) để `.env` cũ còn CHAT_MODEL=qwen2.5 không
làm vLLM gọi nhầm model, và để đổi qua lại chỉ cần đổi LLM_BACKEND.
Không import langchain_openai / langchain_ollama ở đầu file: chỉ nạp nhánh đang dùng.
"""
from __future__ import annotations

import os
import re

BACKENDS = ("vllm", "ollama")
DEFAULT_BACKEND = "vllm"

DEFAULT_VLLM_BASE_URL = "http://10.2.13.58:8037/vllm/v1"
DEFAULT_VLLM_MODEL = "qwen3.5-35b-a3b-int4"
DEFAULT_OLLAMA_SERVER = "http://10.2.13.58:8037/ollama"
DEFAULT_OLLAMA_MODEL = "qwen2.5:14b-instruct-ctx16k"

# Trần độ dài đầu ra + timeout theo vai trò (chỉ nhánh vLLM). num_predict=-1 của Ollama KHÔNG
# được chuyển thành "vô hạn": vLLM max_model_len 32768 — câu sinh lố sẽ chiếm GPU dùng chung.
DEFAULT_MAX_TOKENS = {"synth": 1024, "agent": 512, "router": 128, "conflict": 512, "metadata": 512,
                      "rewrite": 160}   # [cq1] viết lại câu nối tiếp khó (JSON ngắn)
# [L0-MODEL-SWITCH 07/10] ReAct với qwen3.5 (vai trò agent): model viết "Action Input: <code>" rồi TỰ BỊA kết
# quả, viết tiếp "Thought: … Final Answer" trong CÙNG lượt (không có dòng "Observation:" nên stop của agent không
# bắt) → parser báo OUTPUT_PARSING_FAILURE, code không chạy (eval #11 07/10). Dùng stop "\nThought:" thì hỏng
# kiểu khác (model hay viết văn xuôi rồi mới "Thought: …\nAction:" → bị cắt mất Action, eval #22).
# → Cắt SAU khi đã có "Action Input:": bỏ từ "\nThought:" / "\nObservation" / "\nFinal Answer:" đầu tiên phía sau.
TRUNCATE_AFTER_ACTION_ROLES = ("agent",)
_AFTER_ACTION_RE = re.compile(r"\n\s*(?:Thought:|Observation|Final Answer:)")


def truncate_after_action(text):
    if not isinstance(text, str):
        return text
    k = text.find("Action Input:")
    if k < 0:
        return text
    m = _AFTER_ACTION_RE.search(text, k)
    return text[:m.start()] if m else text


DEFAULT_TIMEOUT_S = {"synth": 60, "agent": 60, "router": 15, "conflict": 120, "metadata": 60, "rewrite": 3}
JSON_ROLES = ("router", "conflict", "metadata", "rewrite")

_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)
_THINK_OPEN_RE = re.compile(r"^\s*<think>.*", re.S)   # thẻ mở không đóng (bị cắt bởi max_tokens)


def backend() -> str:
    b = (os.getenv("LLM_BACKEND") or DEFAULT_BACKEND).strip().lower()
    if b not in BACKENDS:
        raise ValueError(f"LLM_BACKEND={b!r} không hợp lệ (chọn: {', '.join(BACKENDS)})")
    return b


def strip_think(text):
    """Bỏ khối <think>…</think> (phòng hờ khi tắt thinking không có tác dụng)."""
    if not isinstance(text, str) or "<think>" not in text:
        return text
    out = _THINK_RE.sub("", text)
    if "<think>" in out:
        out = _THINK_OPEN_RE.sub("", out)
    return out.lstrip()


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def vllm_settings(role: str) -> dict:
    """Tham số nhánh vLLM cho 1 vai trò (không chứa khóa — khóa đọc riêng)."""
    chat_model = os.getenv("LLM_CHAT_MODEL") or DEFAULT_VLLM_MODEL
    model = (os.getenv("LLM_AGENT_MODEL") or chat_model) if role in ("agent", "router") else chat_model
    up = role.upper()
    return {
        "base_url": os.getenv("LLM_BASE_URL") or DEFAULT_VLLM_BASE_URL,
        "model": model,
        "max_tokens": _int_env(f"LLM_MAX_TOKENS_{up}", DEFAULT_MAX_TOKENS[role]),
        "timeout": _int_env(f"LLM_TIMEOUT_{up}", DEFAULT_TIMEOUT_S[role]),
        # [cq1] rewrite nằm trên đường /ask: không thử lại (timeout 3 s là trần thật)
        "max_retries": 0 if role == "rewrite" else _int_env("LLM_MAX_RETRIES", 1),
        "json": role in JSON_ROLES,
    }


def ollama_settings(role: str) -> dict:
    key = os.getenv("OLLAMA_SECKEY", "research")
    return {
        "base_url": os.getenv("OLLAMA_SERVER", DEFAULT_OLLAMA_SERVER),
        "chat_model": os.getenv("CHAT_MODEL", DEFAULT_OLLAMA_MODEL),
        "agent_model": os.getenv("AGENT_MODEL", DEFAULT_OLLAMA_MODEL),
        "conflict_model": os.getenv("CONFLICT_LLM_MODEL", DEFAULT_OLLAMA_MODEL),
        "metadata_model": os.getenv("METADATA_MODEL", DEFAULT_OLLAMA_MODEL),
        "keep_alive": os.getenv("AGENT_KEEP_ALIVE", "30s"),
        "client_kwargs": {"headers": {"x-ollama-seckey": key}},
    }


def _vllm_key() -> str:
    # Khóa vLLM riêng; thiếu thì dùng OLLAMA_SECKEY (cùng proxy 8037) như hành vi trước L0.
    return os.getenv("LLM_SECKEY") or os.getenv("OLLAMA_SECKEY", "research")


def _make_vllm(role: str):
    from langchain_core.outputs import ChatResult
    from langchain_openai.chat_models.base import BaseChatOpenAI

    class VllmChat(BaseChatOpenAI):
        """BaseChatOpenAI gửi `max_tokens` (ChatOpenAI đổi thành max_completion_tokens) và lọc <think>."""

        truncate_after_action: bool = False

        @property
        def _llm_type(self) -> str:
            return "vllm-openai"

        def _create_chat_result(self, response, generation_info=None) -> ChatResult:
            result = super()._create_chat_result(response, generation_info)
            for gen in result.generations:
                msg = gen.message
                if not isinstance(msg.content, str):
                    continue
                new = strip_think(msg.content)
                if self.truncate_after_action:
                    new = truncate_after_action(new)
                if new != msg.content:
                    msg.content = new
                    gen.text = new
            return result

    s = vllm_settings(role)
    model_kwargs = {"response_format": {"type": "json_object"}} if s["json"] else {}
    return VllmChat(
        model=s["model"],
        base_url=s["base_url"],
        api_key="not-used",                     # vLLM xác thực qua header của proxy, không qua api_key
        default_headers={"x-ollama-seckey": _vllm_key()},
        temperature=0,
        max_tokens=s["max_tokens"],
        timeout=s["timeout"],
        max_retries=s["max_retries"],
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        model_kwargs=model_kwargs,
        truncate_after_action=role in TRUNCATE_AFTER_ACTION_ROLES,
        # AgentExecutor gọi qua stream() → không qua _create_chat_result; tắt stream để luôn cắt/lọc được.
        disable_streaming=role in TRUNCATE_AFTER_ACTION_ROLES,
    )


def _make_ollama(role: str):
    """Y NGUYÊN tham số trước L0 (api8018.py llm/agent_llm/router_llm, conflict_detection)."""
    from langchain_ollama import ChatOllama

    s = ollama_settings(role)
    if role == "synth":
        return ChatOllama(
            model=s["chat_model"], temperature=0, base_url=s["base_url"],
            stop=["<|im_end|>", "<|endoftext|>", "User:"],
            num_predict=-1,
            client_kwargs=s["client_kwargs"],
        )
    if role == "agent":
        return ChatOllama(model=s["agent_model"], temperature=0, base_url=s["base_url"],
                          keep_alive=s["keep_alive"], client_kwargs=s["client_kwargs"])
    if role in ("router", "rewrite"):
        try:
            return ChatOllama(model=s["agent_model"], temperature=0, base_url=s["base_url"],
                              format="json", keep_alive=s["keep_alive"], client_kwargs=s["client_kwargs"])
        except TypeError:
            return _make_ollama("agent")
    if role == "conflict":
        try:
            return ChatOllama(model=s["conflict_model"], temperature=0, base_url=s["base_url"],
                              client_kwargs=s["client_kwargs"], format="json")
        except TypeError:
            return ChatOllama(model=s["conflict_model"], temperature=0, base_url=s["base_url"],
                              client_kwargs=s["client_kwargs"])
    if role == "metadata":   # = pipeline_pdf.py trước L0
        return ChatOllama(model=s["metadata_model"], temperature=0, base_url=s["base_url"],
                          format="json", client_kwargs=s["client_kwargs"])
    raise ValueError(f"role không hợp lệ: {role!r}")


def make_chat(role: str, backend_name: str | None = None):
    if role not in DEFAULT_MAX_TOKENS:
        raise ValueError(f"role không hợp lệ: {role!r}")
    b = backend_name or backend()
    return _make_vllm(role) if b == "vllm" else _make_ollama(role)


def model_name(role: str, backend_name: str | None = None) -> str:
    b = backend_name or backend()
    if b == "vllm":
        return vllm_settings(role)["model"]
    s = ollama_settings(role)
    return {"synth": s["chat_model"], "conflict": s["conflict_model"],
            "metadata": s["metadata_model"]}.get(role, s["agent_model"])


def describe() -> str:
    """1 dòng log lúc khởi động (KHÔNG in khóa)."""
    b = backend()
    if b == "vllm":
        s = vllm_settings("synth")
        key_src = "LLM_SECKEY" if os.getenv("LLM_SECKEY") else "OLLAMA_SECKEY(mặc định)"
        return (f"LLM_BACKEND=vllm base_url={s['base_url']} chat={s['model']} "
                f"agent={vllm_settings('agent')['model']} khóa={key_src}")
    s = ollama_settings("synth")
    return f"LLM_BACKEND=ollama base_url={s['base_url']} chat={s['chat_model']} agent={s['agent_model']}"
