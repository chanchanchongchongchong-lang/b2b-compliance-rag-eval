# 2 页精简 PRD + 三张核心架构图（交付版）

> **产品名称**：企业合规知识库 RAG 审查与 QA 提效副驾  
> **适用场景**：企业 SaaS、硬科技制造、持牌金融等高合规 B 端场景（合同/标书预审、制度查询、售前 POC 风险台账流转与发版前 QA 提效）  
> **版本口径**：对齐 V2 实跑交付态（40 题跨厂商评测 + 11 节点 Dify Workflow + QA 双 CSV 门禁 + 2026 年 12 月国产非思考模型牌价）

---

## 1. 背景与验收目标

- **业务痛点**：法务/采购与售前团队审查合同及制度条款时，存在多版本混用、跨行表格数字漏读、外部文档藏注入指令、飞书台账手工登记易遗漏等问题；测试团队则面临 PRD 改版后用例覆盖不全、缺陷单要素缺失与重复提单痛点。
- **本期范围**：交付内网合规可私有化的「制度预审 RAG + 安全护栏 + 写操作人工审批门禁（HITL）+ 飞书台账载荷 + QA 用例/缺陷分诊副驾」闭环。
- **真实验收结果与上线门槛**：
  - 40 题黄金测试集：Layer 1 硬校验 **`100.00% (40/40)`**、综合通过率（L1 ∩ L2）**`92.50% (37/40)`**、端到端平均耗时 **`1598.70 ms`**（3 题非致命边缘项进入人工抽样复核表）。
  - QA 提效副驾：5 道质量门禁 **`100.00% (5/5)`**（16 条禅道用例 + 20 条 Jira 缺陷），人工采纳/补漏指标 `[待人工盲抽填入]`。
  - 成本红线：40 题跨厂商回归 10 轮 `< ¥5.00`（实测标准高峰 **`¥1.81`**）；百人企业月度预算控制在百元内（推荐方案 A **`¥57.38/月`**）。

---

## 2. 角色权限与三张核心架构图

- **业务/售前人员**：只读问答、条款比对、查看引用依据与风险等级；无直接改库权限。
- **法务/业务审批人**：处理挂起的写操作审批请求，30 分钟内人工签核，超时默认自动驳回（`REJECTED_TIMEOUT`）。
- **知识库管理员**：维护制度文档 `doc_status`（`active` / `abolished`）标签与归档留痕，禁止物理删除历史版本。
- **QA 测试工程师**：复核 AI 生成的禅道用例与 Jira 缺陷分诊表（`PENDING_REVIEW`），保留 P0 定级、关单与补漏的最终裁决权。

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

### 图 2：系统架构与门禁流程图（对齐 Dify 0.6.0 · 11 节点）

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

### 图 3：数据与评测闭环流图

```mermaid
flowchart LR
  D1["制度库 Markdown / PDF"] --> D2["版面清洗 + 表格完整性保护"]
  D2 --> D3["父子块切分 (320子/1200父) + 版本元数据"]
  D3 --> D4["知识索引库 (BM25 + 2-gram TF-IDF)"]
  D4 --> D5["结构化 JSON 审查响应 + TraceID"]
  D5 --> D6["飞书风险台账 (幂等去重)"]
  D5 --> D7["40题跨厂商评测 + 13题人工复核表"]
  D8["PRD + 原始脏缺陷"] --> D9["QA副驾 + 5道质量门禁"]
  D9 --> D10["禅道/Jira UTF-8 BOM CSV (PENDING_REVIEW)"]
```

---

## 3. CRUD 安全校验、初始化与监控埋点

| 操作 / 阶段 | 强制约束与审计规则 |
| :--- | :--- |
| **Create（写入台账）** | 必带 `biz_id + action_type` 生成的 SHA-256 幂等键，重复提交返回 `DUPLICATE_IGNORED`；无明确写意图强制 `approval_required=false` |
| **Read（检索查询）** | 默认强绑 `doc_status = active` 硬过滤，严禁默认召回 2025 废止制度 |
| **Update / Delete** | AI 无直接改库与删档权限；制度废止仅做逻辑软删除（标 `abolished`），审计 Trace 留存 ≥180 天；缺陷单禁止 AI 自动关单 |
| **历史数据初始化** | 存量文档先经 `parser_chunker.py` 清洗并人工抽检表格完整性；旧版文档打标 `abolished` 留痕隔离 |
| **上线监控与成本** | 质量：Layer 1 硬校验通过率、人工改判率（>15% 触发 Badcase 复盘）、拒答率；稳定性：P95 时延、`fail-branch` 降级率、注入拦截数；成本：前缀缓存命中率（目标 ≥50%，保静态前缀字节恒定）与 80/20 分级路由占比 |
