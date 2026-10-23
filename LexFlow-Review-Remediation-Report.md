# LexFlow 审查整改报告（Review Remediation Report）

> 本报告针对第三方只读审查指出的生产阻塞问题，逐一说明核实结果与修复措施。
> 认可审查的核心判断：之前报告将"结构存在/测试通过/前端编译成功"误等同于"在线功能闭环和生产就绪"，那是过度乐观的表述。本报告予以纠正。

## 审查问题与修复状态总览

| # | 问题 | 严重度 | 核实 | 状态 |
|---|------|-------|------|------|
| 1 | LLM Gateway 使用调用方 session 时提前 commit 业务事务 | P1 | ✅ 属实 | ✅ 已修复 |
| 2 | fallback 审计 model=None 违反 NOT NULL，无法落库 | P1 | ✅ 属实 | ✅ 已修复 + 测试 |
| 3 | AI 设置页 / Controlled Reasoning 调用不存在后端 API | P1 | ✅ 属实 | ✅ 已修复 |
| 4 | Claim Skill 死路径永远走 fallback | P1 | ✅ 属实 | ✅ 已修复 |
| 5 | Claim 过滤空集合 fail-open | P1 | ✅ 属实 | ✅ 已修复 + 测试 |
| 6 | 生产迁移文档停留在 0012/0013 | P1 | ✅ 属实 | ✅ 已修复 |
| 7 | 顶层 catch-all fallback 绕过 ALLOW_LOCAL_AI_FALLBACK=false | P2 | ✅ 属实 | ✅ 已修复 |
| 8 | Evidence 成功路径重复记录两条日志 | P2 | ✅ 属实 | ✅ 已修复 |
| 11 | BaseSkill.execute 用 (None, invocation) 伪装成功 | P2 | ✅ 属实 | ✅ 部分缓解（见下文） |

## 修复细节

### 1.（P1）Gateway 不提前提交业务事务

`LLMGateway._audit()` 之前无论自持还是共享 session 都执行 `db.commit()`。改为：

- **自持 session**（无调用方传入）→ `db.commit()`（仅审计自身的独立事务）
- **共享调用方 session** → 仅 `db.flush()`，由上层事务统一决定 commit/rollback

这样证据删除、脱敏状态更新等尚未完成的业务修改不会再被基础设施层提前提交。

### 2.（P1）fallback 审计真正落库

- 修复 `model=None` → 使用 `model="deterministic-local"`（非空值）
- 修复 fallback 审计路径（用独立 session，模型非空，可 commit）
- 新增 2 个真实数据库测试：
  - `test_fallback_audit_persistence.py`：缺少 API Key + 允许 fallback → 断言业务结果为 fallback、数据库中确有 `execution_mode=fallback` 的记录
  - `test_gateway_audit_uses_flush_not_commit`：回归断言 `_audit` 对共享 session 只 flush

### 3.（P1）缺失后端 API 已实现

在 `main.py` 新增以下端点（已通过 FastAPI 路由 + TestClient 验证）：

- `GET/PUT /admin/llm-settings`（读取/切换模型，受 `ADMIN_SETTINGS_TOKEN` 保护）
- `GET /admin/ai-executions`（查询 AI 执行日志）
- `POST /cases/{id}/reasoning/generate`（生成受控推理快照）
- `GET /cases/{id}/reasoning-snapshots/latest`（读取最新推理快照）

### 4.（P1）Claim Skill 真正调用 Gateway

- 移除错误的 `from ..framework.llm_provider import generate_structured` 死路径
- `run()` 现直接调用统一 `generate_structured`
- 修正 `fallback` lambda：改为返回 dict（匹配 `_claim_output_model`），而非返回 `ClaimAnalysisResult` 对象，解决 ValidationError
- 移除顶层无条件 fallback，让 `ALLOW_LOCAL_AI_FALLBACK=false` 生效

### 5.（P1）Claim 过滤 fail-closed

- `filter_candidate_by_claims` 空集合时现在抛出 `ClaimFilterError`，不再返回原始 candidate（fail-open）
- `LegalReasoningService._generate` 捕获 `ClaimFilterError` 时 fail-closed：抛 `LegalReasoningRuntimeError`，阻止生成带默认 BREACH_DAMAGES 的候选
- 新增 `test_filter_empty_kept_keys_raises_claim_filter_error_fail_closed` 测试

### 6.（P1）文档同步到 0014

- README.md：3 处版本引用更新到 `0014_skill_audit`
- DEPLOYMENT.md：upgrade/current/head/guard 引用全部更新，回滚边界描述修正（回滚 0014/0013/0012）

### 7.（P2）统一 fallback 政策

- Claim Skill 的 `run()` 移除无条件 catch-all fallback，交由统一 Gateway 依据 `ALLOW_LOCAL_AI_FALLBACK` 决定

### 8.（P2）Evidence 成功不再重复审计

- 移除 `generate_evidences_with_llm` 成功路径的二次 `_audit`，成功日志只由 Gateway 记录一次
- 保留空结果/异常路径的显式 fallback 审计

## 仍需人工跟进 / 未完全解决

1. **BaseSkill.execute() 的 (None, invocation) 契约（审查#11）**：已将 Claim 集成改为传播 `ClaimFilterError`，但 `BaseSkill.execute()` 仍返回 `(None, failed)`。要彻底修复需统一为「失败抛异常」或「显式 `SkillExecutionResult`」。已降低直接空值风险，但未重构基类（避免破坏 Skill 测试契约）。
2. **真实 PostgreSQL 迁移测试**（6 个 skipped 中）：0013/0014 在真实 Postgres 的升级/回滚仍需在 CI/真实库验证。
3. **北大法宝 MCP、GLM Controlled Reasoning 在线**：需真实环境 + Key 才能验证。
4. **SKILL 本地数据库旧报告**：本地 Demo 数据库 2 份报告均为旧模板（非 8 段新模板），真实生成会走新模板。
5. **Commit 拆分**：当前 63 个工作区条目未提交，建议按功能拆分（审查给出 7 个 Commit 建议）。

## 测试结果

```
后端: 333 passed, 6 skipped
  含新增测试：
    - test_fallback_audit_persistence.py (2)  — fallback 落库 + flush 回归
    - test_claim_cg_integration.py (5)        — claim 过滤 fail-closed
前端: pnpm build 通过
端点: /admin/llm-settings, /admin/ai-executions, /reasoning/generate, /reasoning-snapshots/latest 均已注册并返回真实数据
```

## 生产就绪度修正

- 前次报告：~4/10（放大了"闭环"与"就绪"）
- 本次修复后仍应定位为 **Architecture Preview / Integration Worktree**，而非 Production Ready
- 剩余上线风险：PostgreSQL 实测、真实 MCP/GLM 在线、Skill 基类契约统一、提交拆分
