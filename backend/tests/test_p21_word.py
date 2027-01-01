"""Round-trip DOCX fixtures use synthetic records only."""

import base64
import io
import zipfile

import pytest
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm
from fastapi import HTTPException
from lxml import etree as xml
from PIL import Image, PngImagePlugin

from app.services import p20_templates as templates


def png():
    out = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text("Author", "excluded photographer")
    Image.new("RGB", (70, 30), (10, 90, 110)).save(out, "PNG", pnginfo=info)
    out.seek(0)
    return out


def add_field(p, command="PAGE"):
    for flag, value in [
        ("begin", ""),
        ("instr", command[:2]),
        ("instr", command[2:]),
        ("separate", ""),
        ("result", "excluded cache"),
        ("end", ""),
    ]:
        run = p.add_run()
        if flag == "result":
            run.text = value
        elif flag == "instr":
            instr = OxmlElement("w:instrText")
            instr.text = value
            run._r.append(instr)
        else:
            mark = OxmlElement("w:fldChar")
            mark.set(qn("w:fldCharType"), flag)
            run._r.append(mark)


def letter(command="PAGE"):
    doc = Document()
    doc.core_properties.author = "excluded author"
    section = doc.sections[0]
    section.different_first_page_header_footer = True
    doc.settings.odd_and_even_pages_header_footer = True
    heading = section.first_page_header.paragraphs[0]
    heading.add_run().add_picture(png(), width=Cm(2))
    heading.add_run(" {{单位}}")
    section.header.paragraphs[0].text = "通用页眉"
    section.even_page_header.paragraphs[0].text = "偶数页眉"
    footer = section.footer.paragraphs[0]
    footer.add_run("第 ")
    add_field(footer, command)
    footer.add_run(" 页 / 共 ")
    simple = OxmlElement("w:fldSimple")
    simple.set(qn("w:instr"), "NUMPAGES")
    footer._p.append(simple)
    footer.add_run(" 页")
    doc.add_heading("法律意见书", 1)
    p = doc.add_paragraph(style="List Number")
    p.add_run("委托方 ")
    p.add_run("{{委").bold = True
    p.add_run("托人}}")
    p.add_run("（待确认）").italic = True
    prop = p._p.get_or_add_pPr().get_or_add_numPr()
    prop.get_or_add_numId().val = 5
    prop.get_or_add_ilvl().val = 0
    doc.add_paragraph("{{正文}}")
    sec = doc.add_section(WD_SECTION.NEW_PAGE)
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = sec.page_height, sec.page_width
    sec.different_first_page_header_footer = False
    sec.header.is_linked_to_previous = False
    sec.header.paragraphs[0].text = "附表 {{编号}}"
    table = doc.add_table(2, 2, "Table Grid")
    table.cell(0, 0).merge(table.cell(0, 1)).text = "清单"
    table.cell(1, 0).text = "编号"
    table.cell(1, 1).text = "{{编号}}"
    doc.add_picture(png(), width=Cm(4))
    return doc


def raw(doc):
    f = io.BytesIO()
    doc.save(f)
    return f.getvalue()


def load(data):
    state = templates.update(
        {}, {"action": "save", "docx": base64.b64encode(data).decode(), "title": "多节模板"}
    )
    return state, next(iter(state["library"]))


def filled(state, key):
    return templates.export_docx(
        state, key, {"单位": "测试律所", "委托人": "甲方", "编号": "甲-乙"}, "第一段\n第二段"
    )


def test_rich_docx_roundtrip():
    state, key = load(raw(letter(r" PAGE \* MERGEFORMAT ")))
    item = templates.public_view(state)["items"][-1]
    info = item["layoutSummary"]
    assert (info["images"], info["fields"], info["sections"], info["tables"], info["lists"]) == (
        2,
        2,
        2,
        1,
        1,
    )
    assert "excluded" not in str(item)
    assert "package" not in str(item)
    result = filled(state, key)
    doc = Document(io.BytesIO(result))
    assert len(doc.sections) == 2 and doc.sections[1].orientation == WD_ORIENT.LANDSCAPE
    assert doc.sections[0].first_page_header.paragraphs[0].text == " 测试律所"
    assert doc.sections[0].header.paragraphs[0].text == "通用页眉"
    assert doc.sections[0].even_page_header.paragraphs[0].text == "偶数页眉"
    assert doc.settings.odd_and_even_pages_header_footer
    assert doc.sections[1].header.paragraphs[0].text == "附表 甲-乙"
    assert doc.sections[1].footer.is_linked_to_previous
    assert doc.paragraphs[1].runs[1].bold
    assert doc.paragraphs[1].style.name == "List Number"
    assert doc.paragraphs[1]._p.pPr.numPr.numId.val == 5
    assert doc.tables[0].cell(0, 1).text == "清单"
    assert doc.tables[0].cell(1, 1).text == "甲-乙"
    assert doc.paragraphs[2].text == "第一段\n第二段"
    assert len(doc.inline_shapes) == 1
    with zipfile.ZipFile(io.BytesIO(result)) as z:
        assert len([n for n in z.namelist() if n.startswith("word/media/")]) == 1
        assert b"excluded" not in b"".join(z.read(path) for path in z.namelist())
        fields = xml.fromstring(z.read("word/footer1.xml")).iter(qn("w:fldSimple"))
        assert [f.get(qn("w:instr")) for f in fields] == [r"PAGE \* MERGEFORMAT", "NUMPAGES"]
    again, k = load(result)
    assert again["library"][k][0]["layout"]["summary"]["images"] == 2


def test_edit_and_restore():
    state, key = load(raw(letter()))
    old = state["library"][key][0]["body"]
    state = templates.update(
        state,
        {
            "action": "save",
            "id": key,
            "title": "新版本",
            "body": old.replace("委托方 ", "案件所涉委托方 "),
            "version": 1,
        },
    )
    paragraph = Document(io.BytesIO(filled(state, key))).paragraphs[1]
    assert paragraph.text == "案件所涉委托方 甲方（待确认）"
    assert paragraph.runs[-1].italic and paragraph.runs[1].bold
    state = templates.update(state, {"action": "rollback", "id": key, "target": 1, "version": 2})
    assert Document(io.BytesIO(filled(state, key))).paragraphs[1].text == "委托方 甲方（待确认）"


@pytest.mark.parametrize(
    "command",
    [
        "DATE",
        "HYPERLINK",
        "DOCPROPERTY Title",
        "PAGE extra",
        "PAGE\nINCLUDETEXT",
        "PAGE \\* ARABIC \\X",
    ],
)
def test_reject_unapproved_field(command):
    with pytest.raises(HTTPException) as exc:
        load(raw(letter(command)))
    assert exc.value.status_code == 422


@pytest.mark.parametrize("tag", ["w:del", "w:ins", "w:vanish", "w:object", "w:commentReference"])
def test_reject_revisions_and_objects(tag):
    doc = letter()
    doc.paragraphs[0].runs[0]._r.append(OxmlElement(tag))
    with pytest.raises(HTTPException):
        load(raw(doc))


def test_reject_bad_image():
    with zipfile.ZipFile(io.BytesIO(raw(letter()))) as z:
        f = io.BytesIO()
        with zipfile.ZipFile(f, "w", compression=zipfile.ZIP_DEFLATED) as out:
            for k in z.namelist():
                out.writestr(k, b"invalid" if "word/media" in k else z.read(k))
    with pytest.raises(HTTPException):
        load(f.getvalue())


def test_shared_package_release_and_integrity():
    state, key = load(raw(letter()))
    original = state["library"][key][0]
    for i in range(1, 14):
        state = templates.update(
            state,
            {
                "action": "save",
                "id": key,
                "title": "历史版本",
                "version": i,
                "body": original["body"],
            },
        )
    assert len(state["packages"]) == 1 and len(state["library"][key]) == 12
    assert "packages" not in templates.public_view(state)
    state["packages"][original["layout"]["ref"]] = "changed"
    with pytest.raises(HTTPException) as exc:
        filled(state, key)
    assert exc.value.status_code == 409
    assert "packages" not in templates.update(state, {"action": "delete", "id": key, "version": 14})


def test_wrapped_page_numbers_and_binding():
    doc = letter()
    footer = doc.sections[0].footer._element
    container = OxmlElement("w:sdt")
    content = OxmlElement("w:sdtContent")
    container.append(content)
    content.append(footer.find(qn("w:p")))
    footer.append(container)
    state, key = load(raw(doc))
    assert state["library"][key][0]["layout"]["summary"]["fields"] == 2
    container.append(OxmlElement("w:dataBinding"))
    with pytest.raises(HTTPException):
        load(raw(doc))


def test_legacy_layout_remains_exportable():
    sample = '<w:body xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r end="6"/></w:p></w:body>'
    state = {
        "library": {
            "v": [
                {
                    "id": "v",
                    "version": 1,
                    "title": "先前版本",
                    "builtin": False,
                    "layout": {"body": sample},
                    "body": "{{正文}}",
                }
            ]
        }
    }
    result = templates.export_docx(state, "v", {}, "仍可用")
    assert Document(io.BytesIO(result)).paragraphs[0].text == "仍可用"
