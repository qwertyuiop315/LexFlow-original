"""One decision per evidence family, no additive probability."""


def assess(report, data):
    a, b = data["sides"][:2]
    reasons = []
    cautions = []
    baseline = len(report["profiles"]) == 3
    if not baseline:
        cautions.append("未提供共同上游，需核查模板、公开规范和许可")
    if data["partial"]:
        cautions.append("解析或索引存在缺口")
    if data["changed"]:
        cautions.append("常量差异可能改变输出，请复核边界输入")
    if data["repeated"] or a["templates"] or b["templates"]:
        cautions.append("重复结构或短调用模板已从独有逻辑候选中排除")
    if report.get("lineage", {}).get("conflicts"):
        cautions.append("原有结构检测发现参数或常量冲突")
    arch = report.get("architecture", {})
    git = report.get("archaeology", {}).get("git", report.get("advanced", {}).get("git", {}))
    if git.get("common"):
        cautions.append("发现共同提交，优先查验继承范围与授权")
    if any(p.get("repositories") for p in report["profiles"]):
        cautions.append("多仓聚合快照不合并各仓的 Git 谱系")
    if report.get("advanced", {}).get("library", {}).get("hits"):
        cautions.append("存在第三方库线索，核查相同代码是否属于依赖")
    if any(
        report.get(k, {}).get("error")
        for k in ("architecture", "semantic", "archaeology", "refactoring", "advanced")
    ):
        cautions.append("部分增强分析未完成")
    alignment = data.get("expression", {}).get("alignment")
    near = len(alignment["pairs"]) if alignment else 0
    if alignment and alignment["partial"]:
        cautions.append("改写定位存在未覆盖区域，不能据此排除其他对应")
    if near:
        reasons.append(f"发现 {near} 段近似对应，需核对插入、移动及改写内容")
    if data["matched"]:
        reasons.append(f"结构与逻辑合并计为一组，定位 {data['matched']} 对候选")
    preserved = arch.get("common", 0) if not arch.get("uncertain") else 0
    if preserved:
        reasons.append(f"已对齐组件共有 {preserved} 条静态依赖")
    if report["metrics"]["remaining"]:
        reasons.append("存在未被所给上游解释的词元片段" if baseline else "存在共同词元片段")
    if not a["indexed"] or not b["indexed"] or data["partial"]:
        level = "材料不足，无法判断"
    elif data["strong"] >= 2 and preserved and not cautions:
        level = "重点复核"
    elif (
        data["strong"]
        or near
        or data["changed"]
        or report.get("refactoring", {}).get("splits")
        or report.get("refactoring", {}).get("merges")
    ):
        level = "建议复核"
    elif reasons:
        level = "有限线索"
    else:
        level = "暂未发现充分对应"
    cautions.append("等级仅用于安排人工复核，不推断复制方向或权属")
    return dict(
        **data,
        version="p7-v1",
        level=level,
        reasons=reasons or ["未形成可交叉核查的对应证据"],
        cautions=cautions,
        limit="函数内静态近似。按返回值回溯定义和控制条件，动态绑定、类型转换及副作用可能遗漏。",
    )
