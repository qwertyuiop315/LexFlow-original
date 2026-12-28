"""Pin, verify and export a candidate classifier. Does not activate the model."""

import argparse
import hashlib
import json
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / "backend/models/aigc/siglip"
REPO = "Ateeqq/ai-vs-human-image-detector"
REVISION = "60e82406916921b823616bee33397baab38af3f0"
WEIGHT_SHA = "ab0b8cad7462a047ff4e2888cb4f11b1abe568d73ce07a2649a3f1541f73675f"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--community", action="store_true")
    args = parser.parse_args()
    dest, repo, revision, weight_sha, license_name = DEST, REPO, REVISION, WEIGHT_SHA, "Apache-2.0"
    if args.community:
        dest = ROOT / "backend/models/aigc/community"
        repo = "buildborderless/CommunityForensics-DeepfakeDet-ViT"
        revision = "ac6ee457bea904a373065754107451793b56db00"
        weight_sha = "275ba982236ddd6afddf7131f8133e89f537574b964cf8fa5825b4956d741692"
        license_name = "MIT"
    dest.mkdir(parents=True, exist_ok=True)
    names = ["config.json", "preprocessor_config.json", "README.md", "model.safetensors"]
    if args.community:
        names.append("LICENSE")
    for name in names:
        target = dest / name
        if not target.exists():
            response = requests.get(
                f"https://huggingface.co/{repo}/resolve/{revision}/{name}", stream=True, timeout=120
            )
            response.raise_for_status()
            temporary = target.with_suffix(target.suffix + ".pending")
            with temporary.open("wb") as stream:
                for chunk in response.iter_content(1024 * 1024):
                    stream.write(chunk)
            temporary.replace(target)
        print(f"Downloaded {name}: {target.stat().st_size}", flush=True)
    if hashlib.sha256((dest / "model.safetensors").read_bytes()).hexdigest() != weight_sha:
        raise RuntimeError("Upstream safetensors integrity mismatch")
    import numpy as np
    import onnxruntime as ort
    import torch
    from PIL import Image
    from transformers import AutoImageProcessor, AutoModelForImageClassification

    from app.services.aigc_preprocessing import prepare_pixels

    torch.set_num_threads(2)
    model = AutoModelForImageClassification.from_pretrained(
        str(dest), local_files_only=True, trust_remote_code=False, attn_implementation="eager"
    ).eval()
    processor = AutoImageProcessor.from_pretrained(str(dest), local_files_only=True, use_fast=False)
    pixels = np.random.default_rng(104).integers(0, 256, (310, 480, 3), dtype=np.uint8)
    image = Image.fromarray(pixels)
    inputs = processor(images=image, return_tensors="pt")["pixel_values"]
    manual = prepare_pixels(image, json.loads((dest / "preprocessor_config.json").read_text()))
    np.testing.assert_allclose(inputs.numpy(), manual, atol=1e-6, rtol=0)

    # Register parameters on the wrapper so export treats them as model weights.
    class ExportModel(torch.nn.Module):
        def __init__(self, classifier):
            super().__init__()
            self.classifier = classifier

        def forward(self, pixel_values):
            return self.classifier(pixel_values=pixel_values).logits

    exported = dest / "model.onnx"
    if not exported.exists():
        torch.onnx.export(
            ExportModel(model).eval(),
            inputs,
            str(exported),
            input_names=["pixel_values"],
            output_names=["logits"],
            opset_version=17,
            dynamo=False,
        )
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        str(exported), sess_options=options, providers=["CPUExecutionProvider"]
    )
    with torch.inference_mode():
        native = model(pixel_values=inputs).logits.numpy()
    converted = session.run(None, {"pixel_values": manual})[0]
    np.testing.assert_allclose(native, converted, atol=3e-4, rtol=3e-4)
    report = {
        "source": repo,
        "revision": revision,
        "license": license_name,
        "upstream_sha256": weight_sha,
        "onnx_sha256": hashlib.sha256(exported.read_bytes()).hexdigest(),
        "onnx_bytes": exported.stat().st_size,
        "max_logit_error": float(np.abs(native - converted).max()),
        "preprocessing_max_error": float(np.abs(inputs.numpy() - manual).max()),
        "export": {"torch": torch.__version__, "opset": 17, "precision": "float32"},
        "local_post_training": False,
        "score_calibrated": False,
    }
    (dest / "export.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
