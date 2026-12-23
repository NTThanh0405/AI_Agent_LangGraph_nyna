# app/agent/models.py
# Chọn model theo từng agent từ config/agents.yaml. File sai (thiếu agent, số bước <= 0,
# timeout <= 0, agent không biết) thì báo lỗi ngay khi khởi động, không đợi đến lúc có người hỏi.

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

import yaml

# "designer" chỉ còn để agents.yaml cũ (còn khối designer) vẫn đọc được: dashboard nay dựng bằng code
# (node dashboard), không còn agent designer trong graph.
AGENT_NAMES = ("supervisor", "analyst", "coder", "designer", "reviewer")
REQUIRED_AGENTS = ("supervisor", "analyst", "coder")  # reviewer là tuỳ chọn

AGENTS_CONFIG_PATH = Path(os.environ.get("AGENTS_CONFIG", "config/agents.yaml"))


class AgentConfigError(ValueError):
    """config/agents.yaml sai."""


@dataclass(frozen=True)
class AgentSpec:
    name: str
    enabled: bool
    model: str
    max_steps: int
    timeout_seconds: int
    temperature: Optional[float]
    max_tokens: int
    effort: Optional[str] = None  # output_config.effort (low/medium/high...); None = mặc định của model
    # Khoá riêng của từng agent ngoài các khoá chung ở trên (vd reviewer.mode); không kiểm tra ở đây
    options: dict = field(default_factory=dict)


@dataclass(frozen=True)
class AgentsConfig:
    agents: dict[str, AgentSpec]
    max_handoffs: int

    def get(self, name: str) -> AgentSpec:
        try:
            return self.agents[name]
        except KeyError:
            raise AgentConfigError(f"agent không có trong config: {name!r}") from None


_COMMON_KEYS = {"enabled", "model", "max_steps", "timeout_seconds", "temperature", "max_tokens", "effort"}
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")


def _effort(value, key: str, agent: str) -> Optional[str]:
    if value is None:
        return None
    if value not in EFFORT_LEVELS:
        raise AgentConfigError(f"{agent}.{key} phải là một trong {EFFORT_LEVELS}, nhận {value!r}")
    return value


def _pos_int(value, name: str, agent: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise AgentConfigError(f"{agent}.{name} phải là số nguyên dương, nhận {value!r}")
    return value


def _check_deep(raw: dict, agent: str) -> None:
    """Khoá tuỳ chọn của chế độ phân tích sâu (deep_*): chỉ kiểm khi có deep_model."""
    deep = raw.get("deep_model")
    if deep is None:
        return
    if not isinstance(deep, str) or not deep.strip():
        raise AgentConfigError(f"{agent}.deep_model phải là tên model")
    _effort(raw.get("deep_effort"), "deep_effort", agent)
    for key in ("deep_max_tokens", "deep_timeout_seconds"):
        if raw.get(key) is not None:
            _pos_int(raw[key], key, agent)
    intents = raw.get("deep_intents", [])
    if not isinstance(intents, list) or not all(isinstance(i, str) and i for i in intents):
        raise AgentConfigError(f"{agent}.deep_intents phải là danh sách intent")


def parse_agents_config(data: dict) -> AgentsConfig:
    if not isinstance(data, dict) or not isinstance(data.get("agents"), dict):
        raise AgentConfigError("thiếu mục 'agents'")
    default = data.get("default") or {}
    unknown = set(data["agents"]) - set(AGENT_NAMES)
    if unknown:
        raise AgentConfigError(f"agent không hợp lệ: {sorted(unknown)}")
    specs: dict[str, AgentSpec] = {}
    for name, raw in data["agents"].items():
        raw = {**default, **(raw or {})}
        model = raw.get("model")
        if not isinstance(model, str) or not model.strip():
            raise AgentConfigError(f"{name}.model bị thiếu")
        temp = raw.get("temperature")
        if temp is not None and (isinstance(temp, bool) or not isinstance(temp, (int, float)) or not 0 <= temp <= 1):
            raise AgentConfigError(f"{name}.temperature phải trong khoảng 0-1")
        fast_model = raw.get("fast_model")
        if fast_model is not None and (not isinstance(fast_model, str) or not fast_model.strip()):
            raise AgentConfigError(f"{name}.fast_model phải là tên model")
        _effort(raw.get("fast_effort"), "fast_effort", name)
        _check_deep(raw, name)
        specs[name] = AgentSpec(
            name=name,
            enabled=bool(raw.get("enabled", True)),
            model=model.strip(),
            max_steps=_pos_int(raw.get("max_steps"), "max_steps", name),
            timeout_seconds=_pos_int(raw.get("timeout_seconds"), "timeout_seconds", name),
            temperature=None if temp is None else float(temp),
            max_tokens=_pos_int(raw.get("max_tokens", 4096), "max_tokens", name),
            effort=_effort(raw.get("effort"), "effort", name),
            options={k: v for k, v in raw.items() if k not in _COMMON_KEYS},
        )
    for name in REQUIRED_AGENTS:
        if name not in specs:
            raise AgentConfigError(f"thiếu agent bắt buộc: {name}")
        if not specs[name].enabled:
            raise AgentConfigError(f"agent {name} là bắt buộc, không được tắt")
    return AgentsConfig(agents=specs, max_handoffs=_pos_int(data.get("max_handoffs", 8), "max_handoffs", "root"))


@lru_cache(maxsize=1)
def load_agents_config(path: Optional[str] = None) -> AgentsConfig:
    p = Path(path) if path else AGENTS_CONFIG_PATH
    with p.open(encoding="utf-8") as f:
        return parse_agents_config(yaml.safe_load(f))


def get_model(agent: str, fast: bool = False, deep: bool = False):
    """Trả ChatAnthropic cho agent. Import muộn để test cấu hình không cần cài langchain.
    fast=True: dùng fast_model / fast_effort của agent (agents.yaml) cho câu hỏi đã có tool viết sẵn;
    agent không khai fast_model thì dùng model thường.
    deep=True: dùng deep_model / deep_effort / deep_max_tokens / deep_timeout_seconds (chế độ phân tích sâu);
    chỉ thử lại 1 lần để một lần quá giờ không ăn hết thời gian của cả lượt hỏi."""
    from langchain_anthropic import ChatAnthropic

    from app.config import get_settings

    spec = load_agents_config().get(agent)
    s = get_settings()
    o = spec.options
    model, effort, max_tokens, timeout, retries = spec.model, spec.effort, spec.max_tokens, spec.timeout_seconds, 2
    if deep and o.get("deep_model"):
        model, effort = o["deep_model"].strip(), o.get("deep_effort")
        max_tokens = o.get("deep_max_tokens") or max_tokens
        timeout = o.get("deep_timeout_seconds") or timeout
        retries = 1
    elif fast and o.get("fast_model"):
        model = o["fast_model"].strip()
        effort = o.get("fast_effort")
    kwargs = dict(
        model=model,
        api_key=s.anthropic_api_key,
        max_tokens=max_tokens,
        timeout=timeout,
        max_retries=retries,
    )
    if spec.temperature is not None:
        kwargs["temperature"] = spec.temperature
    if effort:
        kwargs["effort"] = effort  # langchain-anthropic đổi thành output_config.effort
    return ChatAnthropic(**kwargs)


def has_fast_model(agent: str) -> bool:
    return bool(load_agents_config().get(agent).options.get("fast_model"))


def deep_intents(agent: str) -> tuple[str, ...]:
    """Các intent được soạn bằng deep_model; () nếu agent không khai deep_model (tắt chế độ phân tích sâu)."""
    o = load_agents_config().get(agent).options
    return tuple(o.get("deep_intents") or ()) if o.get("deep_model") else ()


def deep_timeout(agent: str) -> int:
    spec = load_agents_config().get(agent)
    return spec.options.get("deep_timeout_seconds") or spec.timeout_seconds


def recursion_limit(cfg: Optional[AgentsConfig] = None) -> int:
    """Số node tối đa LangGraph cho phép chạy trong một lượt hỏi.
    Mỗi lượt chuyển giao tính 1 node supervisor + 1 node agent; mỗi bước tool của worker tính 2 node
    (LLM + chạy tool). Cộng thêm chỗ cho node dashboard, chat, reviewer. Vượt thì runner trả "câu hỏi quá phức tạp"."""
    cfg = cfg or load_agents_config()
    tool_steps = cfg.get("coder").max_steps
    return cfg.max_handoffs * 2 + tool_steps * 2 + 6
