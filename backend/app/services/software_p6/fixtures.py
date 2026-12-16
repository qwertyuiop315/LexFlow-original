"""Fixed synthetic fixtures. All source strings are parser inputs only."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    id: str
    language: str
    family: str
    positive: bool
    inputs: tuple
    target: str = "singles"


# The same expression families are intentionally repeated across grammars.
TEMPLATES = {
    "py": "def NAME(x):\n    return EXPR\n",
    "c": "int NAME(int x) { return EXPR; }",
    "cpp": "long NAME(long x) { return EXPR; }",
    "rs": "fn NAME(x: i32) -> i32 { return EXPR; }",
    "go": "package demo\nfunc NAME(x int) int { return EXPR }\n",
    "js": "function NAME(x) { return EXPR; }",
    "ts": "function NAME(x:number):number { return EXPR; }",
    "java": "class Demo { static int NAME(int x) { return EXPR; } }",
    "cs": "class Demo { static int NAME(int x) { return EXPR; } }",
}
LANG = {
    "py": "Python",
    "c": "C",
    "cpp": "C++",
    "rs": "Rust",
    "go": "Go",
    "js": "JavaScript",
    "ts": "TypeScript",
    "java": "Java",
    "cs": "C#",
}


def snippet(ext, expr, name="invoice"):
    return TEMPLATES[ext].replace("NAME", name).replace("EXPR", expr).encode()


def cases():
    for ext, language in LANG.items():
        source = snippet(ext, "(x * 17 + 9) * 3 - x * 2")
        variants = [
            ("原样复制", True, source),
            (
                "改名与迁移",
                True,
                source.replace(b"invoice", b"amount").replace(b"x", b"input"),
            ),
            ("格式变化", True, source.replace(b" * ", b"*").replace(b" + ", b"+")),
            ("局部改写", True, source.replace(b"9", b"11")),
            ("同需求独立实现", False, snippet(ext, "49 * x + 27")),
            ("相同接口不同逻辑", False, snippet(ext, "(x % 31) * (x % 17) - 5")),
            ("相同模板不同常量", False, snippet(ext, "(x * 7 + 5) * 8 - x * 6")),
            ("共同上游", False, source),
        ]
        for n, (family, label, right) in enumerate(variants):
            inputs = ((f"original.{ext}", source), (f"moved.{ext}", right))
            if family == "共同上游":
                inputs += ((f"library.{ext}", source),)
            yield Case(f"{ext}-{n}", language, family, label, inputs)
        long = snippet(
            ext, "((x * 17 + 9) * 3 - x * 2 + (x % 13) * 41) / 7 + (x % 5) * 31"
        )
        yield Case(
            ext + "-long",
            language,
            "长表达式改写",
            True,
            ((f"a.{ext}", long), (f"b.{ext}", long.replace(b"41", b"47"))),
        )
    framework = b'from fastapi import FastAPI\napp=FastAPI()\n@app.get("/cost")\n'
    yield Case(
        "framework",
        "Python",
        "同框架同需求",
        False,
        (
            ("a.py", framework + b"def cost(x:int): return x*2+5"),
            ("b.py", framework + b"def cost(x:int): return sum([x,x,5])"),
        ),
    )
    yield Case(
        "template",
        "Python",
        "公共模板未提供上游",
        False,
        (
            ("a.py", b'def read(data): return data.get("id", None)\n'),
            ("b.py", b'def lookup(record): return record.get("id", None)\n'),
        ),
    )
    joined = b"def main(x):\n    cost = x * 17 + 3\n    tax = x * 24 - 9\n    return cost + tax\n"
    parts = b"def first(y):\n    cost = y * 17 + 3\n    return cost\ndef second(y):\n    tax = y * 24 - 9\n    return tax\n"
    for kind, target, a, b in [
        ("函数拆分", "splits", joined, parts),
        ("函数合并", "merges", parts, joined),
    ]:
        yield Case(target, "Python", kind, True, (("a.py", a), ("b.py", b)), target)
    yield Case(
        "broken",
        "Python",
        "语法损坏",
        False,
        (("a.py", joined), ("b.py", b"def broken(")),
    )


def retrieval():
    return [
        (
            "source.py",
            b"def sum_squares(values):\n    return sum(x*x for x in values)\n\ndef count_negative(values):\n    return sum(1 for x in values if x<0)\n\ndef reverse_text(text):\n    return text[::-1]\n",
        ),
        (
            "target.ts",
            b'function flip(s:string){return s.split("").reverse().join("");}\nfunction power(a:number[]){return a.reduce((s,x)=>s+x*x,0);}\nfunction belowZero(a:number[]){return a.filter(x=>x<0).length;}\n',
        ),
    ]
