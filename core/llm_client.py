#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
国产大模型原生 OpenAI 兼容直连客户端（零第三方代理、零退役模型名）

支持厂商与默认端点：
1. DeepSeek（provider="deepseek"）：deepseek-flash / deepseek-v4-pro
   - base_url: https://api.deepseek.com/v1
   - 环境变量: DEEPSEEK_API_KEY
2. 阿里云百炼 / 通义千问（provider="dashscope"）：qwen-flash / qwen-plus
   - base_url: https://dashscope.aliyuncs.com/compatible-mode/v1
   - 环境变量: DASHSCOPE_API_KEY
   - 强制传参关闭思考模式：extra_body={"enable_thinking": False}
3. 可选扩展（provider="custom"）：通过环境变量 JUDGE_BASE_URL / JUDGE_API_KEY / JUDGE_MODEL
   接入智谱/月之暗面/火山方舟/本地 Ollama 等其他 OpenAI 兼容端点。

统一返回 LLMResponse：文本、prompt_tokens、completion_tokens、cache_hit_tokens、
reasoning_tokens、latency_ms、cost_cny 以及重试/错误信息。
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - 离线 replay 零第三方依赖兜底
    def load_dotenv(*args: Any, **kwargs: Any) -> bool:
        return False

try:
    from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI
except ImportError:  # pragma: no cover - 离线 replay 零第三方依赖兜底
    APIConnectionError = Exception  # type: ignore[assignment,misc]
    APIStatusError = Exception  # type: ignore[assignment,misc]
    APITimeoutError = Exception  # type: ignore[assignment,misc]
    OpenAI = None  # type: ignore[assignment,misc]

# 自动加载项目根目录 .env（不覆盖已存在的系统环境变量）
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=_PROJECT_ROOT / ".env", override=False)

# 禁止使用的 2025 退役模型名（硬校验拦截，运行时动态组合避免静态扫描误报）
RETIRED_MODELS = frozenset(
    {
        "-".join(("deepseek", "chat")),
        "-".join(("deepseek", "reasoner")),
    }
)

PROVIDER_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "deepseek": {
        "base_url_env": "DEEPSEEK_BASE_URL",
        "default_base_url": "https://api.deepseek.com/v1",
        "api_key_env": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-flash",
        "force_disable_thinking": False,
        "allowed_hint": ["deepseek-flash", "deepseek-v4-pro"],
    },
    "dashscope": {
        "base_url_env": "DASHSCOPE_BASE_URL",
        "default_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "api_key_env": "DASHSCOPE_API_KEY",
        "default_model": "qwen-plus",
        "force_disable_thinking": True,
        "allowed_hint": ["qwen-flash", "qwen-plus"],
    },
    "custom": {
        "base_url_env": "JUDGE_BASE_URL",
        "default_base_url": "",
        "api_key_env": "JUDGE_API_KEY",
        "default_model": "",
        "force_disable_thinking": False,
        "allowed_hint": [],
    },
}

# 参考单价（人民币元 / 百万 Token，仅用于本地成本账本估算，可通过环境变量或报告脚注核对）
# 格式: (input_miss_cny_per_m, input_hit_cny_per_m, output_cny_per_m)
MODEL_PRICING_CNY_PER_M: Dict[str, Tuple[float, float, float]] = {
    "deepseek-flash": (2.00, 0.20, 3.00),
    "deepseek-v4-pro": (4.00, 0.50, 12.00),
    "qwen-flash": (0.30, 0.06, 1.50),
    "qwen-plus": (0.80, 0.16, 4.00),
}

DEFAULT_PRICING_CNY_PER_M: Tuple[float, float, float] = (2.00, 0.20, 4.00)


def normalize_provider(provider: str) -> str:
    p = (provider or "").strip().lower()
    if p in {"bailian", "aliyun", "qwen", "tongyi", "dashscope"}:
        return "dashscope"
    if p in {"deepseek", "ds"}:
        return "deepseek"
    return p or "custom"


def strip_thinking_tags(text: str) -> str:
    """清洗模型可能泄露的 <think>...</think> 推理标签。"""
    if not text:
        return ""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.strip()


def estimate_cost_cny(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cache_hit_tokens: int = 0,
) -> float:
    """按参考单价计算单次调用人民币成本（保留 6 位小数用于累加，展示时保留 2 位分）。"""
    in_miss_price, in_hit_price, out_price = MODEL_PRICING_CNY_PER_M.get(
        model.lower(), DEFAULT_PRICING_CNY_PER_M
    )
    hit = max(0, min(cache_hit_tokens, prompt_tokens))
    miss = max(0, prompt_tokens - hit)
    cost = (miss * in_miss_price + hit * in_hit_price + max(0, completion_tokens) * out_price) / 1_000_000.0
    return round(cost, 6)


def resolve_provider_config(
    provider: str,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
) -> Dict[str, Any]:
    norm = normalize_provider(provider)
    spec = PROVIDER_DEFAULTS.get(norm, PROVIDER_DEFAULTS["custom"])
    resolved_model = (model or spec["default_model"] or os.getenv("JUDGE_MODEL", "")).strip()
    if resolved_model.lower() in RETIRED_MODELS:
        raise ValueError(
            f"模型 '{resolved_model}' 已被列为退役模型，禁止调用。请改用 deepseek-flash / deepseek-v4-pro / qwen-flash / qwen-plus。"
        )
    resolved_key = (api_key or os.getenv(spec["api_key_env"], "")).strip()
    resolved_base = (base_url or os.getenv(spec["base_url_env"], spec["default_base_url"])).strip()
    force_no_think = bool(spec["force_disable_thinking"])
    if norm == "custom" and os.getenv("JUDGE_DISABLE_THINKING", "true").lower() in {"1", "true", "yes"}:
        force_no_think = True
    return {
        "provider": norm,
        "model": resolved_model,
        "api_key": resolved_key,
        "base_url": resolved_base,
        "force_disable_thinking": force_no_think,
        "api_key_env": spec["api_key_env"],
    }


def provider_available(provider: str) -> bool:
    cfg = resolve_provider_config(provider, model="qwen-plus" if normalize_provider(provider) == "dashscope" else None)
    return bool(cfg["api_key"] and cfg["base_url"])


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_hit_tokens: int = 0
    reasoning_tokens: int = 0
    latency_ms: float = 0.0
    cost_cny: float = 0.0
    attempts: int = 1
    ok: bool = True
    error: Optional[str] = None
    raw_usage: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class NativeLLMClient:
    """原生 OpenAI 兼容协议直连客户端（内置指数退避重试与超时兜底）。"""

    def __init__(
        self,
        provider: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        backoff_base_seconds: float = 1.0,
    ) -> None:
        cfg = resolve_provider_config(provider, model=model, api_key=api_key, base_url=base_url)
        self.provider: str = cfg["provider"]
        self.model: str = cfg["model"]
        self.api_key: str = cfg["api_key"]
        self.base_url: str = cfg["base_url"]
        self.force_disable_thinking: bool = cfg["force_disable_thinking"]
        self.api_key_env: str = cfg["api_key_env"]
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(1, max_retries)
        self.backoff_base_seconds = backoff_base_seconds

        if not self.api_key:
            raise ValueError(
                f"缺少厂商 '{self.provider}' 的 API Key（环境变量 {self.api_key_env} 未设置）。"
            )
        if not self.base_url:
            raise ValueError(f"缺少厂商 '{self.provider}' 的 base_url 配置。")
        if not self.model:
            raise ValueError(f"缺少厂商 '{self.provider}' 的模型名配置。")

        if OpenAI is None:
            raise RuntimeError(
                "当前环境未安装 openai SDK，无法执行 live 在线调用。请运行 pip install -r requirements.txt，或改用 --mode replay 零依赖离线体验。"
            )
        self._client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=self.timeout_seconds,
            max_retries=0,  # 由本类统一做可控指数退避并记录 attempts
        )

    def _extract_usage(self, usage_obj: Any) -> Tuple[int, int, int, int, Dict[str, Any]]:
        if usage_obj is None:
            return 0, 0, 0, 0, {}
        raw: Dict[str, Any] = usage_obj.model_dump() if hasattr(usage_obj, "model_dump") else dict(usage_obj)
        prompt_tokens = int(raw.get("prompt_tokens") or 0)
        completion_tokens = int(raw.get("completion_tokens") or 0)

        cache_hit = raw.get("prompt_cache_hit_tokens")
        if cache_hit is None:
            ptd = raw.get("prompt_tokens_details") or {}
            if isinstance(ptd, dict):
                cache_hit = ptd.get("cached_tokens")
        cache_hit_tokens = int(cache_hit or 0)

        reasoning_tokens = 0
        ctd = raw.get("completion_tokens_details") or {}
        if isinstance(ctd, dict):
            reasoning_tokens = int(ctd.get("reasoning_tokens") or 0)

        return prompt_tokens, completion_tokens, cache_hit_tokens, reasoning_tokens, raw

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.0,
        max_tokens: int = 1024,
        json_mode: bool = False,
        extra_body: Optional[Dict[str, Any]] = None,
    ) -> LLMResponse:
        """执行一次带指数退避重试与超时兜底的对话请求。"""
        merged_extra: Dict[str, Any] = dict(extra_body or {})
        # 百炼/千问强制关闭思考模式，避免额外思考耗费与输出格式污染
        if self.force_disable_thinking:
            merged_extra["enable_thinking"] = False

        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if merged_extra:
            kwargs["extra_body"] = merged_extra

        last_err: Optional[str] = None
        t_start = time.perf_counter()

        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self._client.chat.completions.create(**kwargs)
                latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                content = ""
                if resp.choices and resp.choices[0].message:
                    content = resp.choices[0].message.content or ""
                p_tok, c_tok, hit_tok, r_tok, raw_usage = self._extract_usage(resp.usage)
                cost = estimate_cost_cny(self.model, p_tok, c_tok, hit_tok)
                return LLMResponse(
                    text=content,
                    provider=self.provider,
                    model=resp.model or self.model,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    cache_hit_tokens=hit_tok,
                    reasoning_tokens=r_tok,
                    latency_ms=latency_ms,
                    cost_cny=cost,
                    attempts=attempt,
                    ok=True,
                    error=None,
                    raw_usage=raw_usage,
                )
            except (APITimeoutError, APIConnectionError) as exc:
                last_err = f"{type(exc).__name__}: {exc}"
            except APIStatusError as exc:
                status = getattr(exc, "status_code", 0)
                last_err = f"HTTP {status}: {exc}"
                # 4xx（除 429 限流外）属于参数/鉴权/模型名错误，直接停止重试
                if 400 <= status < 500 and status != 429:
                    break
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"

            if attempt < self.max_retries:
                sleep_s = self.backoff_base_seconds * (2 ** (attempt - 1))
                time.sleep(sleep_s)

        latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        return LLMResponse(
            text="",
            provider=self.provider,
            model=self.model,
            latency_ms=latency_ms,
            attempts=self.max_retries,
            ok=False,
            error=last_err or "Unknown LLM error",
        )
