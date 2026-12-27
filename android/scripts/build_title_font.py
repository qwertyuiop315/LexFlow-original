"""生成标题字体：从思源宋体（Noto Serif SC，700 字重）里取常用字，打进安装包。

很多手机的系统字体里没有中文衬线字，标题会变成黑体，和电脑端对不上，所以自带一份。
字体来自前端依赖 @fontsource/noto-serif-sc，按字分成一百来片，这里挑出需要的字再合成一个文件。
生僻字不在里面，系统会自动用自己的字体补上。

用法（先在 frontend 目录装好依赖）：
    uv run --with fonttools --with brotli python android/scripts/build_title_font.py
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from fontTools import merge, subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "frontend/node_modules/@fontsource/noto-serif-sc"
FONT = ROOT / "android/app/src/main/res/font/title.ttf"
LICENSE = ROOT / "android/app/src/main/assets/licenses/noto-serif-sc.txt"

PUNCTUATION = "，。、；：？！…—·～「」『』【】（）《》“”‘’％＋－×÷→"


def wanted() -> set[int]:
    """GB2312 里的全部汉字，加上字母、数字和标点。"""
    hanzi = bytes(range(0xB0, 0xF8))
    codes = {
        ord(char)
        for high in hanzi
        for low in range(0xA1, 0xFF)
        for char in bytes([high, low]).decode("gb2312", errors="ignore")
    }
    return codes | set(range(0x20, 0x7F)) | {ord(char) for char in PUNCTUATION}


def main() -> None:
    left = wanted()
    options = subset.Options(layout_features=[], hinting=False, notdef_outline=True, name_IDs=["*"])
    options.drop_tables += ["GSUB", "GPOS", "GDEF", "BASE", "vhea", "vmtx", "VORG", "STAT", "DSIG"]
    with tempfile.TemporaryDirectory() as folder:
        parts = []
        for path in sorted(SOURCE.glob("files/*-700-normal.woff2")):
            font = TTFont(path)
            chosen = left & font.getBestCmap().keys()
            if not chosen:
                continue
            left -= chosen
            picker = subset.Subsetter(options)
            picker.populate(unicodes=chosen)
            picker.subset(font)
            font.flavor = None
            parts.append(str(Path(folder) / f"{len(parts):03d}.ttf"))
            font.save(parts[-1])
        FONT.parent.mkdir(parents=True, exist_ok=True)
        merge.Merger().merge(parts).save(FONT)
    LICENSE.parent.mkdir(parents=True, exist_ok=True)
    LICENSE.write_bytes((SOURCE / "LICENSE").read_bytes())
    print(f"{FONT.relative_to(ROOT)}：{FONT.stat().st_size / 1024 / 1024:.1f} MB")
    print(f"来源里没有、交给系统字体的 {len(left)} 个字：{''.join(map(chr, sorted(left)))}")


if __name__ == "__main__":
    main()
