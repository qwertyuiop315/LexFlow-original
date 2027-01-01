"""Offline-only LoRA for signed, non-demo, double-reviewed preference pools."""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p17_quality import POLICY
from scripts import p12, p14_feedback


def preflight(args):
    if not (args.batch / "panel.json").is_file():
        raise ValueError("只接收双人复核并完成签批的独立偏好池。")
    audit, rows, cases = p14_feedback.preflight(args)
    if (
        audit.get("synthetic") is not False
        or not audit.get("pool")
        or audit.get("quality", {}).get("policy") != POLICY
        or audit.get("holdouts") != list(p14_feedback.PANEL_HOLDOUTS)
        or not audit.get("train")
        or not audit.get("dev")
    ):
        raise ValueError("请复核真实数据标记、质量策略、留出题库和训练开发集。")
    return audit, rows, cases


def run(args):
    if args.command not in ("audit", "train", "verify"):
        raise ValueError("操作不支持。")
    if args.command == "train" and not args.confirm_offline_training:
        raise ValueError("请先确认离线训练。")
    if args.command != "audit":
        for source in (args.batch, args.corpus, args.p15_corpus, args.model):
            if args.out.resolve().is_relative_to(
                source.resolve()
            ) or source.resolve().is_relative_to(args.out.resolve()):
                raise ValueError("输出目录必须独立于所有输入。")
    return p12.run(args, preflight=preflight)


def main():
    os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    for command in ("audit", "train", "verify"):
        sub = subcommands.add_parser(command)
        for name in ("batch", "corpus", "p15-corpus"):
            sub.add_argument("--" + name, type=Path, required=True)
        if command != "audit":
            sub.add_argument("--model", type=Path, required=True)
            sub.add_argument("--out", type=Path, required=True)
            sub.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
        if command == "train":
            sub.add_argument("--confirm-offline-training", action="store_true", required=True)
            sub.set_defaults(epochs=1, sft_weight=1.0)
    try:
        print(json.dumps(run(parser.parse_args()), ensure_ascii=False, allow_nan=False, indent=2))
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, EOFError) as e:
        parser.error(str(e) if type(e) is ValueError else "请检查签批文件、题库和离线环境。")


if __name__ == "__main__":
    main()
