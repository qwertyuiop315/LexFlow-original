# LexFlow Evidence Intelligence & Domain Reasoning Sprint Report

## 1. Sprint Scope

本轮只强化现有 Skill 的法律方法结构和离线验证，不新增案件页面，不重构 Workflow，不修改 Controlled Generation 核心协议、既有 Validator 或旧 Benchmark scorer，也未进行线上部署。

验证数据全部为合成脱敏案件，不是真实法院案例。真实 LLM、北大法宝法规 MCP、类案 MCP 和律师工时均未在本轮测量。

## 2. Evidence Intelligence

`EvidenceAnalysisSkillV1` 已从“事实—证据矩阵”升级为：

请求权 → 构成要件 → 证明要求 → 举证主体 → 证明标准 → 现有证据 → 缺口原因 → 补强行动

每个证据行新增并校验：

- `evidence_requirement`
- `burden_party`
- `proof_standard`
- `missing_reason`
- `strengthening_action`
- `requirement_id`
- `support_slot_key`

证据引用继续受输入清单约束。缺失材料只能进入缺口与补强行动，不能作为已有证据。复制件和截图可以参与初步关联，但会明确产生原件或原始载体核验要求。

## 3. Domain Claim Frameworks

新增 `ClaimFrameworkRegistry`，当前提供：

| Framework | Scope | Controlled Generation |
|---|---|---|
| `contract` | 合同、买卖、技术服务 | 兼容现有合同 CG |
| `labor` | 劳动争议 | 通过显式映射进入现有 CG |
| `construction` | 建设工程、施工、工程价款 | 不兼容合同 CG，误入时 fail closed |
| `general` | 其他民事请求 | 不兼容合同 CG，需后续专用框架 |

领域解析优先检查建设工程，再检查劳动和一般合同，保证“建设工程施工合同纠纷”不进入合同默认请求权。请求目标的重叠短语已做消歧，例如“恢复劳动关系”不会同时生成通用“确认劳动关系”请求。

## 4. Legal Support To Evidence

`LegalSupportPlanningSkillV1` 的每个 Support Slot 现在同时输出：

- 该法律问题需要证明什么；
- 初步举证主体；
- 初步证明标准；
- 预期材料类别。

法律研究服务将这些证明要求写入工作单输入和版本事件负载，保留争点、Support Slot 与 Evidence Requirement 的追踪关系。LLM 输出缺少新字段时，系统会保守补齐方法字段，再执行结构校验。

当前持久化边界：`LegalSupportSlot` 数据库表仍保存原有法律支撑字段，新增证明要求通过 Skill 输出、工作单输入和事件负载留存；现有 `Evidence` 表仍为平面证据记录，尚未把五个新字段建立为独立数据库列。该限制不能解释为完整证据链产品已数据库化。

## 5. Validation Benchmark

数据集共 10 个合成脱敏案件：

- 合同 3；
- 劳动 3；
- 建设工程 2；
- 其他民事 2。

正式离线报告：`LexFlow-Legal-Intelligence-Validation-Report.md`。

| Core metric | Result | Threshold |
|---|---:|---:|
| Claim precision | 96.7% | 重点观测 |
| Claim recall | 100.0% | 重点观测 |
| Specific evidence gap recall | 100.0% | > 70% |
| Legal Support slot recall | 100.0% | 重点观测 |
| Construction payment claim recall | 100.0% | > 80% |

上述结果只表示当前 10 个合成样本上的确定性方法回归。Claim precision 未达到 100% 的原因是“解除、返还并审查可证明损失”同时触发了损害赔偿候选；系统保留该显式损失请求供律师确认，而不是静默排除。规则和期望数据来自同一内部验证设计，不能作为外部泛化能力、模型法律准确率或律师效率证明。

## 6. Safety Boundaries

- 工程和其他领域不能静默进入合同 Controlled Generation。
- Claim Skill 继续禁止默认 `BREACH_DAMAGES`。
- Evidence Skill 不生成输入清单外的已有证据。
- 所有 Skill 输出仍标记待律师复核。
- 本轮未调用真实 LLM 或 MCP，报告保持 `not_measured`。
- 本轮未修改 Workflow、版本链或 Validator 严格度。

## 7. Verification

已通过的分组验证：

- Evidence/Domain Benchmark、CG 专项：69 passed；
- 法律研究兼容：25 passed；
- 法律研究、Skill、发布和版本链回归：31 passed + 67 passed；
- 完整后端回归：473 passed, 6 skipped；
- 前端生产构建：通过；
- Python `compileall`：通过；
- `git diff --check`：通过。

## 8. Next Step

下一阶段应优先完成两项，而不是继续增加 Skill：

1. 将 Evidence Requirement 和证明链行映射到正式案件证据版本，设计可审计的持久化结构和律师修改记录。
2. 建立独立人工金标准，使用真实但依法脱敏的案件材料分别验证真实 LLM 输出、真实 MCP 检索结果和律师审阅时间。
