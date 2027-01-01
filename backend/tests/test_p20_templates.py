import base64
import io
import zipfile

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm
from fastapi import HTTPException

from app.services import p20_templates as t


def word():
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "{{单位}}"
    doc.sections[0].left_margin = Cm(3)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("{{文").bold = True
    p.add_run("种}}")
    p.add_run("（草稿）").italic = True
    table = doc.add_table(1, 2, style="Table Grid")
    table.cell(0, 0).text = "案号"
    table.cell(0, 1).text = "{{案号}}"
    doc.add_paragraph("{{正文}}")
    doc.sections[0].footer.paragraphs[0].text = "核稿人　{{单位}}"
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def new(**kwargs):
    state = t.update({}, {"action": "save", "title": "测试", **kwargs})
    return state, next(iter(state["library"]))


def test_word_roundtrip_and_layout_revision():
    state, key = new(docx=base64.b64encode(word()).decode())
    item = t.public_view(state)["items"][-1]
    assert item["word"] and "layout" not in item
    assert item["fields"] == ["单位", "文种", "案号"]
    fields = {"单位": "甲律所", "文种": "备忘录", "案号": "2026年"}
    text = "第一行\n{{案号}} & <test>"
    assert (
        t.render(state, key, fields, text)
        == "甲律所\n备忘录（草稿）\n案号\n2026年\n" + text + "\n核稿人　甲律所"
    )
    result = Document(io.BytesIO(t.export_docx(state, key, fields, text)))
    assert result.sections[0].header.paragraphs[0].text == "甲律所"
    assert result.sections[0].footer.paragraphs[0].text == "核稿人　甲律所"
    assert result.sections[0].left_margin == pytest.approx(Cm(3), abs=1000)
    assert result.tables[0].cell(0, 1).text == "2026年"
    assert result.paragraphs[0].text == "备忘录（草稿）"
    assert result.paragraphs[0].runs[-1].italic
    assert result.paragraphs[0].runs[0].bold
    assert result.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert result.paragraphs[1].text == text
    save = {
        "action": "save",
        "id": key,
        "version": 1,
        "title": "修改",
        "body": item["body"] + "\n测试",
    }
    with pytest.raises(HTTPException):
        t.update(state, save)
    revised = t.update(state, {**save, "word": False})
    assert not t.public_view(revised)["items"][-1]["word"]
    restored = t.update(revised, {"action": "rollback", "id": key, "version": 2, "target": 1})
    assert t.public_view(restored)["items"][-1]["word"]
    assert t.public_view(restored)["items"][-1]["version"] == 3
    assert t.public_view(state)["items"][-1]["version"] == 1


def test_builtins_defaults_and_concurrency():
    view = t.public_view({})
    assert view["default"] == "plain"
    assert len(view["items"]) >= 20
    for item in view["items"]:
        assert "测试内容" in t.render(
            {}, item["id"], dict.fromkeys(item["fields"], "值"), "测试内容"
        )
    with pytest.raises(HTTPException):
        t.update({}, {"action": "delete", "id": "claim", "version": 1})
    state, key = new(body="{{正文}}")
    state = t.update(state, {"action": "default", "id": key})
    assert t.public_view(state)["default"] == key
    with pytest.raises(HTTPException) as ex:
        t.update(state, {"action": "delete", "id": key, "version": 3})
    assert ex.value.status_code == 409
    state = t.update(state, {"action": "delete", "id": key, "version": 1})
    assert t.public_view(state) == view


def test_prompt_scopes_and_style():
    state = t.update(
        {},
        {
            "action": "prompts",
            "values": {"personal": "全局", "space:abc": "工作区甲", "case:11": "案件乙"},
        },
    )
    state = t.update(state, {"action": "style", "source": "一、张三尚需核实 [1]"})
    assert "张三" not in str(state)
    p = t.context(state, "abc", 11, "claim")["prompt"]
    for k in ["工作区甲", "案件乙", "全局", "诉讼请求", "方括号"]:
        assert k in p
    other = t.context(state, "x", 1, "plain")["prompt"]
    for k in ["工作区甲", "案件乙", "诉讼请求"]:
        assert k not in other


@pytest.mark.parametrize(
    "body",
    [
        "{{{委托人}}}",
        "{{constructor}}",
        "{{unknown.email}}",
        "{{正文}} {{正文}}",
        "{{",
        "{{模板[0]}}",
        "\x00",
        "{{f}}" * 81,
    ],
)
def test_bad_placeholders(body):
    with pytest.raises(HTTPException):
        new(body=body)


def test_required_and_literal_values():
    state, key = new(body="{{案件}}-{{案件}}")
    assert t.render(state, key, {"案件": "{{正文}}"}, "x") == "{{正文}}-{{正文}}"
    for f in [{}, {"案件": " "}, {"案件": "x", "y": "y"}]:
        with pytest.raises(HTTPException):
            t.render(state, key, f, "")


@pytest.mark.parametrize(
    "name,value",
    [
        ("word/vbaProject.bin", b"x"),
        (
            "word/other.rels",
            b'<Relationships><Relationship TargetMode="External"/></Relationships>',
        ),
        ("x.rels", b"<!DOCTYPE a><a/>"),
    ],
)
def test_reject_complex_packages(name, value):
    stream = io.BytesIO(word())
    with zipfile.ZipFile(stream, "a") as archive:
        archive.writestr(name, value)
    with pytest.raises(HTTPException):
        new(docx=base64.b64encode(stream.getvalue()).decode())
