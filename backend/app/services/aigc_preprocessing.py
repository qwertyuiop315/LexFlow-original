"""Image transforms and logit interpretation shared by serving and evaluation."""

import numpy as np
from PIL import Image


def prepare_pixels(image, config):
    image = image.convert("RGB")
    size = config["size"]
    resample = Image.Resampling(config.get("resample", 2))
    if "shortest_edge" in size:
        scale = size["shortest_edge"] / min(image.size)
        image = image.resize((int(image.width * scale), int(image.height * scale)), resample)
    else:
        image = image.resize((size["width"], size["height"]), resample)
    if config.get("do_center_crop"):
        crop = config["crop_size"]
        width, height = (crop, crop) if isinstance(crop, int) else (crop["width"], crop["height"])
        left, top = (image.width - width) // 2, (image.height - height) // 2
        image = image.crop((left, top, left + width, top + height))
    pixels = np.asarray(image, dtype=np.float32) / 255.0
    pixels = (pixels - np.asarray(config["image_mean"], dtype=np.float32)) / np.asarray(
        config["image_std"], dtype=np.float32
    )
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])


def synthetic_score(logits, output_kind="softmax", fake_index=0):
    if not np.isfinite(logits).all():
        raise ValueError("Non-finite logits")
    if output_kind == "sigmoid" and logits.shape == (1,):
        value = float(logits[0])
        return float(
            1 / (1 + np.exp(-value)) if value >= 0 else np.exp(value) / (1 + np.exp(value))
        )
    if output_kind == "softmax" and logits.shape == (2,):
        probability = np.exp(logits - logits.max())
        return float(probability[fake_index] / probability.sum())
    raise ValueError("Unexpected output shape")
