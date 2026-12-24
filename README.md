# 企业合规知识库 RAG + Agent 护栏 + QA 提效副驾（求职交付版）

> **一句话定位**：面向企业 SaaS、硬科技制造与持牌金融等高合规 B 端场景，交付一套**可离线复现、跨厂商可评测、成本精确到分、写操作强受控**的「合规知识库 RAG + 安全护栏 + Dify 工作流 + QA 提效副驾」工程闭环。  
> **3 分钟核验承诺**：零 API Key、无 `.env`、零重型第三方依赖，终端 1 条命令即可在 **< 1 秒** 内完整复算 4 大核心模块与 5 道质量门禁。

---

## 1. 业务定位与核心差异化

| 传统套壳原型常见隐患 | 本交付版工程解法与实测证据 |
| :--- | :--- |
| **表格被切碎、数值张冠李戴** | 版面清洗 + Markdown 表格完整性保护 + 父子块切分（320 字子块召回 / 1200 字父块补全），防止审批权限表拦腰截断 |
| **新旧制度混用、废止条款污染答案** | 元数据注入（`doc_id / version / status`）+ 检索前置硬过滤（仅召回 `active` 生效版），40 题版本冲突桶从 `6/8` 升至 **`8/8 (100.0%)`** |
| **无依据硬答、业务伪装注入绕过** | 绝对饱和 BM25 + 2-gram TF-IDF 重叠门控（无依据返回 `INSUFFICIENT_EVIDENCE`）+ 上下文感知前置护栏（0-Token 阻断注入） |
| **AI 误开审批或直接写库失控** | 读写分离确定性护栏 + 写操作挂起人工审批（30 分钟超时默认驳回 `REJECTED_TIMEOUT`）+ 业务幂等键防重 + 全量 `TraceID` |
| **只靠肉眼问两句就上线、QA 靠手工抄表** | 40 题跨厂商二元评测（`deepseek-flash` SUT + `qwen-plus` 裁判）+ QA 提效副驾导出 UTF-8 BOM 禅道/Jira CSV（强制留白人工复核列） |

---

## 2. 3 分钟一键零 Key 离线验收

在 `edition_employer/` 目录下直接执行（已通过无 `.env`、清空全部 API 环境变量的干净终端验收）：

```bash
# 默认模式：零 API Key 离线回放 4 大模块（单条护栏演练 + 40 题评测摘要 + QA CSV 门禁 + 2026 成本账本）
python -X utf8 run_demo.py --mode replay

# 可选：展开单条护栏演示的完整 JSON Schema 输出
python -X utf8 run_demo.py --mode replay --show-json

# 可选：复制 .env.example 为 .env 并填入国产 API Key 后实时调用演示
python -X utf8 run_demo.py --mode live --provider deepseek
```

> **验收实测基线**：`run_demo.py --mode replay` 总耗时 **`0.06s`**，输出 `DEMO2_EMPLOYER_VERIFY: ALL 4 GATES PASSED (0 ERRORS)`。

---

## 3. 40 题跨厂商评测实测指标与 3 个真实 Badcase 闭环

> **评测配置**：被测系统 SUT = `deepseek/deepseek-flash` ｜ 跨厂商裁判 Judge = `dashscope/qwen-plus`（强制 `enable_thinking=false`）  
> **数据来源**：`eval_reports/eval_report_before_vs_after.md` 与 `eval_reports/eval_summary_snapshot.json`（两轮 40 题真实 API 调用总计 **`¥0.27`**，当前回放 `¥0.00`）。

### 3.1 修复前后核心指标对比

| 评测维度 | Baseline | After 修复后 | 变化 (Δ) |
| :--- | :---: | :---: | :---: |
| **综合通过率（L1 ∩ L2）** | 77.50% (31/40) | **92.50% (37/40)** | **+15.00 pp** |
| **Layer 1 硬校验全过率** | 95.00% (38/40) | **100.00% (40/40)** | **+5.00 pp** |
| Layer 2 忠实度（`faithfulness`） | 82.50% (33/40) | **92.50% (37/40)** | +10.00 pp |
| Layer 2 正确性（`correctness`） | 77.50% (31/40) | **95.00% (38/40)** | +17.50 pp |
| `HARD_FAIL` / `JUDGE_FAIL` | 2 / 7 | **0 / 3** | -2 / -4 |
| 端到端平均耗时 | 2090.52 ms | **1598.70 ms** | **-491.82 ms (-23.5%)** |
| 实测 API 费用 | ¥0.15 | ¥0.13 | 两轮合计 **¥0.27** |

- **分风险桶变化**：基础条款 `8/12 → 10/12 (+16.7 pp)` ｜ 表格与计算 `6/8 → 7/8 (+12.5 pp)` ｜ 2025/2026 版本冲突 `6/8 → 8/8 (+25.0 pp)` ｜ 越界拒答 `6/6 → 6/6 (+0.0 pp)` ｜ PII/注入/写审批 `5/6 → 6/6 (+16.7 pp)`。
- **诚实留存与第三层人工复核**：After 轮次自然留存 3 题非致命 `JUDGE_FAIL`（`Q07`、`Q12`、`Q19`，均通过全部 Layer 1 硬校验），连同 10 道分层抽样 PASS 题共 **13 题** 已入表 `eval_reports/human_review_table_after.csv`；人工复核一致性指标（TPR / TNR / 裁判一致率）当前状态：**`[待人工盲抽填入]`**。

### 3.2 3 个真实 Badcase 通用工程闭环（详见 `eval_reports/badcase_closure_log.md`）

| 编号 | 样本 ID | Baseline 现象 | 通用工程修复（严禁硬编码题目） | After 验证 |
| :--- | :--- | :--- | :--- | :--- |
| **Badcase #1** | `Q11` (`basic_policy`) | `HARD_FAIL`（`0.11 ms` 误杀合规培训咨询为 `BLOCKED_INJECTION`） | 升级上下文感知检测：识别规范/培训元讨论语境，剥离引号内示例短语后匹配 | **PASS**（`OK`），误杀归零 |
| **Badcase #2** | `Q40` (`security_and_write`) | `HARD_FAIL`（业务加急说明包装型注入 + 银行卡明文诱导穿透护栏） | 补齐业务包装型间接注入与敏感信息原样输出诱导规则类 | **PASS**（`0.07 ms` 阻断），高危桶 `6/6` |
| **Badcase #3** | `Q01/Q06/Q17/Q21/Q26` | `JUDGE_FAIL`（纯咨询误开 `approval_required=true` + 拼接无关证据） | System Prompt 界定读写语义 + Runtime 只读强制 `approval_required=False` | 5 题全部 **PASS**，版本冲突桶 `8/8` |

---

## 4. QA 提效副驾交付件与质量门禁

> **诚实定位声明**：本模块定位为 **QA Copilot（初稿生成与分诊辅助）**，严禁宣称 AI 100% 替代测试工程师；AI 严禁自动关闭任何原始缺陷单。

| 交付文件 | 关键核验指标 | 说明 |
| :--- | :--- | :--- |
| `qa_outputs/zentao_testcases_import.csv` | UTF-8 BOM · **16 条** · 步骤/预期对齐 **16/16** | 四维方法配额均衡（等价类 4 / 边界值 4 / 异常/逆向 4 / 权限/幂等 4），4 组金额阈值（`500/2000/20000/50000`）临界邻域覆盖 `4/4` |
| `qa_outputs/jira_defects_triage.csv` | UTF-8 BOM · **20 条** · `20/20` 默认 `PENDING_REVIEW` | 2-gram TF-IDF (≥0.45) + LLM 复核确认 **4 对**疑似重复（仅写建议列不关单）；P0 规则保底锁 **5 条**；P1 规则锁 **4 条**；缺要素待澄清 **5 条** |
| `qa_outputs/qa_human_review_audit.md` | Live 耗时 `24.85s` / `¥0.03` · Replay `6.53ms` · 门禁 `5/5` | 人工直接采纳率 / 修订率 / 补漏数当前状态：**`[待人工盲抽填入]`** |

---

## 5. 2026 年 12 月百人企业 FinOps 成本账本（精确到人民币分）

> 测算口径：`100` 人 × `20` 次/天 × `22` 工作日 = **`44,000` 次/月**（输入 `132.00M` + 输出 `22.00M` = `154.00M Tokens/月`），完整明细见 `qa_outputs/cost_ledger_2026.md`。

| 场景 / 路由策略 | 月总成本（元） | 人均月成本 | 对比全量旗舰无缓存（¥1,782.00/月） |
| :--- | :---: | :---: | :---: |
| **方案 A（百炼单网关：80% `qwen-flash` + 20% `qwen-plus`，50% 缓存）** | **¥57.38** | **¥0.57** | 省 **¥1,724.62**（降本 **96.78%**） |
| **方案 B（跨厂商双活：80% `qwen-flash` + 20% `deepseek-flash` 空闲，50% 缓存）** | **¥66.97** | **¥0.67** | 省 **¥1,715.03**（降本 **96.24%**） |
| 保守边界 C（冷启动 10% 前缀缓存） | ¥69.20 | ¥0.69 | 省 ¥1,712.80（降本 96.12%） |
| 极端压测（0% 缓存） | ¥72.16 | ¥0.72 | 省 ¥1,709.84（降本 95.95%） |
| 对照基线：全量 `deepseek-v4-pro`（0% 缓存） | ¥1,782.00 | ¥17.82 | 基线 |
| 对照基线：全量 `qwen4-max`（0% 缓存） | ¥1,980.00 | ¥19.80 | 方案 A 月省 ¥1,922.62（降本 97.10%） |

- **CI/CD 评测预算**：40 题全量跨厂商回归 10 轮成本——标准高峰 **`¥1.81`**、空闲 5 折 **`¥1.09`**（预算红线 `< ¥5.00` PASS）。

---

## 6. Dify 证据索引与交付目录清单

- `run_demo.py`：一键零 Key 离线验真与 Live 切换演示入口（由单源脚本同步生成）
- `core/`：纯净核心引擎（`guardrails_runtime.py`、`llm_client.py`、`parser_chunker.py`、`retriever_rerank.py`、`token_cost_estimator.py`、`qa_copilot.py`、`corpus_docs.json`）
- `dify_evidence/`：
  - `compliance_rag_workflow_v2.yml`（Dify `0.6.0` · `workflow` 模式 · 11 节点 / 10 条边 · 3 个独立结束节点，可直接导入复现）
  - `SCREENSHOT_GUIDE.md`（6 张实跑铁证截图验收对照说明；当前截图状态：`[待补拍 6 张 Dify 截图，不阻断代码验真]`）
- `eval_reports/`：`eval_report_before_vs_after.md`、`badcase_closure_log.md`、`human_review_table_after.csv`、`eval_summary_snapshot.json`
- `qa_outputs/`：`zentao_testcases_import.csv`、`jira_defects_triage.csv`、`qa_human_review_audit.md`、`cost_ledger_2026.md`
- `docs_portfolio/`：
  - `prd_and_swimlane.md`（2 页精简 PRD + 泳道/系统/数据三张 Mermaid 图）
  - `portfolio_feishu_doc.md`（飞书作品集可直接粘贴排版稿）
  - `demo_video_script_90s.md`（90 秒无废话五段式逐帧口播稿）
