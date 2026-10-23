# 工作台助手抽屉：修正浅色主题下的嵌套卡片层级缺失

Written against: `3b606f8` + 本地未提交改动（globals.css 浅色 token、WorkspaceAssistant.tsx 新增、CaseWorkspaceView.tsx 集成）

## Evidence chain

- Surface: `/cases/[id]` 案件工作区 → 下方「工作台助手」抽屉（`WorkspaceAssistant`，打开态）
- Problem: 抽屉外壳与内嵌内容卡片在浅色主题下都是 `bg-white` + `border-line`，嵌套时无底色/描边层级区分，卡片扁平、结构化层次缺失
- Design evidence: 同任务内直接矛盾——容器（外壳）与内容（每个子组件顶层卡片）使用完全相同的 `bg-white border-line` 呈现，无法区分"外层收纳容器"与"内层内容卡片"
- Owner: `frontend/components/case-workspace/WorkspaceAssistant.tsx`
- Scope and affected surfaces:
  - 直接：`WorkspaceAssistant.tsx` 外壳与其内容区
  - 受影响：`EvidenceManager.tsx`、`CaseTimeline.tsx`、`RiskDashboard.tsx`、`LitigationChecklist.tsx`、`ReasoningVisualization.tsx`（均为内嵌顶层卡片）
- Uncertainty: 无渲染截图；但 token 解析确定性证明外壳与内层卡片同色同描边，且这是同任务内的直接矛盾，不依赖主观判断

## Design decision

将抽屉外壳识别为"收纳容器"，用次级表面 `--surface-subtle`（浅灰）与内层白色卡片区分；内容区保持 `--surface`（白），使"容器 → 内容"形成明确的底色层级。这是最小、可复用的修改，不改任何子组件或业务逻辑。

## Reuse

- Token: `var(--surface-subtle)`（已在 `:root` 定义为 `#F1F3F7`，现存 token，无需新增）
- Exemplar: `frontend/components/case-workspace/CaseStatusBar.tsx`（外壳浅色卡片 + 内层白卡片的现有分层模式可参考）
- 不需要新 primitive：现有 token 体系已能表达此决策

## Changes

1. `frontend/components/case-workspace/WorkspaceAssistant.tsx`
   - Change: 把展开态外壳 `<div className="rounded-lg border border-line bg-white shadow-sm">` 改为 `rounded-lg border border-line bg-[var(--surface-subtle)] shadow-sm`（容器用次级表面）
   - Preserve: tab 头部、子 tab、内容区 `max-h-[70vh] overflow-y-auto` 结构不变；各内嵌子组件（EvidenceManager 等）保持不变
   - Verify: 打开工作台助手后，抽屉底色为浅灰（`--surface-subtle`），内层证据/时间线/风险/清单卡片为白色，视觉上能区分容器与内容；所有 tab 切换仍正常

## Scope

- Inherit: `WorkspaceAssistant` 是唯一新增的助手容器，无其他消费者
- Verify: 运行 `pnpm build`；手动/渲染确认抽屉打开时容器与内层卡片有底色层次
- Exclude: 不改 EvidenceManager/CaseTimeline/RiskDashboard/LitigationChecklist/ReasoningVisualization 的内部；不改任何后端/API/审计能力

## Validation

- Product: 工作台助手的审查/审计两个 tab 在浅色主题下有清晰层级，主视区仍聚焦当前阶段
- Interface: 案件工作区 `/cases/[id]`；抽屉收起态（虚线按钮）与展开态；四个审查子 tab + 三个审计子 tab；窄/宽视口
- System: 复用现有 `--surface-subtle` token，不引入并行白卡片模式
- Repository: `pnpm build` → 通过；`git diff --check` → 通过

## Stop conditions

- Stop if `--surface-subtle` token 被移除或改名；或业务上希望抽屉外壳也保持纯白（即层级缺失是刻意为之）。

## Design documentation

- After acceptance and validation: 记录到 `LexFlow-UIUX-Redesign-Plan.md` 的 Design System 段落：「助手容器使用 `--surface-subtle` 次级表面以区分内层内容卡片」；除此外不改其他设计文档。
