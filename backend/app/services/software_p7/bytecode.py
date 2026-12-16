"""Decompile single JVM classes to ephemeral review text."""

from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from . import attach

JAR = Path(__file__).resolve().parents[4] / ".local-tools/software-binary/cfr-0.152.jar"
DIGEST = "f686e8f3ded377d7bc87d216a90e9e9512df4156e75b06c655a16648ae8765b2"


def decompile(data):
    if len(data) > 524288 or len(data) < 10 or data[:4] != bytes.fromhex("cafebabe"):
        raise ValueError("请提供不超过 512 KiB 的单个 Java class 文件。")
    java = shutil.which("java")
    if not java or not JAR.is_file() or sha256(JAR.read_bytes()).hexdigest() != DIGEST:
        raise RuntimeError("请检查 Java 运行环境和 CFR 0.152 文件校验值。")
    environment = {
        key: os.environ[key]
        for key in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP")
        if key in os.environ
    }
    with TemporaryDirectory() as directory:
        path = Path(directory) / "Input.class"
        path.write_bytes(data)
        with subprocess.Popen(
            [
                java,
                "-Xmx192m",
                "-Dfile.encoding=UTF-8",
                "-jar",
                str(JAR),
                str(path),
                "--silent",
                "true",
                "--comments",
                "false",
                "--showversion",
                "false",
            ],
            cwd=directory,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            from threading import Timer

            timer = Timer(15, process.kill)
            timer.start()
            try:
                output = process.stdout.read(524289)
                if len(output) > 524288:
                    process.kill()
                    raise ValueError("反编译输出超过 512 KiB。")
                if (
                    process.wait()
                    or not output.strip()
                    or b"Could not decompile" in output
                ):
                    raise ValueError("反编译失败或超时，请核对 class 格式和依赖。")
            finally:
                timer.cancel()
    return output


def compare(items):
    snapshots = []
    profiles = []
    for role, (name, data) in zip(("A", "B"), items):
        source = decompile(data)
        snapshots.append((role + ".java", source))
        profiles.append(
            dict(
                name=name,
                sha256=sha256(data).hexdigest(),
                derived=sha256(source).hexdigest(),
            )
        )
    report = dict(profiles=profiles, metrics={"remaining": 0})
    attach(report, snapshots)
    analysis = report["professional"]
    if "error" in analysis or any(side["skipped"] for side in analysis["sides"]):
        raise ValueError("反编译结果无法完成 Java 语法解析，请核对解析器。")
    return dict(
        engine="CFR 0.152",
        engine_sha256=DIGEST,
        classes=profiles,
        matched=analysis["matched"],
        pairs=analysis["pairs"],
        expression=analysis["expression"],
        limit="位置指向反编译文本。编译器生成结构和符号缺失会影响匹配，需核验原始版本。",
    ), snapshots
