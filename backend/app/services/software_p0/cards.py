"""Stable rendering used by archived enhanced reports."""


def evidence(data):
    if "error" in data:
        return [
            {
                "id": "S10",
                "observation": data["error"],
                "support": "无增强分析数据。",
                "limit": "请重新比较。",
            }
        ]
    git = data["git"]
    cards = [
        {
            "id": "S10",
            "observation": git["summary"],
            "support": "共同提交 " + (git.get("common") or "未定位"),
            "limit": "每侧最多 100 条提交。提交关系不能认定首次创作时间或作者。",
        }
    ]
    for i, row in enumerate(data["rows"], 11):
        ratio = "不适用" if row["similarity"] is None else f"{row['similarity']:.2%}"
        cards.append(
            {
                "id": f"S{i}",
                "observation": f"{row['label']}相似度 {ratio}，剩余 {row['remaining']} 种结构。",
                "support": "、".join(row["samples"][:2]) or "没有可定位的匹配样本。",
                "limit": "仅覆盖部分函数内静态关系，无法证明语义等价或复制方向。",
            }
        )
    lib = data["library"]
    cards.append(
        {
            "id": "S13",
            "observation": f"已比对 {lib['checked']} 个 JS 文件，增强分析排除 {lib['excluded']} 个完全相同文件（含上游）。",
            "support": "、".join(
                f"{h['side']} {h['path']} · {h['package']}（{'一致' if h['exact'] else '候选'}）"
                for h in lib["hits"][:3]
            )
            or "无匹配样本。",
            "limit": f"仅覆盖 {lib['packages']} 个 npm 包。局部匹配需复核，许可声明不能证明授权。",
        }
    )
    return cards
