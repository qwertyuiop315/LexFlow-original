"""Optional offline model subprocess. Never forwards case text to a network service."""

import json
import os
import subprocess
import threading
from pathlib import Path

_LIMIT = threading.BoundedSemaphore(1)


def generate_candidate(question: str, evidence: dict[str, str]) -> str | None:
    model = os.getenv("LEXFLOW_P13_MODEL")
    if not model:
        return None
    python = os.getenv("LEXFLOW_P13_PYTHON", "")
    device = os.getenv("LEXFLOW_P13_DEVICE", "cpu")
    if not (
        Path(python).is_absolute()
        and Path(python).is_file()
        and Path(model).is_absolute()
        and Path(model).is_dir()
        and device in ("cpu", "cuda")
    ):
        raise ValueError("本地问答环境配置无效。")
    answer = run_worker(
        "p13_worker.py", [model, device], {"question": question, "evidence": evidence}
    )
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 1024:
        raise ValueError("本地模型未生成有效回答。")
    return answer.strip()


def run_worker(name, arguments, payload):
    python = os.getenv("LEXFLOW_P13_PYTHON", "")
    if not Path(python).is_absolute() or not Path(python).is_file():
        raise ValueError("请指定本地 Python。")
    if not _LIMIT.acquire(blocking=False):
        raise ValueError("本地模型正忙，请稍后重试。")
    try:
        worker = Path(__file__).resolve().parents[2] / "scripts" / name
        # No case data in argv, logs or temporary files. Do not inherit API or DB settings.
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "SYSTEMROOT",
                "TEMP",
                "TMP",
                "HOME",
                "USERNAME",
                "USERPROFILE",
                "LOCALAPPDATA",
                "APPDATA",
                "CUDA_VISIBLE_DEVICES",
                "WINDIR",
                "LD_LIBRARY_PATH",
            }
        }
        result = subprocess.run(
            [python, "-I", str(worker), *arguments],
            input=json.dumps(payload, ensure_ascii=False).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=120,
            check=True,
        )
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError("本地模型未生成有效回答，请检查材料长度和设备。") from None
    finally:
        _LIMIT.release()
