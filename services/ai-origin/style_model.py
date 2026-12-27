"""Small experimental linear classifiers. Runtime has no ML framework dependency."""

import re
import json
import math
import zlib
import hashlib
from collections import Counter
from pathlib import Path
from functools import lru_cache

ROOT = Path(__file__).resolve().parent
DIM = 8192
KEYWORDS = set(
    "if else elif for while then return def class from import as with raise except try break continue switch case in int char float double void struct const static include define null None True False print len range self and or not is".split()
)
TOKEN = re.compile(r"[A-Za-z_]\w*|\d+|[^\w\s]|\n|[ \t]+")


def features(text, lang):
    if lang == "cn":
        seq = list(re.sub(r"\s+", " ", text.strip()))
    else:
        seq = []
        for t in TOKEN.findall(text):
            if t in KEYWORDS:
                pass
            elif t[0].isalpha() or t[0] == "_":
                t = "ID" + (
                    "snake"
                    if "_" in t
                    else "upper"
                    if t.isupper()
                    else "camel"
                    if not t.islower()
                    else "lower"
                )
            elif t.isdigit():
                t = "NUM"
            elif t[0] == " ":
                t = "SPACE" if len(t) == 1 else "INDENT"
            seq.append(t)
    counts = Counter(
        zlib.crc32("\0".join(seq[i : i + n]).encode()) % DIM
        for n in ([1, 2] if lang == "cn" else [2, 3, 4])
        for i in range(len(seq) - n + 1)
    )
    raw = {i: 1 + math.log(v) for i, v in counts.items()}
    norm = math.sqrt(sum(v * v for v in raw.values())) or 1
    return {i: v / norm for i, v in raw.items()}


def eligible(text, lang):
    if lang == "cn":
        return len(re.findall("[一-鿿]", text)) >= 80
    return len(text.strip()) >= 180 and len(text.splitlines()) >= 6


def score(text, lang, model):
    if not eligible(text, lang):
        return None
    logit = model["bias"] + sum(
        model["coef"][i] * v for i, v in features(text, lang).items()
    )
    return round(1 / (1 + math.exp(-logit)), 6)


@lru_cache(maxsize=3)
def load(lang):
    path = ROOT / "models" / f"{lang}.json"
    if not path.exists():
        return None
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if (
        sha
        != json.loads((ROOT / "models" / "evaluation.json").read_text(encoding="utf8"))[
            lang
        ]["sha256"]
    ):
        return None
    return json.loads(data), sha
