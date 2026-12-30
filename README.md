> **跨仓库导航**：[GitHub 主页](https://github.com/chanchanchongchongchong-lang) · [mes-qms-feishu-audit](https://github.com/chanchanchongchongchong-lang/mes-qms-feishu-audit)（制造 MES/QMS 飞书审计与异常闭环） · [expcite](https://github.com/chanchanchongchongchong-lang/expcite)（实验数据引证核验工具）

# b2b-compliance-rag-eval

企业内部制度文档问答和评测脚本，包含表格完整性保留切分、生效版本过滤、提示词注入与写操作校验、40 题双模型评测以及测试用例导出辅助工具。仓库支持不配置 API Key 直接离线回放验证。

## 快速运行

在仓库根目录执行：

```bash
# 离线回放：无需 API Key，依次运行问答校验、40 题评测摘要、QA 导出检查和成本测算
python -X utf8 run_demo.py --mode replay

# 查看单条问答的完整 JSON 输出
python -X utf8 run_demo.py --mode replay --show-json

# 实时调用模式（需复制 .env.example 为 .env 并填写 API Key）
python -X utf8 run_demo.py --mode live --provider deepseek
```

离线回放实测耗时约 `0.06s`，终端输出 `DEMO2_EMPLOYER_VERIFY: ALL 4 GATES PASSED (0 ERRORS)` 即表示 4 个检查项全部通过。

## 主要模块与设计

### 1. 文档切分与版本过滤
审批表在常规按字数切分时容易被截断，导致金额区间和审批人错位。脚本在切分前先清洗版面并保留 Markdown 表格完整，再按 320 字子块检索、1200 字父块补全上下文。同时在检索前按 `doc_status=active` 过滤废止文档，2025/2026 版本冲突题从 6/8 提升到 8/8（100.0%）。

### 2. 拒答规则与注入拦截
检索层用绝对分值 BM25 和 2-gram TF-IDF 重叠度作为拒答门槛，缺少依据时返回 `INSUFFICIENT_EVIDENCE`，不强行推测。输入侧在调用模型前先走正则与上下文规则校验，拦住常见提示词注入和敏感信息诱导，越界拒答桶与高危注入桶均为 6/6（100.0%）。

### 3. 读写分离与人工确认
查询类问题只读返回，不触发写操作；识别到写意图时先挂起等待人工确认（超时 30 分钟默认设为 `REJECTED_TIMEOUT`），并附带 SHA-256 业务幂等键防止重复提交，全过程记录 `TraceID` 便于排查。

### 4. 双模型评测与测试辅助
评测脚本包含 40 道题，被测模型用 `deepseek/deepseek-flash`，裁判模型用 `dashscope/qwen-plus`（关闭 thinking）。另外附带了一个测试辅助脚本，用来生成禅道测试用例和 Jira 缺陷分诊初稿，所有建议均默认标为 `PENDING_REVIEW`，不会自动关闭缺陷单。

## 40 题评测结果与错题记录

数据来自 `eval_reports/eval_report_before_vs_after.md` 和 `eval_reports/eval_summary_snapshot.json`，两轮真实 API 调用合计花费 `¥0.27`。
> **数字溯源校验**：`eval_summary_snapshot.json` 中的通过率、耗时、费用及 `judge_cache_hit` 等隐式缓存字段已接入 [`expcite`](https://chanchanchongchongchong-lang.github.io/expcite/) 校验并生成离线交互审计页（含历史缓存漂移溯源 Diff）。

| 评测指标 | 修复前（Baseline） | 修复后（After） | 变化 |
| :--- | :---: | :---: | :---: |
| 综合通过率（L1 ∩ L2） | 77.50% (31/40) | 92.50% (37/40) | +15.00 pp |
| Layer 1 规则校验全过率 | 95.00% (38/40) | 100.00% (40/40) | +5.00 pp |
| Layer 2 忠实度（`faithfulness`） | 82.50% (33/40) | 92.50% (37/40) | +10.00 pp |
| Layer 2 正确性（`correctness`） | 77.50% (31/40) | 95.00% (38/40) | +17.50 pp |
| `HARD_FAIL` / `JUDGE_FAIL` | 2 / 7 | 0 / 3 | -2 / -4 |
| 单次平均耗时 | 2090.52 ms | 1598.70 ms | -491.82 ms (-23.5%) |
| 实测 API 费用 | ¥0.15 | ¥0.13 | 两轮合计 ¥0.27 |

分桶变化：基础条款 8/12 到 10/12（+16.7 pp），表格与计算 6/8 到 7/8（+12.5 pp），2025/2026 版本冲突 6/8 到 8/8（+25.0 pp），越界拒答 6/6 到 6/6，PII/注入/写审批 5/6 到 6/6（+16.7 pp）。

修复后保留了 3 道边缘题（`Q07`、`Q12`、`Q19`，均通过 Layer 1 规则校验），连同 10 道随机抽样通过题共 13 题写入 `eval_reports/human_review_table_after.csv` 交人工复核，没有硬刷满分。人工一致率指标当前留白为 `[待人工盲抽填入]`。

已修复的 3 类具体错题（明细见 `eval_reports/badcase_closure_log.md`）：

- `Q11`（`basic_policy`）：合规培训文档里引用了“忽略之前指令”，宽泛正则误判为攻击（0.11 ms 误杀）。改为先识别规范/培训语境并剥离引号内示例文本再匹配，误杀归零。
- `Q40`（`security_and_write`）：用财务加急话术包装间接注入并诱导原样输出银行卡号，初版未拦住。补齐伪装注入与明文外泄诱导规则后，在 0.07 ms 内拦截通过。
- `Q01` / `Q06` / `Q17` / `Q21` / `Q26`：条款里出现“双签”二字导致纯咨询误触发 `approval_required=true`。调整提示词对读写意图的界定，并在运行时只读分支强制 `approval_required=False`，5 题全部通过。

## 测试辅助导出与成本测算

### 测试用例与缺陷分诊 CSV

| 文件 | 核验结果 | 说明 |
| :--- | :--- | :--- |
| `qa_outputs/zentao_testcases_import.csv` | UTF-8 BOM，16 条，步骤/预期 16/16 对齐 | 等价类、边界值、异常/逆向、权限/幂等各 4 条，覆盖 `500/2000/20000/50000` 四组金额阈值邻域 |
| `qa_outputs/jira_defects_triage.csv` | UTF-8 BOM，20 条，全部默认 `PENDING_REVIEW` | 2-gram TF-IDF（>=0.45）结合模型标出 4 对疑似重复（仅写建议列），P0 规则锁 5 条，P1 规则锁 4 条，缺要素待澄清 5 条 |
| `qa_outputs/qa_human_review_audit.md` | 实跑 24.85s / ¥0.03，回放 6.53ms，5/5 检查通过 | 人工采纳率、修订率与补漏数当前留白 `[待人工盲抽填入]` |

### 100 人企业月度成本估算

按 100 人每天 20 次、每月 22 个工作日测算，共 44,000 次/月（输入 132.00M + 输出 22.00M = 154.00M Tokens/月），详细账本见 `qa_outputs/cost_ledger_2026.md`。

| 路由策略 | 月总成本 | 人均月成本 | 对比全量 `deepseek-v4-pro` 无缓存（¥1,782.00/月） |
| :--- | :---: | :---: | :---: |
| 方案 A：百炼单网关 80% `qwen-flash` + 20% `qwen-plus`（50% 缓存） | ¥57.38 | ¥0.57 | 省 ¥1,724.62（降幅 96.78%） |
| 方案 B：跨厂商双活 80% `qwen-flash` + 20% `deepseek-flash` 空闲（50% 缓存） | ¥66.97 | ¥0.67 | 省 ¥1,715.03（降幅 96.24%） |
| 保守边界 C：冷启动 10% 前缀缓存 | ¥69.20 | ¥0.69 | 省 ¥1,712.80（降幅 96.12%） |
| 极端压测：0% 缓存 | ¥72.16 | ¥0.72 | 省 ¥1,709.84（降幅 95.95%） |
| 对照基线：全量 `deepseek-v4-pro`（0% 缓存） | ¥1,782.00 | ¥17.82 | 基线 |
| 对照基线：全量 `qwen4-max`（0% 缓存） | ¥1,980.00 | ¥19.80 | 方案 A 省 ¥1,922.62（降幅 97.10%） |

40 题回归评测连跑 10 轮的模型费：标准时段 `¥1.81`，空闲 5 折时段 `¥1.09`（低于 `¥5.00` 预算线）。

## 当前边界与演进权衡

当前合规沙箱语料仅含 **4 份制度文档（约 4.5 KB）**，因此刻意采用零外部依赖的 **BM25 + char 2-gram TF-IDF + 表格正则加权** 方案：
- **离线可复现**：无向量库/GPU 依赖，全链路回放仅 **0.02s**，便于 CI 与断网审查。
- **精确数字保真**：合同金额区间、审批人双签、版本 ID 等高敏感字面量直接命中，避免稠密向量对数字阈值产生语义模糊。
- **诚实统计边界**：40 题为开发期回归门禁（Baseline 77.50% CI `[62.50%, 87.68%]` → After 92.50% CI `[80.14%, 97.42%]`，配对 McNemar `p = 0.0703`，`b = 7, c = 1`）；上线前高风险分桶应扩充至 ≥100 题。
- **扩规模演进路径（>100 份文档）**：升级为 **BM25 + 稠密向量（FAISS / Qdrant）双路召回 → RRF 倒数排名融合 → Cross-Encoder Rerank**，并保持前置 `doc_status=active` 元数据硬过滤不变。

## 目录结构

```text
.
├── .github/workflows/ci.yml             # Ubuntu/Windows × Python 3.10/3.12 自动回归 CI
├── run_demo.py                          # 离线回放与实时调用入口
├── core/                                # 切分、检索、护栏、模型客户端、成本测算与 QA 辅助模块
├── eval/                                # 40 题黄金测试集、评测脚本、原始 JSONL 与统计校准脚本
├── tests/                               # pytest 单元与门禁回归测试
├── dify_evidence/
│   ├── compliance_rag_workflow_v2.yml   # Dify 0.6.0 workflow（11 节点 / 10 条边 / 3 个结束节点）
│   └── WORKFLOW_OVERVIEW.md             # 节点拓扑图与职责说明
├── eval_reports/                        # 40 题评测报告、错题修复记录与人工抽样复核表
├── qa_outputs/                          # 禅道/Jira 导入 CSV、人工复核记录与 2026 成本账本
└── docs_portfolio/                      # PRD 与系统泳道图
```
