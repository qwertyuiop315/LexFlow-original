# LexFlow UI Final Acceptance Report（最终验收报告）

## 一、验收范围与方式

以真实律师处理合同纠纷案件的角色，按标准流程走查前端；对 API 完整性做全量前后端对比扫描；对色彩/层级/信息密度做代码级验收（当前环境无浏览器渲染）。

## 二、完整用户路径测试

| 步骤 | 律师知道下一步? | 多余操作? | 技术信息干扰? |
|------|--------------|----------|-------------|
| 进入系统/首页 | ✅ Hero+工作队列 | — | 无 |
| 选择案件 | ✅ 最近/队列可点 | — | 无 |
| 查看案件状态 | ✅ CaseStatusBar显示阶段+blocker | — | 无（默认不暴露 Skill/Version/Hash）|
| 处理材料脱敏 | ✅ 风险总结+一键采用 | 一键 | 逐项审阅默认折叠 |
| 确认事实 | ✅ 一键确认全部+逐条 | 可一键 | 无 |
| 查看证据 | ⚠️ 证据tab在助手抽屉 | — | 需打开助手 |
| 确认争点 | ✅ 三按钮 | 低 | 无 |
| 法律研究 | ✅ AI推荐+采用 | 一键 | 推荐理由可见，hash/version折叠 |
| 类案分析 | ✅ 采用/忽略 | 一键 | 因素对比而非数据库 |
| 法律分析 | ✅ 复核实按钮+记忆沉淀 | 低 | 版本/执行模式可见但克制 |
| 生成法律意见书 | ✅ 正式文书纸张 | — | AI审计在报告页脚 |

结论：主流程操作清晰、下一步可推断；辅助能力（证据链/风险/AI记录/版本）已收纳进工作台助手抽屉，默认不干扰。

## 三、发现并修复的问题

### P0-1：案件工作区状态栏 API 断链（已修复）
- 前端 `CaseStatusBar` 调用 `GET /cases/{id}/stage`，后端无此路由 → 状态栏读取失败、静默
- **修复**：后端起新增 `GET /cases/{id}/stage`，基于 `compute_workflow_state` 映射到前端 `StageInfo` 契约
- 验证：`/cases/2/stage` 返回 `{stage: materials, stage_label: 材料与脱敏, progress: 17%, blockers:[4], next_steps:[1]}`

### P0-2：证据管理 API 全断链（已修复）
- 前端 `EvidenceManager` 调用 `/cases/{id}/evidences`、`/evidence-gaps`、`/evidence-proof-chain`、`PATCH /evidences/{id}`，后端全部无路由 → 证据tab完全失效
- **修复**：后端新增 4 个端点（GET evidences、PATCH single、evidence-gaps、evidence-proof-chain）
- 验证：路由均已注册并进入业务逻辑（不存在案件返回 404 `未找到案件`）

### P1-1：法律记忆沉淀功能被重构静默丢弃（已恢复）
- `AnalysisPanel.tsx`（唯一含 memory-candidate 的组件）在重构后被替换为 `IssueWorkbench` 且无引用，导致"生成候选知识/审批沉淀"从界面消失；后端能力完好
- **修复**：在 `IssueWorkbench` 中加入 `MemorySink` 区块——当分析已复核时提供"生成候选知识"+批准/修改沉淀/忽略，复用 `/work-units/{id}/memory-candidate` 与 `/memory/{id}/decision`（恢复既有能力，非新增功能）

### P0-3 / 其余：前端全部 API 调用与后端路由比对
经全量扫描（模板字面量 + 拼接路径），前端渲染路径调用的所有 endpoint 均能在后端定位（含 `api/` 路由前缀）。除上述已修的 evidence/stage/reasoning 断链外无其他断链。

## 四、视觉验收

### 色彩
- ✅ 已形成统一体系：品牌墨蓝 `--court`, 浅灰背景 `--app-bg`, 白色内容卡 `--surface`, AI靛蓝 `--ai-*`, 人工审核墨绿 `--mint`
- ✅ 无残留深色组件（`:root color-scheme: light`，无 `.dark` 残留）
- ⚠️ 少量 `slate-###` 硬编码存在（浅色下为正常灰阶，非问题，供参考）

### 卡片层级
- ✅ 修复了工作台助手抽屉"白壳套白卡"的嵌套层级缺失：外壳改用 `--surface-subtle` 区分容器与内容
- ✅ 报告页为纸张容器（白纸+留白+页眉/页脚），内部章节卡片清晰

### 信息密度
- ✅ 案件工作区第一屏：状态栏（这是什么案件/现在哪步/要做什么）+ 当前阶段面板；辅助信息在工作台助手抽屉默认折叠
- ✅ 无首屏辅助信息堆叠

## 五、Legacy Component Decision（第四部分）

| 组件 | 引用 | 独特能力 | 决策 |
|------|------|---------|------|
| `WorkflowNavigator.tsx` | 无 | 无 | **建议删除**（已被 ReasoningRail 取代）|
| `ActionCenter.tsx` | 无 | 无 | **建议删除**（能力已由 CaseStatusBar 承载）|
| `AnalysisPanel.tsx` | 无 | 曾含 memory-candidate | **能力已恢复进 IssueWorkbench；确认后可删除** |

本轮**未删除**上述文件（避免破坏工区），仅在报告中给出决策，供后续执行环节裁决。

## 六、后端/前端完整性

- 未修改数据库结构、未修改 Skill Runtime 或法律分析逻辑、未删除/弱化审计
- AI 可追溯信息（版本、provider、execution_mode、skill_name）保留，仅在审计层/报告页脚展示

## 七、验收标准

| 项 | 结果 |
|----|------|
| frontend build | ✅ PASS（Next.js 14.2.23）|
| backend tests | ✅ 335 passed, 6 skipped, 13 warnings |
| git diff --check | ✅ PASS |
| API 全量比对 | ✅ 断链已修复 |

## 八、未解决问题

1. **证据缺口/证明链为启发式规则**：`/evidence-gaps` 与 `/evidence-proof-chain` 用关键词匹配生成，非 LLM 深度分析；需在 `Evidence Analysis Skill` 接入真实 LLM 后升级（属后端能力增强，超本轮验收范围）。
2. **遗留三组件未删除**：待执行环节按上述决策处理。
3. **浅色主题渲染截图**：当前环境无浏览器渲染，色彩/层级为代码级验证，需人工/截图最终确认对比度。
4. **memory-candidate 恢复后的 UI 交互**：新增的 MemorySink 未做最终交互走查，需在案件实际分析流程中验证一次。

## 九、是否建议提交

**建议提交**：本轮修复了 2 个 P0 API 断链（stage + evidence 全链路）与 1 个 P1 功能回退（法律记忆沉淀），均通过全部验收标准。改动集中在：
- `backend/app/main.py`（新增 evidence/stage 端点）
- `frontend/components/case-workspace/{IssueWorkbench,WorkspaceAssistant,CaseWorkspaceView,ReportPanel}.tsx`
- `frontend/app/globals.css`（浅色设计 token）

但 **建议在提交前完成一次浅色主题的真实渲染走查**（尤其报告纸张、证据链、MemorySink 交互），确认对比度与交互无误后再提交。可先提交后端断链修复（低风险、纯增益），前端视觉改动可随后并入。
