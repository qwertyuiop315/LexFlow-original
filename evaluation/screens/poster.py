#!/usr/bin/env python3
"""画流程测试和演示用的「假代言」海报，并按国家标准写进 AI 生成标识。

画面取自 GenBuster-Bench 里一段 AI 生成的视频（gb-cogvideox-01.mp4，数据卡写明 MIT 许可），画中人不是真人；
店名和文案是编的。这份数据没有随仓库发布，请根据 frontend/lib/aigc-frontier.json 中的来源自行取得并核对使用许可。
用法：python3 evaluation/screens/poster.py 视频 思源黑体.otf 输出.jpg [截图.jpg]    依赖：pillow、ffmpeg
给了第四个参数，就再画一张「在手机上打开海报以后截的图」：像素还在，标识没有了。
"""

from __future__ import annotations

import io
import json
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

LABEL = {
    "Label": "1",
    "ContentProducer": "示例生成服务",
    "ProduceID": "demo-20261201-0001",
    "ReservedCode1": "",
    "ContentPropagator": "示例视频平台",
    "PropagateID": "v-10086",
    "ReservedCode2": "",
}
# 图片的写法见《网络安全标准实践指南》TC260-PG-20259A：XMP 里 TC260:AIGC 属性放附录 E 规定的字符串。
XMP = """<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/">\
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" xmlns:TC260="http://www.tc260.org.cn/ns/AIGC/1.0/">\
<TC260:AIGC>{label}</TC260:AIGC></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>"""


def screenshot(poster: Image.Image, font: str, output: str) -> None:
    screen = Image.new("RGB", (1080, 2340), "black")
    screen.paste(poster, (0, (screen.height - poster.height) // 2))
    draw = ImageDraw.Draw(screen)
    for text, left in [("20:15", 64), ("5G 76%", 868)]:
        draw.text((left, 46), text, font=ImageFont.truetype(font, 36), fill="#ebebeb")
    draw.rounded_rectangle((380, 2310, 700, 2320), 5, fill="#c8c8c8")
    screen.save(output, quality=92)


def main(video: str, font: str, output: str, captured: str | None = None) -> None:
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-ss", "1", "-i", video, "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"],
        check=True,
        capture_output=True,
    ).stdout
    frame = Image.open(io.BytesIO(raw)).convert("RGB")
    side = min(frame.size)
    frame = frame.crop(((frame.width - side) // 2, 0, (frame.width + side) // 2, side)).resize((1080, 1080), Image.LANCZOS)
    poster = Image.new("RGB", (1080, 1440), "#c8281e")
    poster.paste(frame, (0, 0))
    draw = ImageDraw.Draw(poster)
    for text, size, top, colour in [
        ("我自己家也吃这一款", 84, 1120, "#fff6df"),
        ("高山苹果 五斤装 第二件半价", 52, 1246, "#ffd76a"),
        ("示例鲜果旗舰店", 40, 1342, "#fff6df"),
    ]:
        draw.text((64, top), text, font=ImageFont.truetype(font, size), fill=colour)
    label = json.dumps(LABEL, ensure_ascii=False, separators=(",", ":"))
    poster.save(output, quality=90, xmp=XMP.format(label=label).encode())
    if captured:
        with Image.open(output) as saved:
            screenshot(saved.convert("RGB"), font, captured)


if __name__ == "__main__":
    main(*sys.argv[1:5])
