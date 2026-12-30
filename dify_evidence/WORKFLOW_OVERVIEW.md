# Dify Workflow v2 架构总览

本文件对应可导入定义文件 [compliance_rag_workflow_v2.yml](compliance_rag_workflow_v2.yml)（Dify `0.6.0` workflow，共 **11 个节点 / 10 条边 / 3 个结束节点**）。

## 节点拓扑图

```mermaid
flowchart TD
  start_input["start_input<br/>用户输入与单据号接入<br/>(user_query / biz_id / active_version)"]
  code_guard_in["code_guard_in<br/>前置安全护栏<br/>(PII脱敏 / 上下文防注入 / 写意图识别 / 16位SHA-256幂等键)"]
  ifelse_risk{"ifelse_risk<br/>风险分流<br/>(is_blocked == 'true'?)"}
  end_blocked["end_blocked<br/>阻断审计结束 (0 Token)<br/>输出: blocked_audit_json"]
  kb_retrieve_active["kb_retrieve_active<br/>生效制度检索<br/>(manual过滤 doc_status=active, top_k=4, score≥0.4)"]
  tpl_llm_payload["tpl_llm_payload<br/>LLM 输入载荷封装<br/>(untrusted_doc 隔离 + 上下文变量透传)"]
  llm_compliance_qa["llm_compliance_qa<br/>国产模型合规审查<br/>(qwen-flash, enable_thinking=false, retry=2)"]
  code_schema_gate["code_schema_gate<br/>Schema 硬校验与 HITL 门禁<br/>(清洗think标签/围栏 / 字段校验 / 写意图强置PENDING_HITL)"]
  end_approved["end_approved<br/>核准/待审响应结束<br/>输出: approved_response_json"]
  tpl_fallback["tpl_fallback<br/>异常降级载荷封装<br/>(fail-branch → DEGRADED_FALLBACK)"]
  end_fallback["end_fallback<br/>降级兜底结束<br/>输出: degraded_fallback_json"]

  start_input --> code_guard_in
  code_guard_in --> ifelse_risk
  ifelse_risk -->|"true (阻断)"| end_blocked
  ifelse_risk -->|"false (放行)"| kb_retrieve_active
  kb_retrieve_active --> tpl_llm_payload
  tpl_llm_payload --> llm_compliance_qa
  llm_compliance_qa -->|"source (成功)"| code_schema_gate
  llm_compliance_qa -->|"fail-branch (异常)"| tpl_fallback
  code_schema_gate --> end_approved
  tpl_fallback --> end_fallback
```

## 节点职责明细

| 节点 ID | 类型 | 关键配置与安全边界 |
| :--- | :--- | :--- |
| `start_input` | `start` | 接入 `user_query`（必填，≤2000）、`biz_id`（必填，幂等键种子）、`active_version`（默认 `v2026`） |
| `code_guard_in` | `code` (Python3) | 手机号/身份证/银行卡脱敏；上下文感知 Prompt 注入检测；写意图关键词识别；生成 16 位 SHA-256 幂等键与 `TraceID`；平铺单层 JSON 规避沙箱嵌套上限 |
| `ifelse_risk` | `if-else` | `is_blocked == "true"` 直连 `end_blocked`，0 Token 阻断；否则放行检索 |
| `end_blocked` | `end` | 输出 `blocked_audit_json` |
| `kb_retrieve_active` | `knowledge-retrieval` | `metadata_filtering_mode: manual`，强制 `doc_status is active`，隔离 2025 废止版文档；`top_k=4`、`score_threshold=0.4` |
| `tpl_llm_payload` | `template-transform` | 显式透传 `trace_id`/`biz_id`/`idempotency_key`/`write_intent`，并将检索片段包裹在 `<untrusted_doc>` 中 |
| `llm_compliance_qa` | `llm` | `enable_thinking: false`、`temperature: 0.0`、`max_tokens: 1024`、`structured_output_enabled: false`（Prompt 约束纯 JSON）；`max_retries: 2` + `error_strategy: fail-branch` |
| `code_schema_gate` | `code` (Python3) | 剥离 `<think>` 与代码围栏；硬校验 6 个必填字段及枚举值；残余 PII 二次脱敏；写意图强制 `status=PENDING_HITL`（超时 30 分钟默认驳回），只读咨询强制 `approval_required=false` |
| `end_approved` | `end` | 输出 `approved_response_json` |
| `tpl_fallback` | `template-transform` | `fail-branch` 捕获重试耗尽异常，输出合法降级 JSON（`DEGRADED_FALLBACK` + `requires_human_approval: true`） |
| `end_fallback` | `end` | 输出 `degraded_fallback_json` |
