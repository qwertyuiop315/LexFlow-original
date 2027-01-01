"""Reconstruct inert DOCX parts and put the edited text back into its runs.

Only newly generated relationships and allowlisted XML enter the layout.
Discard the original package, field results, image metadata and document text.
"""

import base64
import io
import posixpath
import re
import zipfile
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field

from docx.oxml.ns import qn
from fastapi import HTTPException
from lxml import etree as xml

NS = {p: xml.QName(qn(p + ":x")).namespace for p in ("w", "r", "a", "wp", "pic")}
W, R = NS["w"], NS["r"]
DRAW = {NS[p] for p in ("a", "wp", "pic")}
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml."
MAIN = "word/document.xml"


def reject(reason):
    raise HTTPException(422, reason)


def parse(raw):
    root = xml.fromstring(
        raw,
        xml.XMLParser(
            no_network=True,
            resolve_entities=False,
            load_dtd=False,
            remove_comments=True,
            remove_pis=True,
        ),
    )
    if root.getroottree().docinfo.doctype:
        reject("Word 模板不支持外部定义。")
    return root


def dump(root):
    return xml.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def zip_bytes(parts):
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, data in parts.items():
            archive.writestr(zipfile.ZipInfo(path), data, compress_type=zipfile.ZIP_DEFLATED)
    return target.getvalue()


def inspect_archive(archive):
    files = archive.infolist()
    if (
        len(files) > 250
        or sum(i.file_size for i in files) > 15_000_000
        or len({f.filename.casefold() for f in files}) != len(files)
    ):
        reject("模板解压后超过 15 MB、文件过多或存在重复路径。")
    for info in files:
        path = info.filename.lower()
        if (
            ".." in path.split("/")
            or "\\" in path
            or path.startswith(("/", "word/embeddings/", "word/activex/"))
            or info.flag_bits & 1
            or path.endswith((".bin", ".exe", ".dll", ".vml", ".svg"))
        ):
            reject("请移除宏、嵌入对象、旧式图形和不受支持的资源。")
        if path.endswith(".rels"):
            root = parse(archive.read(info))
            if root.tag != "{" + PKG + "}Relationships":
                reject("无效的 Word 关系声明。")
            for rel in root:
                target = rel.get("Target", "")
                if rel.get("TargetMode", "Internal") != "Internal" or re.search(
                    r"[:\\]|^//", target
                ):
                    reject("导入前请移除外部链接或远程模板。")
    types = parse(archive.read("[Content_Types].xml"))
    if not any(
        v.get("PartName") == "/" + MAIN and v.get("ContentType") == MIME + "document.main+xml"
        for v in types
    ):
        reject("请上传普通的 .docx 文件。")


def rel_path(path):
    return posixpath.join(posixpath.dirname(path), "_rels", posixpath.basename(path) + ".rels")


def relations(archive, path):
    if rel_path(path) not in archive.namelist():
        return {}
    result = {}
    for r in parse(archive.read(rel_path(path))):
        key = r.get("Id")
        target = posixpath.normpath(
            posixpath.join(posixpath.dirname(path), r.get("Target", ""))
        ).lstrip("/")
        if not key or key in result:
            reject("Word 关系编号重复或缺失。")
        result[key] = (r.get("Type"), target)
    return result


def page_field(instruction):
    if not re.fullmatch(
        r"\s*(PAGE|NUMPAGES|SECTION|SECTIONPAGES)(?:\s+\\\*\s+(?:MERGEFORMAT|ARABIC|ROMAN|ALPHABETIC|CHINESENUM[123])){0,2}\s*",
        instruction,
        re.I | re.ASCII,
    ):
        reject("仅支持页码、总页数、节号和节页数域。请将其他域转换为普通文字。")
    return " ".join(instruction.split())


def clean_fields(paragraph):
    active = None
    for child in list(paragraph):
        if child.tag == qn("w:fldSimple"):
            if (
                active is not None
                or list(child.iter(qn("w:fldChar")))
                or len(list(child.iter(qn("w:fldSimple")))) > 1
            ):
                reject("请移除嵌套的 Word 域。")
            instr = page_field(child.get(qn("w:instr"), ""))
            child.clear()
            child.set(qn("w:instr"), instr)
            continue
        if child.tag != qn("w:r"):
            continue
        tags = child.findall(qn("w:fldChar"))
        if len(tags) > 1:
            reject("请将复合域转换为普通页码域。")
        if tags:
            flag = tags[0].get(qn("w:fldCharType"))
            if flag == "begin" and active is None:
                active = []
            elif flag == "end" and active is not None:
                new = xml.Element(qn("w:fldSimple"))
                new.set(qn("w:instr"), page_field("".join(active)))
                child.addprevious(new)
                active = None
            elif flag != "separate" or active is None:
                reject("请检查 Word 域的起止位置。")
            paragraph.remove(child)
        elif active is not None:
            active.extend(n.text or "" for n in child.findall(qn("w:instrText")))
            paragraph.remove(child)
        elif child.find(qn("w:instrText")) is not None:
            reject("发现不完整的 Word 域。")
    if active is not None:
        reject("请勿使用跨段 Word 域。")


ALLOW = {
    "document",
    "body",
    "hdr",
    "ftr",
    "p",
    "pPr",
    "pStyle",
    "jc",
    "spacing",
    "ind",
    "keepNext",
    "keepLines",
    "pageBreakBefore",
    "widowControl",
    "tabs",
    "tab",
    "r",
    "rPr",
    "b",
    "bCs",
    "i",
    "iCs",
    "u",
    "color",
    "sz",
    "szCs",
    "rFonts",
    "highlight",
    "vertAlign",
    "strike",
    "dstrike",
    "caps",
    "smallCaps",
    "kern",
    "position",
    "lang",
    "eastAsianLayout",
    "snapToGrid",
    "outlineLvl",
    "textAlignment",
    "contextualSpacing",
    "adjustRightInd",
    "autoSpaceDE",
    "autoSpaceDN",
    "kinsoku",
    "overflowPunct",
    "wordWrap",
    "suppressAutoHyphens",
    "bidi",
    "rtl",
    "pBdr",
    "bdr",
    "between",
    "bar",
    "shadow",
    "emboss",
    "imprint",
    "fitText",
    "tbl",
    "tblPr",
    "tblW",
    "tblBorders",
    "top",
    "bottom",
    "left",
    "right",
    "insideH",
    "insideV",
    "start",
    "end",
    "tblLayout",
    "tblGrid",
    "gridCol",
    "tblStyle",
    "tblLook",
    "tblInd",
    "tblCellMar",
    "tblCellSpacing",
    "tblpPr",
    "tr",
    "trPr",
    "trHeight",
    "tblHeader",
    "cantSplit",
    "tc",
    "tcPr",
    "tcW",
    "tcBorders",
    "tcMar",
    "vAlign",
    "gridSpan",
    "vMerge",
    "shd",
    "noWrap",
    "textDirection",
    "pgSz",
    "pgMar",
    "sectPr",
    "pgNumType",
    "titlePg",
    "cols",
    "col",
    "docGrid",
    "type",
    "pgBorders",
    "paperSrc",
    "lnNumType",
    "footnotePr",
    "endnotePr",
    "mirrorMargins",
    "evenAndOddHeaders",
    "settings",
    "headerReference",
    "footerReference",
    "numPr",
    "numId",
    "ilvl",
    "numbering",
    "abstractNum",
    "multiLevelType",
    "lvl",
    "lvlText",
    "lvlJc",
    "lvlRestart",
    "legal",
    "isLgl",
    "suff",
    "numFmt",
    "num",
    "abstractNumId",
    "lvlOverride",
    "startOverride",
    "numStyleLink",
    "styleLink",
    "styles",
    "docDefaults",
    "pPrDefault",
    "rPrDefault",
    "style",
    "name",
    "basedOn",
    "next",
    "link",
    "qFormat",
    "uiPriority",
    "semiHidden",
    "unhideWhenUsed",
    "tblStylePr",
    "rStyle",
    "t",
    "br",
    "cr",
    "noBreakHyphen",
    "softHyphen",
    "drawing",
    "fldSimple",
}
DENY = {
    "object",
    "pict",
    "del",
    "ins",
    "moveFrom",
    "moveTo",
    "vanish",
    "webHidden",
    "specVanish",
    "sdt",
    "altChunk",
    "footnoteReference",
    "endnoteReference",
    "commentReference",
    "hyperlink",
    "subDoc",
    "control",
    "numPicBullet",
    "lvlPicBulletId",
    "txbxContent",
    "fldChar",
    "instrText",
    "sym",
}
DRAW_ALLOWED = {
    "inline",
    "anchor",
    "extent",
    "effectExtent",
    "docPr",
    "cNvGraphicFramePr",
    "graphicFrameLocks",
    "graphic",
    "graphicData",
    "pic",
    "nvPicPr",
    "cNvPr",
    "cNvPicPr",
    "picLocks",
    "blipFill",
    "blip",
    "srcRect",
    "stretch",
    "fillRect",
    "spPr",
    "xfrm",
    "off",
    "ext",
    "prstGeom",
    "avLst",
    "positionH",
    "positionV",
    "posOffset",
    "align",
    "simplePos",
    "wrapNone",
    "wrapSquare",
    "wrapTopAndBottom",
    "noFill",
    "ln",
    "solidFill",
    "srgbClr",
    "alpha",
    "alphaModFix",
}


def parts_root(data, expected):
    root = parse(data)
    if root.tag != qn("w:" + expected):
        reject("请使用标准 Word OOXML 模板。")
    return root


@dataclass
class Rebuild:
    archive: zipfile.ZipFile
    files: dict = field(default_factory=dict)
    types: dict = field(default_factory=dict)
    links: dict = field(default_factory=lambda: defaultdict(dict))
    media: dict = field(default_factory=dict)
    stories: dict = field(default_factory=dict)
    counts: dict = field(
        default_factory=lambda: {"sections": 0, "images": 0, "fields": 0, "lists": 0, "tables": 0}
    )
    pixels: int = 0

    def rel(self, path, kind, target):
        entries = self.links[path]
        return entries.setdefault((kind, target), "rId" + str(len(entries) + 1))

    def image(self, path):
        if path in self.media:
            return self.media[path]
        if not re.fullmatch(r"word/media/[^/]+\.(?:png|jpe?g)", path, re.I):
            reject("只支持嵌入式 PNG、JPEG 标志或图片。")
        try:
            from PIL import Image, ImageOps
        except ImportError:
            reject("服务端需安装 Pillow 才可导入含图片的模板。")
        with Image.open(io.BytesIO(self.archive.read(path)), formats=["PNG", "JPEG"]) as image:
            self.pixels += image.width * image.height
            if (
                image.width * image.height > 8_000_000
                or self.pixels > 20_000_000
                or getattr(image, "n_frames", 1) != 1
            ):
                reject("请压缩图片，单张最多 800 万像素，合计最多 2,000 万像素。")
            png = image.format == "PNG"
            raster = ImageOps.exif_transpose(image).convert("RGBA" if png else "RGB")
            raster.info.clear()
            out = io.BytesIO()
            raster.save(out, format="PNG" if png else "JPEG", quality=95, subsampling=0)
        dest = "word/media/photo" + str(len(self.media) + 1) + (".png" if png else ".jpg")
        self.files[dest] = out.getvalue()
        if sum(map(len, self.files.values())) > 5_000_000:
            reject("重建后图片过大，请降低分辨率。")
        self.media[path] = dest
        return dest

    def clean(self, node, path, rels, *, aux=False):
        name = xml.QName(node).localname
        ns = xml.QName(node).namespace
        if ns == W:
            if name in DENY or name.endswith("Change"):
                reject("请先接受修订并清理批注、隐藏文字、内容控件、外链和嵌入对象。")
            if name not in ALLOW or (
                aux
                and name
                in ("p", "t", "r", "drawing", "fldSimple", "headerReference", "footerReference")
            ):
                return None
        elif ns not in DRAW or name not in DRAW_ALLOWED or aux:
            return None
        el = xml.Element(node.tag, nsmap=NS)
        for k, v in node.items():
            key = xml.QName(k)
            if len(v) > 180 or key.localname.startswith("rsid"):
                continue
            if (
                (ns == W and key.namespace == W) or (ns in DRAW and key.namespace is None)
            ) and key.localname not in (
                "descr",
                "title",
                "name",
                "uri",
                "instr",
                "embed",
                "link",
                "href",
                "src",
            ):
                el.set(k, v)
        if name in ("headerReference", "footerReference", "blip"):
            kind = "image" if name == "blip" else name.removesuffix("Reference")
            key = node.get(qn("r:embed" if name == "blip" else "r:id"))
            typ, target = rels.get(key, (None, ""))
            if typ != R + "/" + kind or target not in self.archive.namelist():
                reject("模板缺少图片或页眉页脚资源。")
            if kind == "image":
                self.counts["images"] += 1
                target = self.image(target)
            else:
                if path != MAIN or not re.fullmatch("word/" + kind + r"\d*\.xml", target):
                    reject("页眉页脚关系异常。")
                self.stories[target] = kind
            el.set(qn("r:embed" if name == "blip" else "r:id"), self.rel(path, kind, target))
        elif name == "graphicData":
            if node.get("uri") != NS["pic"]:
                reject("仅支持普通图片，请将复杂图形转换成 PNG。")
            el.set("uri", NS["pic"])
        elif name in ("docPr", "cNvPr"):
            el.set("name", "Picture")
        elif name == "fldSimple":
            self.counts["fields"] += 1
            el.set(qn("w:instr"), page_field(node.get(qn("w:instr"), "")))
            el.set(qn("w:dirty"), "true")
            xml.SubElement(xml.SubElement(el, qn("w:r")), qn("w:t")).text = "1"
            return el
        elif name == "t":
            el.text = (node.text or "").replace("\n", " ").replace("\r", " ")
        elif (
            name == "posOffset"
            and re.fullmatch(r"-?\d{1,12}", node.text or "")
            or name == "align"
            and node.text
            in (
                "left",
                "right",
                "top",
                "bottom",
                "center",
                "inside",
                "outside",
            )
        ):
            el.text = node.text
        elif name in ("sectPr", "tbl", "numPr") and not aux:
            self.counts[{"sectPr": "sections", "tbl": "tables", "numPr": "lists"}[name]] += 1
        for child in node:
            result = self.clean(child, path, rels, aux=aux)
            if result is not None:
                el.append(result)
        if name == "drawing" and len(list(el.iter(qn("a:blip")))) != 1:
            reject("请将复杂图形转换为普通 PNG 或 JPEG 图片。")
        return el

    def story(self, path, kind):
        root = parts_root(
            self.archive.read(path),
            {"document": "document", "header": "hdr", "footer": "ftr"}[kind],
        )
        # Word inserts a gallery content control around many standard page numbers.
        # Keep its visible layer only, without binding to document properties or XML.
        for control in reversed(list(root.iter(qn("w:sdt")))):
            content = control.find(qn("w:sdtContent"))
            if content is None or any(
                xml.QName(n).localname
                in {"dataBinding", "showingPlcHdr", "repeatingSection", "lock"}
                for n in control.iter()
            ):
                reject("请将绑定、锁定或重复内容控件转换为普通文本。")
            for child in list(content):
                control.addprevious(child)
            control.getparent().remove(control)
        for p in root.iter(qn("w:p")):
            clean_fields(p)
        for node in root.iter():
            if xml.QName(node).localname in DENY or xml.QName(node).localname.endswith("Change"):
                reject("请先移除批注、隐藏内容、修订、复杂图形、内容控件或不支持的域。")
        result = self.clean(root, path, relations(self.archive, path))
        if len(list(result.iter(qn("w:p")))) != len(list(root.iter(qn("w:p")))) or len(
            list(result.iter(qn("w:t")))
        ) != len(list(root.iter(qn("w:t")))) + len(list(root.iter(qn("w:fldSimple")))):
            reject("有无法安全保留的文字结构，请先转换成普通段落。")
        for text in root.iter(qn("w:t")):
            if text.getparent().tag != qn("w:r") or text.getparent().getparent().tag != qn("w:p"):
                reject("请将不支持的文字结构转换为普通段落。")
        self.types[path] = MIME + ("document.main" if kind == "document" else kind) + "+xml"
        return result

    def extras(self):
        for kind in ("styles", "numbering", "settings"):
            path = "word/" + kind + ".xml"
            if path not in self.archive.namelist():
                continue
            root = parts_root(self.archive.read(path), kind)
            if kind == "settings":
                root[:] = [
                    e for e in root if e.tag in (qn("w:mirrorMargins"), qn("w:evenAndOddHeaders"))
                ]
            if kind == "styles":
                for tag in ("vanish", "webHidden", "specVanish"):
                    for hidden in root.iter(qn("w:" + tag)):
                        hidden.getparent().remove(hidden)
            self.files[path] = dump(self.clean(root, path, {}, aux=True))
            self.types[path] = MIME + kind + "+xml"
            self.rel(MAIN, kind, path)

    def package(self):
        self.rel("", "officeDocument", MAIN)
        for path, entries in self.links.items():
            root = xml.Element("Relationships", nsmap={None: PKG})
            for (kind, target), key in entries.items():
                xml.SubElement(
                    root,
                    "Relationship",
                    Id=key,
                    Type=R + "/" + kind,
                    Target=target.removeprefix("word/") if path else target,
                )
            self.files[rel_path(path)] = dump(root)
        root = xml.Element("Types", nsmap={None: CT})
        for k, v in [
            ("rels", "application/vnd.openxmlformats-package.relationships+xml"),
            ("xml", "application/xml"),
            ("png", "image/png"),
            ("jpg", "image/jpeg"),
        ]:
            xml.SubElement(root, "Default", Extension=k, ContentType=v)
        for path, mime in self.types.items():
            xml.SubElement(root, "Override", PartName="/" + path, ContentType=mime)
        self.files["[Content_Types].xml"] = dump(root)
        return zip_bytes(self.files)


def slots(p):
    return p.findall("w:r/w:t", NS)


def ingest(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        inspect_archive(archive)
        builder = Rebuild(archive)
        main = builder.story(MAIN, "document")
        if main.find(qn("w:body")) is None:
            reject("没有可用的 Word 正文。")
        builder.extras()
        order = (
            [k for k, v in builder.stories.items() if v == "header"]
            + [MAIN]
            + [k for k, v in builder.stories.items() if v == "footer"]
        )
        lines = []
        ends = []
        groups = []
        for path in order:
            tree = main if path == MAIN else builder.story(path, builder.stories[path])
            first = len(lines)
            for p in tree.iter(qn("w:p")):
                texts = slots(p)
                if not texts:
                    texts = [xml.SubElement(xml.SubElement(p, qn("w:r")), qn("w:t"))]
                texts_out = []
                boundaries = []
                offset = 0
                for t in texts:
                    texts_out.append(t.text or "")
                    offset += len(t.text or "")
                    boundaries.append(offset)
                    t.text = None
                lines.append("".join(texts_out))
                ends.append(boundaries)
            groups.append(
                {"kind": builder.stories.get(path, "body"), "start": first + 1, "end": len(lines)}
            )
            builder.files[path] = dump(tree)
        if len(lines) > 1000 or sum(map(len, ends)) > 16000:
            reject("请将 Word 模板控制在 1,000 段和 16,000 个文本片段内。")
        data = base64.b64encode(builder.package()).decode()
        return "\n".join(lines), {
            "package": data,
            "order": order,
            "ends": ends,
            "summary": {
                **builder.counts,
                "groups": groups,
                "numbering": "word/numbering.xml" in builder.files,
            },
        }


def edit(layout, old, new):
    # Rebase run boundaries for each edited paragraph, preserving unchanged
    # prefix/suffix styles. Newly inserted text adopts the nearest run style.
    rebased = []
    for a, b, ends in zip(old.split("\n"), new.split("\n"), layout["ends"], strict=True):
        if a == b:
            rebased.append(ends)
            continue
        start = 0
        while start < min(len(a), len(b)) and a[start] == b[start]:
            start += 1
        tail = 0
        while tail < min(len(a), len(b)) - start and a[-1 - tail] == b[-1 - tail]:
            tail += 1
        hi = len(a) - tail
        shift = len(b) - len(a)
        rebased.append([x + shift if x >= hi else min(x, len(b) - tail) for x in ends])
    return {**layout, "ends": rebased}


def render(layout, body, values, token):
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(layout["package"]))) as archive:
        files = {path: archive.read(path) for path in archive.namelist()}
    lines = iter(zip(body.split("\n"), layout["ends"], strict=True))
    for path in layout["order"]:
        tree = parse(files[path])
        for p in tree.iter(qn("w:p")):
            text, ends = next(lines)
            parts = [[] for _ in ends]
            start = 0
            for m in token.finditer(text):
                for i in range(start, m.start()):
                    parts[bisect_right(ends, i)].append(text[i])
                parts[bisect_right(ends, m.start())].append(values[m[1]])
                start = m.end()
            for i in range(start, len(text)):
                parts[bisect_right(ends, i)].append(text[i])
            for t, chars in zip(slots(p), parts, strict=True):
                for piece in re.split(r"(\t|\n)", "".join(chars)):
                    if not piece:
                        continue
                    if piece in ("\t", "\n"):
                        node = xml.Element(qn("w:tab" if piece == "\t" else "w:br"))
                    else:
                        node = xml.Element(qn("w:t"))
                        node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                        node.text = piece
                    t.addprevious(node)
                t.getparent().remove(t)
        files[path] = dump(tree)
    return zip_bytes(files)
