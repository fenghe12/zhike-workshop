"""Shared base utilities and strict 4-agent registry."""
from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

ALLOWED_AGENT_NAMES = (
    "CourseDirectorAgent",
    "PedagogyLecturerAgent",
    "VisualCodeAgent",
    "GestureEmbodimentAgent",
)

_SANITIZE_REPLACEMENTS = [
    ("\u7ed3\u8bba\uff1a", ""),
    ("\u7ed3\u8bba:", ""),
    ("\u800c\u4e0d\u662f", "\u5e76\u975e"),
    ("\u800c\u975e", "\u5e76\u975e"),
    ("\u4e0d\u662f", "\u5e76\u975e"),
    ("\u800c\u662f", "\uff0c\u5b9e\u4e3a"),
    ("\u8bda\u5b9e", "\u5982\u5b9e"),
    ("\u8fb9\u754c", "\u533a\u95f4\u7aef\u70b9"),
    ("\u8bc1\u636e", "\u4f9d\u636e"),
    ("\u53e3\u5f84", "\u6807\u51c6"),
    ("\u515c\u5e95", "\u9ed8\u8ba4\u5904\u7406"),
    ("\u843d\u76d8", "\u5199\u5165\u78c1\u76d8"),
    ("\u95ed\u73af", "\u5b8c\u6574\u6d41\u7a0b"),
    ("\u75db\u70b9", "\u96be\u70b9"),
    ("\u6839\u56e0", "\u539f\u56e0"),
    ("\u6536\u53e3", "\u6c47\u603b"),
    ("\u7a33\u5b9a\u6536\u655b", "\u7a33\u5b9a\u8d8b\u7a33"),
    ("\u9707\u8361\u6536\u655b", "\u9707\u8361\u8d8b\u7a33"),
    ("\u5355\u8c03\u6536\u655b", "\u5355\u8c03\u8d8b\u7a33"),
    ("\u6536\u655b", "\u8d8b\u7a33"),
    ("\u7a33\u7a33", "\u5e73\u7a33"),
    ("\u786c\u5199", "\u56fa\u5b9a"),
    ("\u5207\u6362", "\u8f6c\u6362"),
    ("\u5207\u56de", "\u8f6c\u56de"),
    ("\u63a5\u5165", "\u8fde\u63a5"),
    ("\u5361\u987f", "\u505c\u987f"),
    ("\u6838\u9a8c", "\u68c0\u67e5"),
    ("\u94fe\u8def", "\u6d41\u7a0b"),
    ("\u843d\u5730", "\u5b9e\u73b0"),
]


_SUBSCRIPT_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉−îĵĉĝĥŝŵŷ", "0123456789-ijcghswy")


def clean_zh_text(text: str) -> str:
    s = re.sub(r"<think>.*?</think>", "", str(text or ""), flags=re.DOTALL).strip()
    s = re.sub(r"\$([^$\n]{1,40})\$", r"\1", s).replace("$", "")
    s = s.translate(_SUBSCRIPT_MAP).replace("\u0302", "").replace("\u20d7", "")
    s = s.replace("！", "。").replace("!", "。")
    for bad, good in _SANITIZE_REPLACEMENTS:
        s = s.replace(bad, good)
    # Collapse accidental consecutive duplicate 2-4 char Chinese words (e.g. "稳定稳定" -> "稳定")
    s = re.sub(r"([\u4e00-\u9fff]{2,4})\1", r"\1", s)
    s = re.sub(r"[，,]{2,}", "，", s)
    return re.sub(r"\s+", " ", s).strip()


def extract_json_object(raw: str) -> dict[str, Any]:
    s = re.sub(r"<think>.*?</think>", "", str(raw or ""), flags=re.DOTALL).strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    try:
        parsed = json.loads(s)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", s, flags=re.DOTALL)
    if m:
        try:
            parsed = json.loads(m.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {}


def extract_python_block(raw: str) -> str:
    s = re.sub(r"<think>.*?</think>", "", str(raw or ""), flags=re.DOTALL).strip()
    blocks = re.findall(r"```python\s*(.*?)```", s, flags=re.DOTALL)
    if blocks:
        return max(blocks, key=len).strip()
    blocks = re.findall(r"```\s*(.*?)```", s, flags=re.DOTALL)
    if blocks:
        return max(blocks, key=len).strip()
    # Handle truncated/unclosed markdown fence cleanly
    s = re.sub(r"^```(?:python)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    return s.strip()


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    wall_time_s: float = 0.0
    calls: int = 0

    def add(self, prompt_t: int, completion_t: int, dt: float) -> None:
        self.prompt_tokens += int(prompt_t)
        self.completion_tokens += int(completion_t)
        self.wall_time_s = round(self.wall_time_s + float(dt), 4)
        self.calls += 1


class LLMClient:
    """OpenAI-compatible client targeting local/remote Qwen4-35B-A3B-Ultra."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:17900/v1/chat/completions",
        model: str = "qwen4-35b-a3b-ultra",
        timeout_s: float = 180.0,
        enabled: bool = False,
    ) -> None:
        self.base_url = base_url
        self.model = model
        self.timeout_s = float(timeout_s)
        self.enabled = bool(enabled)
        self.usage = TokenUsage()

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> tuple[str, TokenUsage]:
        if not self.enabled:
            raise RuntimeError("LLMClient is disabled; use deterministic mode or enable live Qwen4 endpoint.")
        t0 = time.perf_counter()
        if image_path is not None and image_path.is_file():
            b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
            user_content: Any = [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ]
        else:
            user_content = user_prompt

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        with httpx.Client(timeout=self.timeout_s, trust_env=False) as client:
            resp = client.post(self.base_url, json=payload)
            resp.raise_for_status()
            data = resp.json()

        dt = time.perf_counter() - t0
        content = str(data["choices"][0]["message"]["content"])
        u = data.get("usage", {})
        pt = int(u.get("prompt_tokens", max(1, len(system_prompt + user_prompt) // 2)))
        ct = int(u.get("completion_tokens", max(1, len(content) // 2)))
        self.usage.add(pt, ct, dt)
        return content, TokenUsage(prompt_tokens=pt, completion_tokens=ct, wall_time_s=round(dt, 4), calls=1)


@dataclass
class AgentRegistry:
    """Strictly enforces at most and exactly 4 named SmartCourse agents."""

    agents: dict[str, Any] = field(default_factory=dict)

    def register(self, agent: Any) -> None:
        name = getattr(agent, "name", "")
        if name not in ALLOWED_AGENT_NAMES:
            raise RuntimeError(f"Agent {name!r} violates strict 4-agent constraint: {ALLOWED_AGENT_NAMES}")
        if name not in self.agents and len(self.agents) >= 4:
            raise RuntimeError("Cannot register more than 4 agents in SmartCourse")
        self.agents[name] = agent

    def names(self) -> list[str]:
        return list(self.agents.keys())


class BaseAgent:
    name: str = ""
    system_prompt: str = ""

    def __init__(self, llm: LLMClient | None = None) -> None:
        if self.name not in ALLOWED_AGENT_NAMES:
            raise RuntimeError(f"Invalid agent name {self.name!r}; allowed: {ALLOWED_AGENT_NAMES}")
        self.llm = llm
