"""Format checks for temporary media. Names and declared MIME types are not trusted."""

import io
from PIL import Image
from fastapi import HTTPException

MIB = 1024**2
EXTENSIONS = {
    ".mp4": "video",
    ".webm": "video",
    ".mp3": "audio",
    ".wav": "audio",
    ".png": "image",
    ".jpg": "image",
    ".webp": "image",
}


def identify(path, size, image_limit):
    with path.open("rb") as f:
        head = f.read(64)
    if size < 32:
        raise HTTPException(422, "媒体文件为空或不完整")
    if (
        16 <= int.from_bytes(head[:4], "big") <= size
        and head[4:8] == b"ftyp"
        and head[8:12]
        in (
            b"isom",
            b"iso2",
            b"iso4",
            b"iso5",
            b"iso6",
            b"mp41",
            b"mp42",
            b"avc1",
            b"M4V ",
            b"dash",
        )
    ):
        with path.open("rb") as stream:
            pos = 0
            boxes = set()
            for _ in range(4096):
                if pos + 8 > size:
                    break
                stream.seek(pos)
                box = stream.read(16)
                length = int.from_bytes(box[:4], "big") or size - pos
                if length == 1:
                    length = int.from_bytes(box[8:16], "big")
                if length < 8 or pos + length > size:
                    break
                boxes.add(box[4:8])
                pos += length
                if {b"moov", b"mdat"} <= boxes:
                    return ".mp4"
        raise HTTPException(422, "MP4 缺少有效的媒体数据或索引")
    if head.startswith(b"\x1aE\xdf\xa3") and b"webm" in head:
        return ".webm"
    if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
        if int.from_bytes(head[4:8], "little") + 8 > size or b"fmt " not in head:
            raise HTTPException(422, "WAV 头部不完整")
        ext = ".wav"
    elif head.startswith(b"ID3") or (
        len(head) > 2 and head[0] == 255 and head[1] & 0xE6 == 0xE2
    ):
        if head.startswith(b"ID3") and (
            any(x > 127 for x in head[6:10])
            or 10 + sum(x << (7 * i) for i, x in enumerate(reversed(head[6:10])))
            >= size
        ):
            raise HTTPException(422, "ID3 标签不完整或没有音频数据")
        ext = ".mp3"
    else:
        if size > image_limit:
            raise HTTPException(413, "图片超过 16 MiB")
        try:
            with Image.open(
                io.BytesIO(path.read_bytes()), formats=["PNG", "JPEG", "WEBP"]
            ) as image:
                if image.width * image.height > 20000000 or getattr(
                    image, "is_animated", False
                ):
                    raise ValueError
                image.verify()
                return {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}[image.format]
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise HTTPException(
                422, "请提交静态 PNG、JPEG、WebP 图片，MP4、WebM 视频或 MP3、WAV 音频。"
            ) from exc
    if size > 50 * MIB:
        raise HTTPException(413, "音频超过 50 MiB")
    return ext
