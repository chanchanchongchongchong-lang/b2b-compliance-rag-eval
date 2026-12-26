# 2 页精简 PRD 与三张核心架构图

产品名称为企业合规知识库 RAG 审查与 QA 辅助工具。适用场景涵盖企业 SaaS、硬科技制造和持牌金融等 B 端业务（合同与标书预审、制度查询、售前 POC 风险台账流转及发版前 QA 辅助）。版本口径对齐 V2 实跑状态：40 题跨厂商评测、11 节点 Dify Workflow、QA 双 CSV 检查以及 2026 年 12 月国产非思考模型牌价。

## 1. 背景与验收目标

法务、采购和售前团队在查合同及制度条款时，常遇到多版本混用、跨行表格数字漏读、外部文档夹带注入指令和飞书台账漏登等问题。测试团队在 PRD 改版后也容易漏测用例，或者收到缺少复现步骤、重复提交的缺陷单。

本期范围是交付一套可内网私有化部署的制度预审 RAG、输入安全护栏、写操作人工确认门禁（HITL）、飞书台账载荷和 QA 用例与缺陷分诊辅助脚本。

实际验收结果：
- 40 题测试集：Layer 1 硬校验 100.00%（40/40），综合通过率（L1 ∩ L2）92.50%（37/40），平均耗时 1598.70 ms，3 道边缘题进入人工抽样复核表。
- QA 辅助脚本：5 项检查全部通过（16 条禅道用例和 20 条 Jira 缺陷），人工采纳和补漏指标保留 `[待人工盲抽填入]`。
- 成本红线：40 题跨厂商回归 10 轮低于 ¥5.00（标准高峰实测 ¥1.81），百人企业月度预算控制在百元内（方案 A 为 ¥57.38/月）。

## 2. 角色权限与三张核心架构图

各角色权限划分如下：
- 业务和售前人员：只读问答、条款比对、查看原文引用和风险等级，无直接改库权限。
- 法务和业务审批人：处理挂起的写操作审批请求，30 分钟内人工签核，超时自动驳回（`REJECTED_TIMEOUT`）。
- 知识库管理员：维护制度文档 `doc_status`（`active` 或 `abolished`）标签和归档记录，禁止物理删除历史版本。
- QA 测试工程师：复核生成的禅道用例和 Jira 分诊表（`PENDING_REVIEW`），保留 P0 定级、关单和补漏的最终决定权。

### 图 1：业务泳道图

```mermaid
flowchart LR
  subgraph U["业务 / 售前人员"]
    A["提交合同条款或制度问题"] --> B["查看结构化结论与原文引用"]
  end
  subgraph AI["合规 RAG + 护栏引擎"]
    C["PII脱敏 + 上下文注入检测"] -->|"命中注入"| X["0-Token 阻断并记录审计"]
    C -->|"放行"| D["doc_status=active 混合检索与重排"]
    D -->|"分值不足"| R["无依据严格拒答"]
    D -->|"达标"| E["非思考模型纯JSON生成 + Schema硬校验"]
    E -->|"只读咨询"| B
    E -->|"明确写意图"| F["SHA-256幂等键 + 挂起审批"]
  end
  subgraph L["审批人 / 飞书台账"]
    F --> G["审批通知（30分钟超时驳回）"]
    G -->|"通过"| H["回写飞书多维表格风险台账"]
    G -->|"驳回/超时"| I["写入 Trace 审计日志退回"]
  end
  A --> C
```

### 图 2：系统架构与门禁流程图（对齐 Dify 0.6.0，11 节点）

```mermaid
flowchart TD
  S["start_input (query / biz_id / active_version)"] --> G1["code_guard_in: PII脱敏 / 上下文防注入 / 16位幂等键"]
  G1 --> IF["ifelse_risk: 风险分流"]
  IF -->|"true (阻断)"| EB["end_blocked: blocked_audit_json (0 Token)"]
  IF -->|"false (放行)"| KB["kb_retrieve_active: 手动过滤 doc_status is active"]
  KB --> TP["tpl_llm_payload: 封装不可信数据块"]
  TP --> LLM["llm_compliance_qa: 国产非思考模型 + Retry=2"]
  LLM -->|"成功"| G2["code_schema_gate: Schema硬校验 + HITL门禁"]
  G2 --> EA["end_approved: approved_response_json"]
  LLM -->|"fail-branch"| TF["tpl_fallback: 降级载荷封装"]
  TF --> EF["end_fallback: degraded_fallback_json (转人工)"]
```

### 图 3：数据流与评测流图

```mermaid
flowchart LR
  D1["制度库 Markdown / PDF"] --> D2["版面清洗 + 表格完整性保护"]
  D2 --> D3["父子块切分 (320子/1200父) + 版本元数据"]
  D3 --> D4["知识索引库 (BM25 + 2-gram TF-IDF)"]
  D4 --> D5["结构化 JSON 审查响应 + TraceID"]
  D5 --> D6["飞书风险台账 (幂等去重)"]
  D5 --> D7["40题跨厂商评测 + 13题人工复核表"]
  D8["PRD + 原始脏缺陷"] --> D9["QA辅助 + 5项检查"]
  D9 --> D10["禅道/Jira UTF-8 BOM CSV (PENDING_REVIEW)"]
```

## 3. CRUD 安全校验、初始化与监控埋点

| 操作或阶段 | 约束与审计规则 |
| :--- | :--- |
| Create（写入台账） | 必带 `biz_id + action_type` 生成的 SHA-256 幂等键，重复提交返回 `DUPLICATE_IGNORED`；无明确写意图强制 `approval_required=false` |
| Read（检索查询） | 默认强绑 `doc_status = active` 硬过滤，不默认召回 2025 废止制度 |
| Update / Delete | AI 无直接改库与删档权限；制度废止仅做逻辑软删除（标 `abolished`），审计 Trace 留存不少于 180 天；缺陷单禁止 AI 自动关单 |
| 历史数据初始化 | 存量文档先经 `parser_chunker.py` 清洗并人工抽检表格完整性；旧版文档标为 `abolished` 隔离留存 |
| 上线监控与成本 | 质量看 Layer 1 硬校验通过率、人工改判率（高于 15% 触发错题复盘）和拒答率；稳定性看 P95 时延、`fail-branch` 降级率和注入拦截数；成本看前缀缓存命中率（目标不低于 50%）和 80/20 分级路由占比 |
