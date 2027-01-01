"""Review already generated drafts. The classifier only sees a single matched quote."""

import re

from app.services.p13_evidence import verify
from app.services.p14_inference import typed_span
from scripts import p13_eval


def review(rows, predict):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError("需要 1 到 1000 条记录。")
    out = {}
    batch = []
    pending = []
    for r in rows:
        if not isinstance(r, dict) or set(r) != {"id", "question", "answer", "evidence"}:
            raise ValueError("只接受无标签输入。")
        uid, q, a, ev = (r[k] for k in ("id", "question", "answer", "evidence"))
        if (
            not all(isinstance(v, str) and v.strip() for v in (uid, q, a))
            or uid in out
            or not isinstance(ev, dict)
            or not ev
            or any(
                not re.fullmatch(r"E[1-9]\d{0,3}", k) or not isinstance(v, str) or not v.strip()
                for k, v in ev.items()
            )
        ):
            raise ValueError("记录格式或编号错误。")
        decision = verify(q, ev, a)
        out[uid] = {
            "baseline": decision["answer"],
            "answer": decision["answer"],
            "route": "rules" if decision["spans"] else "held",
            "spans": decision["spans"],
        }
        span = decision["spans"][0] if decision["spans"] else typed_span(q, ev, a)
        if span:
            batch.append((q, a.split("[")[0].strip(), span["text"]))
            pending.append((uid, a, span))
    for (uid, a, span), score in zip(pending, predict(batch), strict=True):
        result = out[uid]
        result["nli"] = score
        if score["eligible"] and result["route"] == "held":
            result.update(answer=a.strip(), route="additional_review", spans=[span])
        result["selective_answer"] = a.strip() if score["eligible"] else "材料不足"
    return out


def replay(data, predict):
    cases = p13_eval.load_cases()
    groups = {}
    for name, answers in data["answers"].items():
        rows = [dict(r, answer=answers[r["id"]]) for r in p13_eval.questions(cases)]
        decisions = review(rows, predict)
        groups[name] = {"decisions": decisions, "raw": p13_eval.score(cases, answers)}
        for field in ("baseline", "answer", "selective_answer"):
            groups[name][field] = p13_eval.score(
                cases, {k: r.get(field, "材料不足") for k, r in decisions.items()}
            )
    return groups
