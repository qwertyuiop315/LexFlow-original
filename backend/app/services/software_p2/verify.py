"""Offline verification CLI. Use independently trusted tool and expected report digest."""

import argparse
import json
import re
import sys
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from software_worker import LANGUAGES, file_fingerprints, sources


class OS:
    # Portable equivalent of the OS analyzer normalization used for C-family and Rust.
    keywords = {
        "asm",
        "async",
        "await",
        "break",
        "case",
        "const",
        "continue",
        "default",
        "do",
        "else",
        "enum",
        "extern",
        "false",
        "fn",
        "for",
        "if",
        "impl",
        "inline",
        "int",
        "let",
        "long",
        "loop",
        "match",
        "mod",
        "mut",
        "pub",
        "return",
        "short",
        "sizeof",
        "static",
        "struct",
        "switch",
        "true",
        "typedef",
        "unsafe",
        "unsigned",
        "use",
        "void",
        "volatile",
        "while",
    }

    @staticmethod
    def _normalised_token_positions(text):
        text = re.sub(
            r"//.*?$|/\*.*?\*/|^\s*#(?!\s*include\b).*$",
            lambda m: re.sub(r"[^\n]", " ", m[0]),
            text,
            flags=re.S | re.M,
        )
        text = re.sub(
            r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""", lambda m: "STR".ljust(len(m[0])), text
        )
        pattern = (
            r"[A-Za-z_][A-Za-z0-9_]*|\d+|==|!=|<=|>=|->|=>|::|&&|\|\||[{}()\[\];,.*+\-/&|^%!<>:=]"
        )
        result = []
        for match in re.finditer(pattern, text):
            token = match[0]
            value = (
                token.lower()
                if token.lower() in OS.keywords
                else "NUM"
                if token.isdigit()
                else "ID"
                if token.isidentifier()
                else token
            )
            result.append((value, match.start()))
        return result


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(report):
    payload = {k: v for k, v in report.items() if k != "sha256"}
    return sha256(
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def measure(item, data):
    require(sha256(data).hexdigest() == item["sha256"], "原件摘要不一致")
    opts = item["sketch"]
    require(
        1 <= opts["window"] <= 128
        and 1 <= opts["limit"] <= 10000
        and opts["tokenizer"] in ("local", "os"),
        "不支持的指纹配置",
    )
    config = SimpleNamespace(fingerprint_window=opts["window"], max_file_fingerprints=opts["limit"])
    hashes = set()
    fingerprints = set()
    count = 0
    for name, content in sources(item["name"], data):
        count += 1
        hashes.add(sha256(content).hexdigest())
        text = content.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        fingerprints.update(
            file_fingerprints(
                OS if opts["tokenizer"] == "os" else None,
                text,
                config,
                LANGUAGES[Path(name).suffix.lower()],
            )
        )
    require(
        count == item["files"]
        and len(fingerprints) == item["fingerprints"]
        and sorted(fingerprints)[:256] == opts["keys"],
        "文件计数或指纹摘要不一致",
    )
    return hashes, fingerprints


def verify(report, paths, expected, models):
    require(digest(report) == report["sha256"] == expected.lower(), "报告摘要不一致")
    require(len(paths) == len(report["profiles"]) in (2, 3), "请按 A、B、共同上游顺序提供全部原件")
    snapshots = []
    facts = []
    for path, item in zip(paths, report["profiles"], strict=False):
        require(path.stat().st_size <= 8 * 1024 * 1024, "原件过大")
        blob = path.read_bytes()
        facts.append(measure(item, blob))
        snapshots.append((item["name"], blob))
    a, b = facts[0][1], facts[1][1]
    base = facts[2][1] if len(facts) == 3 else set()
    shared = a & b
    remain = shared - base
    union = (a | b) - base
    metrics = {
        "shared": len(shared),
        "excluded": len(shared & base),
        "remaining": len(remain),
        "identical_files": len(facts[0][0] & facts[1][0]),
        "similarity": round(len(remain) / len(union), 6) if a and b and union else None,
    }
    for key, value in metrics.items():
        require(report["metrics"][key] == value, "指标不一致 " + key)
    refactoring = "未启用或分析失败"
    if "version" in report.get("refactoring", {}):
        from correspondence import analyze

        require(analyze(snapshots) == report["refactoring"], "P3 函数对应或覆盖范围不一致")
        refactoring = "通过"
    architecture = "未启用或分析失败"
    if "version" in report.get("architecture", {}):
        from topology import analyze as analyze_graph

        require(analyze_graph(snapshots) == report["architecture"], "P4 组件、依赖或覆盖范围不一致")
        architecture = "通过"
    archaeology = "未启用或分析失败"
    if "version" in report.get("archaeology", {}):
        from archaeology import validate

        validate(report["archaeology"], snapshots, report["profiles"])
        archaeology = "本地画像及历史引用关系通过，未联网验证远程记录"
    professional = "未启用或分析失败"
    if "version" in report.get("professional", {}):
        from logic import analyze as analyze_logic
        from rules import assess

        analysis = analyze_logic(
            snapshots,
            with_ranges="expression" in report["professional"],
            range_version=report["professional"].get("expression", {}).get("version", "ranges-v1"),
        )
        require(
            assess(report, analysis) == report["professional"], "逻辑、表达片段或复核规则不一致"
        )
        professional = "通过"
    semantic = "未复算"
    original = report.get("semantic", {})
    if models and "version" in original:
        from semantic import infer

        actual = infer(snapshots, models, expanded=original["version"] == "code-v2")
        for key in ("version", "model", "revision", "hashes", "coverage"):
            require(actual[key] == original[key], "模型或覆盖范围不一致")
        require(len(actual["pairs"]) == len(original["pairs"]), "候选数量不同")
        for a, b in zip(actual["pairs"], original["pairs"], strict=False):
            require(
                a["left"] == b["left"]
                and a["right"] == b["right"]
                and abs(a["score"] - b["score"]) <= 0.0001,
                "语义位置或分数不一致",
            )
        semantic = "通过" if actual["pairs"] else "无候选，覆盖范围一致"
    return {
        "status": "PASS",
        "report_sha256": expected,
        "originals": len(paths),
        "metrics": metrics,
        "semantic": semantic,
        "refactoring": refactoring,
        "architecture": architecture,
        "archaeology": archaeology,
        "professional": professional,
        "excluded": "未复算基础 AST、旧版图关系、Git 历史及文字结论。摘要校验不能证明签发身份。",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("originals", type=Path, nargs="+")
    parser.add_argument("--expected", required=True)
    parser.add_argument("--models", type=Path)
    args = parser.parse_args()
    try:
        require(args.report.stat().st_size <= 16 * 1024 * 1024, "报告过大")
        result = verify(
            json.loads(args.report.read_text(encoding="utf-8-sig")),
            args.originals,
            args.expected,
            args.models,
        )
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))
