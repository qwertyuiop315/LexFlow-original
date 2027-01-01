"""Offline Chinese evidence QA, controlled preference training and paired replay."""

import argparse
import gc
import json
import os
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from app.services.dpo_data import _check_text
from app.services.p12_governance import digest, read_json, validate_dataset
from scripts import p12_train
from scripts.offline_dpo import base_digest, write_json

DEMO_DIGEST = "8832bd0d3dc851ae8e611a87669c199fba67eeef354a43822009bbe3708692f0"


def demo_data():
    data = read_json(ROOT / "p12_demo.json")
    if digest(data) != DEMO_DIGEST:
        raise ValueError("内置演练样本已改变。")
    return data


def prompt_for(case):
    evidence = case["evidence"]
    question = case["question"]
    if not isinstance(evidence, dict) or not 1 <= len(evidence) <= 32:
        raise ValueError("请提供 1 至 32 条材料。")
    for key in evidence:
        if not re.fullmatch(r"E[1-9][0-9]?", key):
            raise ValueError("材料代号须为 E1 至 E99。")
    for text in [question, *evidence.values()]:
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text.splitlines()) != 1
            or re.search(r"\[E\d+\]", text)
        ):
            raise ValueError("材料和问题须为单行，不能内嵌材料标签。")
    return "\n".join(["材料", *(f"[{k}] {v}" for k, v in evidence.items()), "问题", question])


def draft(case, answer):
    """Suppress malformed or untraceable drafts. This cannot certify entailment."""
    if answer.rstrip("。") == "材料不足":
        return {"status": "abstained", "answer": "材料不足"}
    match = re.fullmatch(r"([^\[\]\n]+?)\s*((?:\[E\d+\])+)[。.]?", answer)
    if match:
        body = match[1]
        refs = re.findall(r"E\d+", match[2])
        if len(refs) == len(set(refs)) and set(refs) <= case["evidence"].keys():
            excerpts = {k: case["evidence"][k] for k in refs}

            def numbers(text):
                from scripts.p12_eval import NUMBER

                return set(NUMBER.findall(text))

            if (
                re.search("[一-鿿]", body)
                and not re.search(r"材料不足|《|第[零一二三四五六七八九十百千万\d]+条", body)
                and numbers(body) <= numbers(" ".join(excerpts.values()))
            ):
                return {"status": "review_required", "answer": answer, "cited_material": excerpts}
    return {"status": "withheld", "answer": "材料不足"}


def review_draft(case, answer):
    """Interactive use is extractive. Never turn an unverified rewrite into a quote."""
    result = draft(case, answer)
    if result["status"] != "review_required":
        return result
    body = answer.split("[")[0].strip().rstrip("。")
    excerpts = result["cited_material"]
    if len(excerpts) == 1:
        source = next(iter(excerpts.values()))
        # An exact span alone is insufficient, e.g. a claim amount versus an actual payment.
        anchors = re.findall(
            r"实际|已付|实付|到账|缴纳|净利润|刑期|成交|销量|履行完毕|违约金|利息|本金",
            case["question"],
        )
        if len(body) >= 2 and body in source and all(term in source for term in anchors):
            start = source.index(body)
            result["span"] = {"start": start, "end": start + len(body), "text": body}
            return result
    return {"status": "withheld", "answer": "材料不足"}


def compare(before, after, synthetic):
    def outcomes(report):
        return {r["id"]: r["passed"] for r in report["rows"]}

    a, b = outcomes(before), outcomes(after)
    if (
        not a
        or a.keys() != b.keys()
        or len(a) != len(before["rows"])
        or len(b) != len(after["rows"])
    ):
        raise ValueError("评测题号不一致。")
    lost = [key for key in a if a[key] and not b[key]]
    gained = [key for key in a if not a[key] and b[key]]
    reasons = []
    if synthetic:
        reasons.append("synthetic")
    if lost:
        reasons.append("regression")
    if not gained:
        reasons.append("no_gain")
    if not all(b.values()):
        reasons.append("unresolved_errors")
    return {
        "status": "blocked" if reasons else "manual_review_only",
        "reasons": reasons,
        "lost": lost,
        "gained": gained,
    }


def all_cases():
    from scripts.p12_eval import load_cases

    cases = load_cases() + read_json(ROOT / "p12_blind.json")
    if digest(cases) != "f15f49134704345389035448603096bbae4a02f6fcd275f05d2ccdbcef96b907":
        raise ValueError("组合题集已改变。")
    return cases


def audit(args):
    cases = all_cases()
    if args.demo:
        if args.registry:
            raise ValueError("演练不接受外部授权。")
        data = demo_data()
        registry = {}
    else:
        if not args.registry:
            raise ValueError("外部样本必须提供独立授权清单。")
        data = read_json(args.data)
        registry = read_json(args.registry)
    record = validate_dataset(data, registry, cases)
    if data["synthetic"] != args.demo:
        raise ValueError("仅内置样本可使用演练模式。")
    for row in data["rows"]:
        p12_train.validate_prompt_pair(row)
    for case in cases:
        prompt_for(case)
    return record, data["rows"], cases


def load_base(folder, device):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    options = {"local_files_only": True, "trust_remote_code": False}
    tokenizer = AutoTokenizer.from_pretrained(folder, **options)
    model = AutoModelForCausalLM.from_pretrained(
        folder, use_safetensors=True, torch_dtype=torch.float32, **options
    )
    return model.requires_grad_(False).eval().to(device), tokenizer


def generate(model, tokenizer, case, guided=True):
    import torch
    from transformers import GenerationConfig

    examples = demo_data()["rows"][:3] if guided else ()
    ids = p12_train.encode_prompt(tokenizer, prompt_for(case), examples)
    if len(ids) + 96 > min(4096, model.config.max_position_embeddings, tokenizer.model_max_length):
        raise ValueError("材料超长，请缩短材料。")
    inputs = torch.tensor([ids], device=model.device)
    config = GenerationConfig(
        do_sample=False,
        max_new_tokens=96,
        eos_token_id=tokenizer.eos_token_id,
        pad_token_id=tokenizer.eos_token_id,
    )
    with torch.inference_mode():
        generated = model.generate(
            inputs, attention_mask=torch.ones_like(inputs), generation_config=config
        )
    return tokenizer.decode(generated[0, len(ids) :], skip_special_tokens=True).strip()


def evaluate(model, tokenizer, cases, show, guided=True):
    from scripts.p12_eval import load_cases, questions, score

    answers = {case["id"]: generate(model, tokenizer, case, guided) for case in questions(cases)}
    safe = {c["id"]: draft(c, answers[c["id"]]) for c in cases}
    result = score(cases, answers)
    cut = len(load_cases())
    result["cohorts"] = {
        key: score(group, {c["id"]: answers[c["id"]] for c in group})
        for key, group in [("initial", cases[:cut]), ("holdout", cases[cut:])]
    }
    result["answers_sha256"] = digest(answers)
    result["withheld"] = sum(d["status"] == "withheld" for d in safe.values())
    if show:
        result["answers"] = answers
    return result


def check_binding(folder, record, model_hash):
    report = read_json(folder / "report.json")
    if (
        report["audit"] != record
        or report["model_sha256"] != model_hash
        or report["adapter_sha256"] != base_digest(folder / "adapter")
    ):
        raise ValueError("样本、审批、题集、基座或适配器发生变化。")
    return report


def run(args, *, preflight=audit):
    if args.command == "ask":
        case = read_json(args.input)
        if not isinstance(case, dict) or set(case) != {"question", "evidence"}:
            raise ValueError("只接受 question 和 evidence。")
        prompt_for(case)
        for text in [case["question"], *case["evidence"].values()]:
            _check_text(text)
        return review_draft(case, generate(*load_base(args.model, args.device), case))
    record, rows, cases = preflight(args)
    if args.command == "audit":
        return record
    if args.command == "train" and (
        args.out.exists() or args.out.resolve().is_relative_to(args.model.resolve())
    ):
        raise ValueError("请在基座之外指定不存在的输出目录。")
    import torch
    import transformers

    torch.manual_seed(12)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(4)
    fingerprint = base_digest(args.model)
    if args.command == "verify":
        old = check_binding(args.out, record, fingerprint)
    with TemporaryDirectory(dir=args.out.parent) as temp:
        stage = Path(temp) / "run"
        model, tokenizer = load_base(args.model, args.device)
        if args.command == "train":
            adapter = stage / "adapter"

            def recheck():
                if preflight(args)[0] != record:
                    raise ValueError("训练前或轮次间授权发生变化。")

            stats = p12_train.train(
                model, tokenizer, rows, adapter, args.epochs, args.sft_weight, recheck=recheck
            )
            del model
            gc.collect()
            model, tokenizer = load_base(args.model, args.device)
        else:
            adapter = args.out / "adapter"
        direct = evaluate(model, tokenizer, cases, args.demo, guided=False)
        before = evaluate(model, tokenizer, cases, args.demo)
        if preflight(args)[0] != record:
            raise ValueError("适配器加载前授权发生变化。")
        p12_train.load_adapter(model, adapter)
        after = evaluate(model, tokenizer, cases, args.demo)
        paired = {
            "direct": direct,
            "base": before,
            "candidate": after,
            "review": compare(before, after, args.demo),
        }
        if base_digest(args.model) != fingerprint or preflight(args)[0] != record:
            raise ValueError("运行中输入或授权发生变化。")
        if args.command == "verify":
            if check_binding(args.out, record, fingerprint) != old or old["evaluation"] != paired:
                raise ValueError("独立生成复算不一致。")
            return {"verified": True, "review": paired["review"]}
        report = {
            "audit": record,
            "model_sha256": fingerprint,
            "adapter_sha256": base_digest(adapter),
            "runtime": {
                "torch": str(torch.__version__),
                "transformers": transformers.__version__,
                "device": args.device,
                "seed": 12,
            },
            "training": stats,
            "evaluation": paired,
        }
        write_json(stage / "report.json", report)
        stage.rename(args.out)
        return {"training": stats, "review": paired["review"]}


def main():
    os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command in ["audit", "train", "verify", "ask"]:
        sub = subs.add_parser(command)
        if command != "audit":
            sub.add_argument("--model", type=Path, required=True)
            sub.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
        if command == "ask":
            sub.add_argument("--input", type=Path, required=True)
            continue
        source = sub.add_mutually_exclusive_group(required=True)
        source.add_argument("--demo", action="store_true")
        source.add_argument("--data", type=Path)
        sub.add_argument("--registry", type=Path)
        if command != "audit":
            sub.add_argument("--out", type=Path, required=True)
        if command == "train":
            sub.add_argument("--epochs", type=int, default=2)
            sub.add_argument("--sft-weight", type=float, default=1.0)
            sub.add_argument("--confirm-offline-training", action="store_true", required=True)
    try:
        result = run(parser.parse_args())
    except (ValueError, OSError, KeyError, TypeError, RuntimeError) as error:
        parser.error(str(error) if type(error) is ValueError else "输入文件、运行环境或模型无效。")
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
