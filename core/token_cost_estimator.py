#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
2026 年 12 月国产大模型牌价、前缀缓存与 B 端企业分级路由成本账本工具（Demo 2 · S2 升级版）

功能：
1. 内置 2026 年 12 月国产主流模型公开牌价与前缀缓存折扣（覆盖 deepseek-flash 标准/空闲、
   qwen-flash、qwen-plus、deepseek-v4-pro 旗舰对照、qwen4-max 旗舰对照）。
2. 自动核算 40 题黄金评测单次及 10 轮迭代总成本（优先读取 eval/runs/after_raw.jsonl 真实 Token）。
3. 核算百人企业月均 44,000 次问答（154.00M Tokens/月，默认 50% 前缀缓存命中）采用
   「80% 轻量 + 20% 均衡」分级路由对比全量旗舰（¥1,782.00/月）的精确降本账本。
4. 所有金额严格精确到人民币分（保留两位小数），一键输出 eval/qa_outputs/cost_ledger_2026.md。
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EVAL_RUN = PROJECT_ROOT / "eval" / "runs" / "after_raw.jsonl"
DEFAULT_OUTPUT_MD = PROJECT_ROOT / "eval" / "qa_outputs" / "cost_ledger_2026.md"


@dataclass(frozen=True)
class ModelTariff2026:
    model_id: str
    display_name: str
    tier: str  # 轻量 / 均衡 / 旗舰对照
    vendor: str
    input_miss_cny_per_m: float  # 缓存未命中输入单价（元/百万 Token）
    input_hit_cny_per_m: float   # 前缀缓存命中单价（元/百万 Token）
    output_cny_per_m: float      # 非思考输出单价（元/百万 Token）
    cache_rule_note: str
    compliance_note: str


# 2026 年 12 月国产主流模型公开牌价（人民币元 / 百万 Token，精确到分）
TARIFFS_2026_12: Dict[str, ModelTariff2026] = {
    "qwen-flash": ModelTariff2026(
        model_id="qwen-flash",
        display_name="通义千问 qwen-flash（轻量非思考，≤128K）",
        tier="轻量主力",
        vendor="阿里云百炼",
        input_miss_cny_per_m=0.15,
        input_hit_cny_per_m=0.03,
        output_cny_per_m=1.50,
        cache_rule_note="隐式前缀缓存命中 2 折（20%），静态前缀需 ≥1,024 Token",
        compliance_note="中国大陆节点，支持企业专有云与数据不出境",
    ),
    "qwen-plus": ModelTariff2026(
        model_id="qwen-plus",
        display_name="通义千问 qwen-plus（均衡非思考，≤128K）",
        tier="均衡主力",
        vendor="阿里云百炼",
        input_miss_cny_per_m=0.80,
        input_hit_cny_per_m=0.16,
        output_cny_per_m=2.00,
        cache_rule_note="隐式前缀缓存命中 2 折（20%）；必须关闭思考模式（开启思考输出升至 ¥8.00/M）",
        compliance_note="中国大陆节点，适合复杂多步制度研判与跨厂商裁判",
    ),
    "deepseek-flash-idle": ModelTariff2026(
        model_id="deepseek-flash-idle",
        display_name="DeepSeek deepseek-flash（空闲 5 折 · V4.1-Flash）",
        tier="均衡/离线批处理",
        vendor="DeepSeek 官方",
        input_miss_cny_per_m=1.00,
        input_hit_cny_per_m=0.02,
        output_cny_per_m=4.00,
        cache_rule_note="工作日 12–14/18–次日 9 点及周末节假日全天自动 5 折；缓存命中 ¥0.02/M",
        compliance_note="中国大陆节点，开源权重支持内网私有化部署",
    ),
    "deepseek-flash-std": ModelTariff2026(
        model_id="deepseek-flash-std",
        display_name="DeepSeek deepseek-flash（标准高峰 · V4.1-Flash）",
        tier="均衡/容灾备选",
        vendor="DeepSeek 官方",
        input_miss_cny_per_m=2.00,
        input_hit_cny_per_m=0.04,
        output_cny_per_m=8.00,
        cache_rule_note="自动前缀缓存命中低至 2%（¥0.04/M），强依赖字节恒定静态前缀",
        compliance_note="中国大陆节点，可与阿里云百炼构成跨厂商双活容灾",
    ),
    "deepseek-v4-pro": ModelTariff2026(
        model_id="deepseek-v4-pro",
        display_name="DeepSeek deepseek-v4-pro（国产旗舰对照 · 标准）",
        tier="旗舰对照",
        vendor="DeepSeek 官方",
        input_miss_cny_per_m=9.00,
        input_hit_cny_per_m=0.30,
        output_cny_per_m=27.00,
        cache_rule_note="空闲时段同享 5 折（¥4.50 / ¥0.15 / ¥13.50）；高并发复杂推理旗舰",
        compliance_note="全量无分级直呼旗舰属于典型过度配置，仅推荐疑难长合同兜底",
    ),
    "qwen4-max": ModelTariff2026(
        model_id="qwen4-max",
        display_name="通义千问 qwen4-max（国产旗舰对照 · 0–1M）",
        tier="旗舰对照",
        vendor="阿里云百炼",
        input_miss_cny_per_m=10.00,
        input_hit_cny_per_m=1.00,
        output_cny_per_m=30.00,
        cache_rule_note="通用显式缓存 10%（¥1.00/M），Batch 离线 5 折",
        compliance_note="高复杂度合规审查兜底旗舰，严禁承担日常常规问答流量",
    ),
}


def calc_cost_cny_exact(
    tariff: ModelTariff2026,
    input_tokens_m: float,
    output_tokens_m: float,
    cache_hit_rate: float = 0.50,
) -> float:
    """按百万 Token 与缓存命中率精确计算人民币费用（保留 6 位用于中间运算）。"""
    hr = max(0.0, min(1.0, cache_hit_rate))
    hit_m = input_tokens_m * hr
    miss_m = input_tokens_m * (1.0 - hr)
    return (
        miss_m * tariff.input_miss_cny_per_m
        + hit_m * tariff.input_hit_cny_per_m
        + output_tokens_m * tariff.output_cny_per_m
    )


def load_eval_40q_tokens(run_path: Path) -> Tuple[Dict[str, int], str]:
    """从 S1 真实评测落盘读取 40 题 Token 消耗；缺失时回退至 S1 实测记录值。"""
    fallback = {
        "count": 40,
        "sut_prompt": 26108,
        "sut_completion": 11491,
        "sut_cache_hit": 0,
        "judge_prompt": 50257,
        "judge_completion": 2557,
        "judge_cache_hit": 0,
    }
    if not run_path.exists():
        return fallback, "S1 实测基准参数（未检测到本地 after_raw.jsonl）"

    sut_p = sut_c = sut_h = 0
    jdg_p = jdg_c = jdg_h = 0
    cnt = 0
    with run_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            cnt += 1
            s_meta = (row.get("sut_output") or {}).get("llm_meta") or row.get("sut_llm_meta") or {}
            j_meta = (row.get("layer2") or {}).get("judge_meta") or row.get("judge_llm_meta") or {}
            sut_p += int(s_meta.get("prompt_tokens") or 0)
            sut_c += int(s_meta.get("completion_tokens") or 0)
            sut_h += int(s_meta.get("cache_hit_tokens") or 0)
            jdg_p += int(j_meta.get("prompt_tokens") or 0)
            jdg_c += int(j_meta.get("completion_tokens") or 0)
            jdg_h += int(j_meta.get("cache_hit_tokens") or 0)

    if cnt == 0 or (sut_p == 0 and jdg_p == 0):
        return fallback, "S1 实测基准参数（after_raw.jsonl 无 Token 字段）"

    return {
        "count": cnt,
        "sut_prompt": sut_p,
        "sut_completion": sut_c,
        "sut_cache_hit": sut_h,
        "judge_prompt": jdg_p,
        "judge_completion": jdg_c,
        "judge_cache_hit": jdg_h,
    }, f"实时解析自 `{run_path.relative_to(PROJECT_ROOT).as_posix()}`（共 {cnt} 题）"


def calc_single_eval_cost(
    tokens: Dict[str, int],
    sut_tariff: ModelTariff2026,
    judge_tariff: ModelTariff2026,
    assumed_cache_rate: Optional[float] = None,
) -> Tuple[float, float, float]:
    """计算单轮 40 题评测费用：(sut_cost, judge_cost, total_cost)。"""
    sut_in_m = tokens["sut_prompt"] / 1_000_000.0
    sut_out_m = tokens["sut_completion"] / 1_000_000.0
    sut_hr = (
        assumed_cache_rate
        if assumed_cache_rate is not None
        else (tokens["sut_cache_hit"] / max(1, tokens["sut_prompt"]))
    )

    jdg_in_m = tokens["judge_prompt"] / 1_000_000.0
    jdg_out_m = tokens["judge_completion"] / 1_000_000.0
    jdg_hr = (
        assumed_cache_rate
        if assumed_cache_rate is not None
        else (tokens["judge_cache_hit"] / max(1, tokens["judge_prompt"]))
    )

    sut_c = calc_cost_cny_exact(sut_tariff, sut_in_m, sut_out_m, sut_hr)
    jdg_c = calc_cost_cny_exact(judge_tariff, jdg_in_m, jdg_out_m, jdg_hr)
    return sut_c, jdg_c, sut_c + jdg_c


def build_ledger_markdown(
    users: int,
    calls_per_day: int,
    workdays: int,
    input_tokens_per_call: int,
    output_tokens_per_call: int,
    cache_hit_rate: float,
    eval_tokens: Dict[str, int],
    eval_source_note: str,
) -> Tuple[str, Dict[str, float]]:
    """生成 2026 成本账本 Markdown 全文并返回关键摘要指标。"""
    total_calls = users * calls_per_day * workdays
    input_m = total_calls * input_tokens_per_call / 1_000_000.0
    output_m = total_calls * output_tokens_per_call / 1_000_000.0
    total_m = input_m + output_m

    # 1) 单模型月成本测算
    single_costs_cached: Dict[str, float] = {}
    single_costs_uncached: Dict[str, float] = {}
    for mid, tariff in TARIFFS_2026_12.items():
        single_costs_cached[mid] = calc_cost_cny_exact(tariff, input_m, output_m, cache_hit_rate)
        single_costs_uncached[mid] = calc_cost_cny_exact(tariff, input_m, output_m, 0.0)

    # 2) 分级路由方案（80% 轻量 + 20% 均衡）
    route_a = 0.80 * single_costs_cached["qwen-flash"] + 0.20 * single_costs_cached["qwen-plus"]
    route_b = 0.80 * single_costs_cached["qwen-flash"] + 0.20 * single_costs_cached["deepseek-flash-idle"]
    route_c_cold = (
        0.80 * calc_cost_cny_exact(TARIFFS_2026_12["qwen-flash"], input_m, output_m, 0.10)
        + 0.20 * calc_cost_cny_exact(TARIFFS_2026_12["qwen-plus"], input_m, output_m, 0.10)
    )
    route_a_uncached = 0.80 * single_costs_uncached["qwen-flash"] + 0.20 * single_costs_uncached["qwen-plus"]

    flagship_no_cache = single_costs_uncached["deepseek-v4-pro"]
    flagship_cached = single_costs_cached["deepseek-v4-pro"]
    qwen_max_no_cache = single_costs_uncached["qwen4-max"]

    save_a_vs_flagship = flagship_no_cache - route_a
    save_a_pct = (save_a_vs_flagship / max(1e-6, flagship_no_cache)) * 100.0
    save_b_vs_flagship = flagship_no_cache - route_b
    save_b_pct = (save_b_vs_flagship / max(1e-6, flagship_no_cache)) * 100.0
    save_a_vs_flagship_cached = flagship_cached - route_a
    save_a_cached_pct = (save_a_vs_flagship_cached / max(1e-6, flagship_cached)) * 100.0

    # 3) 40 题黄金评测成本（单次与 10 轮）
    eval_peak = calc_single_eval_cost(
        eval_tokens, TARIFFS_2026_12["deepseek-flash-std"], TARIFFS_2026_12["qwen-plus"]
    )
    eval_idle = calc_single_eval_cost(
        eval_tokens, TARIFFS_2026_12["deepseek-flash-idle"], TARIFFS_2026_12["qwen-plus"]
    )
    eval_light = calc_single_eval_cost(
        eval_tokens, TARIFFS_2026_12["qwen-flash"], TARIFFS_2026_12["qwen-plus"]
    )

    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines: List[str] = [
        "# 2026 年 12 月国产模型牌价、前缀缓存与 B 端企业成本账本",
        "",
        f"> **生成时间**：`{ts}` ｜ **计费精度**：人民币元精确到分（`¥0.01`） ｜ **核心结论**：40 题评测 10 轮成本稳控 `< ¥5.00`；百人企业 4.4 万次/月分级路由仅需 **`¥{route_a:.2f}–¥{route_c_cold:.2f}/月`**，对比全量旗舰 **`¥{flagship_no_cache:,.2f}/月`** 降本高达 **`{save_a_pct:.2f}%`**。",
        "",
        "---",
        "",
        "## 一、2026 年 12 月国产主流模型公开牌价与缓存规则",
        "",
        "> 说明：旧版 2025 代对话与推理模型 ID 已于 2026 年 7 月下线；本账本全部采用 2026 年 12 月现役国产合规模型非思考模式牌价。",
        "",
        "| 模型 ID | 定位层级 | 所属平台 | 输入未命中 (元/M) | 缓存命中 (元/M) | 输出 (元/M) | 前缀缓存与折扣机制 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
    ]
    for t in TARIFFS_2026_12.values():
        lines.append(
            f"| `{t.model_id}` | {t.tier} | {t.vendor} | ¥{t.input_miss_cny_per_m:.2f} | ¥{t.input_hit_cny_per_m:.2f} | ¥{t.output_cny_per_m:.2f} | {t.cache_rule_note} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 二、40 题黄金评测集单次与 10 轮迭代成本核算（稳控 < ¥5.00）",
            "",
            f"- **Token 数据来源**：{eval_source_note}",
            f"- **单轮实测吞吐**：SUT 输入 `{eval_tokens['sut_prompt']:,}` / 输出 `{eval_tokens['sut_completion']:,}`（缓存命中 `{eval_tokens['sut_cache_hit']:,}`）；跨厂商 Judge 输入 `{eval_tokens['judge_prompt']:,}` / 输出 `{eval_tokens['judge_completion']:,}`（缓存命中 `{eval_tokens['judge_cache_hit']:,}`）。",
            "",
            "| 评测模型组合（SUT + 跨厂商 Judge） | 单轮 SUT 费用 | 单轮 Judge 费用 | 单轮总费用 | **10 轮迭代总费用** | 预算红线（< ¥5.00） |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
            f"| `deepseek-flash`（标准高峰）+ `qwen-plus`（跨厂商） | ¥{eval_peak[0]:.2f} | ¥{eval_peak[1]:.2f} | **¥{eval_peak[2]:.2f}** | **¥{eval_peak[2] * 10:.2f}** | {'PASS（稳控）' if eval_peak[2] * 10 < 5.0 else 'WARN'} |",
            f"| `deepseek-flash`（空闲 5 折）+ `qwen-plus`（跨厂商） | ¥{eval_idle[0]:.2f} | ¥{eval_idle[1]:.2f} | **¥{eval_idle[2]:.2f}** | **¥{eval_idle[2] * 10:.2f}** | {'PASS（稳控）' if eval_idle[2] * 10 < 5.0 else 'WARN'} |",
            f"| `qwen-flash`（轻量基线）+ `qwen-plus`（同网关裁判） | ¥{eval_light[0]:.2f} | ¥{eval_light[1]:.2f} | **¥{eval_light[2]:.2f}** | **¥{eval_light[2] * 10:.2f}** | {'PASS（稳控）' if eval_light[2] * 10 < 5.0 else 'WARN'} |",
            "",
            "> **FinOps 结论**：即便在标准高峰无缓存的最保守口径下，跑满 10 轮 40 题全量跨厂商回归评测也仅需 **`¥{:.2f}`**（空闲时段仅 **`¥{:.2f}`**），完全支持 CI/CD 每次改动自动化回归，远低于 ¥5.00 预算红线。".format(
                eval_peak[2] * 10, eval_idle[2] * 10
            ),
            "",
            "---",
            "",
            "## 三、百人企业月均 4.4 万次问答生产成本测算（154.00M Tokens/月）",
            "",
            f"- **业务规模假设**：`{users}` 名活跃员工 × `{calls_per_day}` 次/天 × `{workdays}` 工作日 = **`{total_calls:,}` 次/月**",
            f"- **单次 Token 均值**：输入 `{input_tokens_per_call:,}` Token + 输出 `{output_tokens_per_call:,}` Token = **`{input_tokens_per_call + output_tokens_per_call:,}` Token/次**",
            f"- **月度总吞吐**：输入 **`{input_m:.2f}M`** + 输出 **`{output_m:.2f}M`** = **`{total_m:.2f}M Tokens/月`**（默认静态系统前缀命中率 **`{cache_hit_rate * 100:.0f}%`**，即命中 `{input_m * cache_hit_rate:.2f}M` / 未命中 `{input_m * (1 - cache_hit_rate):.2f}M`）",
            "",
            "### 3.1 全量单模型月度成本对照",
            "",
            "| 模型方案 | 定位层级 | 50% 前缀缓存月总成本 | 人均月成本 (50%缓存) | 0% 无缓存月总成本 | 合规与选型备注 |",
            "| :--- | :--- | :---: | :---: | :---: | :--- |",
        ]
    )

    for mid, t in TARIFFS_2026_12.items():
        c_hit = single_costs_cached[mid]
        c_no = single_costs_uncached[mid]
        per_u = c_hit / max(1, users)
        lines.append(
            f"| {t.display_name} | {t.tier} | ¥{c_hit:,.2f} | ¥{per_u:.2f} | ¥{c_no:,.2f} | {t.compliance_note} |"
        )

    lines.extend(
        [
            "",
            "### 3.2 「80% 轻量 + 20% 均衡」分级路由 vs. 全量旗舰降本测算",
            "",
            "| 落地路由策略 | 流量配比与缓存假设 | 月总成本 (元) | 人均月成本 (元) | 较全量旗舰无缓存 (¥{:.2f}) 节省 | 降本幅度 |".format(
                flagship_no_cache
            ),
            "| :--- | :--- | :---: | :---: | :---: | :---: |",
            f"| **推荐方案 A（百炼单网关）** | 80% `qwen-flash` + 20% `qwen-plus`（50% 缓存） | **¥{route_a:.2f}** | **¥{route_a / max(1, users):.2f}** | **¥{save_a_vs_flagship:,.2f}** | **{save_a_pct:.2f}%** |",
            f"| **推荐方案 B（跨厂商双活）** | 80% `qwen-flash` + 20% `deepseek-flash` 空闲（50% 缓存） | **¥{route_b:.2f}** | **¥{route_b / max(1, users):.2f}** | **¥{save_b_vs_flagship:,.2f}** | **{save_b_pct:.2f}%** |",
            f"| **保守边界 C（冷启动低缓存）** | 80% `qwen-flash` + 20% `qwen-plus`（仅 10% 缓存） | **¥{route_c_cold:.2f}** | **¥{route_c_cold / max(1, users):.2f}** | **¥{flagship_no_cache - route_c_cold:,.2f}** | **{(flagship_no_cache - route_c_cold) / max(1e-6, flagship_no_cache) * 100:.2f}%** |",
            f"| 无缓存兜底上限（极端压测） | 80% `qwen-flash` + 20% `qwen-plus`（0% 缓存） | ¥{route_a_uncached:.2f} | ¥{route_a_uncached / max(1, users):.2f} | ¥{flagship_no_cache - route_a_uncached:,.2f} | {(flagship_no_cache - route_a_uncached) / max(1e-6, flagship_no_cache) * 100:.2f}% |",
            f"| 对照基线 1（全量旗舰无缓存） | 100% `deepseek-v4-pro`（标准高峰，0% 缓存） | ¥{flagship_no_cache:,.2f} | ¥{flagship_no_cache / max(1, users):.2f} | ¥0.00 | 0.00% |",
            f"| 对照基线 2（全量旗舰 50% 缓存） | 100% `deepseek-v4-pro`（标准高峰，50% 缓存） | ¥{flagship_cached:,.2f} | ¥{flagship_cached / max(1, users):.2f} | 方案 A 仍省 ¥{save_a_vs_flagship_cached:,.2f} | 仍降 {save_a_cached_pct:.2f}% |",
            f"| 对照基线 3（全量 Qwen4-Max） | 100% `qwen4-max`（0% 缓存） | ¥{qwen_max_no_cache:,.2f} | ¥{qwen_max_no_cache / max(1, users):.2f} | 方案 A 月省 ¥{qwen_max_no_cache - route_a:,.2f} | 降本 {(qwen_max_no_cache - route_a) / max(1e-6, qwen_max_no_cache) * 100:.2f}% |",
            "",
            "---",
            "",
            "## 四、生产 FinOps 工程护栏与防账单失控要点",
            "",
            "1. **严守静态前缀字节恒定**：System Prompt 与制度摘要头部严禁混入动态时间戳、UUID 或单据号，确保静态前缀稳定跨越 `1,024 Token` 缓存门槛，将输入成本压缩 80%–98%。",
            "2. **显式关闭思考模式**：常规检索问答与 QA 结构化生成统一传参 `enable_thinking=False`（百炼）或非推理模型，阻断思维链导致的 4 倍输出单价溢价与 JSON 格式污染。",
            "3. **读写与成本双熔断**：代码层硬设单日/单月预算熔断与 `max_steps` 死循环保护，异常重试超限时优雅降级为规则引擎或人工复核队列，防止异常重试打爆账单。",
            "",
        ]
    )

    summary = {
        "total_calls": float(total_calls),
        "total_m": total_m,
        "input_m": input_m,
        "output_m": output_m,
        "eval_1x_peak": eval_peak[2],
        "eval_10x_peak": eval_peak[2] * 10,
        "eval_1x_idle": eval_idle[2],
        "eval_10x_idle": eval_idle[2] * 10,
        "route_a": route_a,
        "route_b": route_b,
        "route_c_cold": route_c_cold,
        "flagship_no_cache": flagship_no_cache,
        "save_a_vs_flagship": save_a_vs_flagship,
        "save_a_pct": save_a_pct,
    }
    return "\n".join(lines), summary


def main() -> None:
    parser = argparse.ArgumentParser(description="2026 年 12 月国产模型牌价与 B 端成本账本工具")
    parser.add_argument("--users", type=int, default=100, help="活跃员工人数（默认 100）")
    parser.add_argument("--calls-per-day", type=int, default=20, help="人均日调用次数（默认 20）")
    parser.add_argument("--workdays", type=int, default=22, help="每月工作日（默认 22）")
    parser.add_argument("--input-tokens", type=int, default=3000, help="平均单次输入 Token（默认 3000）")
    parser.add_argument("--output-tokens", type=int, default=500, help="平均单次输出 Token（默认 500）")
    parser.add_argument("--cache-hit-rate", type=float, default=0.50, help="前缀缓存命中率（默认 0.50）")
    parser.add_argument(
        "--eval-run",
        type=str,
        default=str(DEFAULT_EVAL_RUN),
        help="40 题实测 JSONL 路径（默认 eval/runs/after_raw.jsonl）",
    )
    parser.add_argument(
        "--output-md",
        type=str,
        default=str(DEFAULT_OUTPUT_MD),
        help="Markdown 账本输出路径（默认 eval/qa_outputs/cost_ledger_2026.md）",
    )
    args = parser.parse_args()

    eval_tokens, eval_source_note = load_eval_40q_tokens(Path(args.eval_run))
    md_content, summary = build_ledger_markdown(
        users=args.users,
        calls_per_day=args.calls_per_day,
        workdays=args.workdays,
        input_tokens_per_call=args.input_tokens,
        output_tokens_per_call=args.output_tokens,
        cache_hit_rate=args.cache_hit_rate,
        eval_tokens=eval_tokens,
        eval_source_note=eval_source_note,
    )

    out_path = Path(args.output_md)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md_content, encoding="utf-8")

    print("=" * 88)
    print(
        f"2026 年 12 月国产大模型成本账本（{args.users}人 × {args.calls_per_day}次/天 × {args.workdays}天 = "
        f"{int(summary['total_calls']):,} 次/月 | {summary['total_m']:.2f}M Tokens）"
    )
    print("=" * 88)
    print(
        f"[40 题黄金评测] 标准高峰: 单次 ¥{summary['eval_1x_peak']:.2f} / 10轮 ¥{summary['eval_10x_peak']:.2f} | "
        f"空闲5折: 单次 ¥{summary['eval_1x_idle']:.2f} / 10轮 ¥{summary['eval_10x_idle']:.2f}（稳控 < ¥5.00）"
    )
    print(
        f"[百人企业分级路由 80%轻量+20%均衡] 方案A(50%缓存): ¥{summary['route_a']:.2f}/月 | "
        f"方案B(跨厂容灾): ¥{summary['route_b']:.2f}/月 | 冷启动(10%缓存): ¥{summary['route_c_cold']:.2f}/月"
    )
    print(
        f"[对比全量旗舰 deepseek-v4-pro 无缓存 ¥{summary['flagship_no_cache']:,.2f}/月] "
        f"方案A月省 ¥{summary['save_a_vs_flagship']:,.2f}（降本 {summary['save_a_pct']:.2f}%）"
    )
    print(f"[OUT] 2026 成本账本已写入: {out_path}")


if __name__ == "__main__":
    main()
