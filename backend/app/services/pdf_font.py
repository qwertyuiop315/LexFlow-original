"""报告里的中文字体：Windows 上把宋体嵌进文件，别的系统用 PDF 阅读器自带的宋体。"""

from __future__ import annotations

import threading
from pathlib import Path

_lock = threading.Lock()


def report_font() -> str:
    """登记字体并返回名字，可以重复调用。"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    with _lock:
        registered = pdfmetrics.getRegisteredFontNames()
        for name in ("LexFlowCJK", "STSong-Light"):
            if name in registered:
                return name
        path = Path("C:/Windows/Fonts/simsun.ttc")
        if path.is_file():
            pdfmetrics.registerFont(TTFont("LexFlowCJK", str(path), subfontIndex=0))
            return "LexFlowCJK"
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        return "STSong-Light"
