"""检查措辞：不吓唬人、不打包票、不带个人信息，说法和产品立场一致。"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from scripts.everyday.json_schema import item_name
from scripts.everyday.pack import Pack

PRIVATE = {
    "手机号": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "座机号": re.compile(r"(?<!\d)0\d{2,3}[- ]\d{7,8}(?!\d)"),
    "身份证号": re.compile(r"(?<!\d)\d{17}[\dXx](?![\dXx])"),
    "银行卡号": re.compile(r"(?<!\d)\d{16,19}(?!\d)"),
    "邮箱": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
}
HOTLINE = re.compile(r"(?<!\d)(?:110|1\d{4}|96\d{3})(?!\d)")
RULES = {
    "不要手写条号，引用 laws 才能核对": re.compile(
        r"第[零一二三四五六七八九十百千0-9]+条(?!视频|评论)"
    ),
    "不要手写网址，引用 channel 才能核对": re.compile(r"https?://|www\.|\.(?:cn|com)\b"),
    "说得太满": re.compile(
        r"(?<!不)(?:一定|肯定|必定|保证)(?:能|会|可以)?(?:赢|胜诉|要回|追回|拿回)|[包稳]赢|必胜"
        r"|百分之百|准确率|真假概率|确定是(?:假|真|AI)|经鉴定|铁证|替代律师"
    ),
    "是没解释的行话": re.compile(
        r"请求权|举证责任|诉讼时效|时效中断|抗辩|标的|给付|债权人|债务人|质证|连带责任|格式条款"
        r"|主体资格|诉求|合意|一审终审|裁定|判令|不可抗力|管辖|赋能|闭环|深度合成|元数据"
    ),
    "是旧方向的内容": re.compile(r"押金|欠条|借条|预付卡|劳动仲裁|房东|年卡|拖欠|发工资"),
    "破折号太多，拆成短句": re.compile(r"——"),
    "不知道对方的性别，写「对方」": re.compile(r"(?<!其)[他她](?!人|的人)"),
}
CURLY = re.compile(r"[“”‘’]")
# 和手机端发出前的检查一致：模板自己不能写出会被拦下的话。
DRAFT_RULES = {
    "像在威胁或者骂人": re.compile(
        r"弄死|打断|砍(?:了|死|你)|找人(?:收拾|弄|堵|打)|(?:上门|去你家)[^，。]{0,4}(?:闹|堵)|等着瞧"
        r"|不得好死|(?:不给|不退|不还|不赔|否则|不然)[^。！？\n]{0,16}"
        r"(?:曝光|网上|朋友圈|抖音|微博|告诉你(?:家人|单位|老板|同事))"
        r"|人肉|骗子|傻[逼子瓜]|垃圾|不要脸|畜生|王八|去死|滚"
    ),
    "把手机初查说成了鉴定": re.compile(
        r"经(?:过)?(?:专业|权威|司法)?鉴定|鉴定(?:结论|意见|报告)|百分之?百(?:是|确定)|铁证"
    ),
    "把线索说成了定论": re.compile(
        r"(?<!疑似|可能|怀疑)(?:就|确实|明显|肯定|确定|必定|显然|绝对)(?:是|系|为)"
        r"[^。，,\n]{0,8}(?:AI|人工智能|合成|伪造|造假|假的)"
    ),
}
# 这些字段是网址和指纹，不是写给人看的话。
NOT_PROSE = {"url", "source_url", "snapshot", "sha256", "id"}


def texts(value: Any, path: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for name, item in value.items():
            if name not in NOT_PROSE:
                yield from texts(item, f"{path}/{name}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from texts(item, f"{path}/{item_name(item, index)}")


def check_wording(pack: Pack) -> list[str]:
    found = []
    everything = {
        "sources": pack.sources,
        "laws": pack.laws,
        "channels": pack.channels,
        "cases": pack.cases,
    }
    everything |= {book["id"]: book for book in pack.playbooks}
    for name, content in everything.items():
        for path, text in texts(content, name):
            found += [f"{path}：像是{kind}" for kind, rule in PRIVATE.items() if rule.search(text)]
    hotlines = {channel["phone"] for channel in pack.channels["channels"]}
    for book in pack.playbooks:
        for path, text in texts(book, book["id"]):
            unknown = set(HOTLINE.findall(text)) - hotlines
            found += [f"{path}：渠道里没有 {number} 这个电话" for number in sorted(unknown)]
            for reason, rule in RULES.items():
                if match := rule.search(text):
                    found.append(f"{path}：「{match.group()}」{reason}")
            # 写给别人的稿子用通行的“”，界面上的话用「」。
            if "/tones/" not in path and CURLY.search(text):
                found.append(f"{path}：界面上的引号写「」")
        for draft in book["drafts"]:
            for tone, text in draft["tones"].items():
                for reason, rule in DRAFT_RULES.items():
                    if match := rule.search(text):
                        where = f"{book['id']}/{draft['id']}/{tone}"
                        found.append(f"{where}：「{match.group()}」{reason}")
    return found
