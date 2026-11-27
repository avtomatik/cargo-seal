from io import BytesIO
from zipfile import ZipFile

import pytest
from lxml import etree
from mergefolio import MergeError, fields, render

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def package(body, **parts):
    out = BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>',
        )
        for name, data in parts.items():
            z.writestr(name, data)
    return out.getvalue()


def simple(name):
    return f'<w:fldSimple w:instr=" MERGEFIELD {name} "><w:r><w:rPr><w:b/></w:rPr><w:t>old</w:t></w:r></w:fldSimple>'


def xml(data, part="word/document.xml"):
    with ZipFile(BytesIO(data)) as z:
        return etree.fromstring(z.read(part))


def test_simple_unicode_style_tabs_and_lines():
    t = package(f'<w:p>{simple("name")}</w:p>')
    assert fields(t) == {"name"}
    output = render(t, {"name": "Мир & <Sea>\n\tline"})
    root = xml(output)
    ns = {"w": W}
    assert root.xpath("//w:t/text()", namespaces=ns) == [
        "Мир & <Sea>",
        "",
        "line",
    ] or root.xpath("//w:t/text()", namespaces=ns) == ["Мир & <Sea>", "line"]
    assert len(root.xpath("//w:b|//w:br|//w:tab", namespaces=ns)) == 3
    assert fields(output) == set()


def test_complex_split_instruction():
    t = package(
        """<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>
    <w:r><w:instrText> MERGE</w:instrText></w:r><w:r><w:instrText>FIELD "name" </w:instrText></w:r>
    <w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>old</w:t></w:r>
    <w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>"""
    )
    assert fields(t) == {"name"}
    root = xml(render(t, {"name": "new"}))
    assert root.xpath("//w:t/text()", namespaces={"w": W}) == ["new"]


def test_repeat_rows_and_header():
    t = package(
        f'<w:tbl><w:tr><w:tc><w:p>{simple("item")}</w:p></w:tc><w:tc><w:p>{simple("title")}</w:p></w:tc></w:tr></w:tbl>',
        **{
            "word/header1.xml": f'<w:hdr xmlns:w="{W}"><w:p>{simple("title")}</w:p></w:hdr>'
        },
    )
    result = render(
        t, {"title": "T"}, rows={"item": [{"item": "A"}, {"item": "B"}]}
    )
    assert xml(result).xpath("//w:t/text()", namespaces={"w": W}) == [
        "A",
        "T",
        "B",
        "T",
    ]
    assert xml(result, "word/header1.xml").xpath(
        "//w:t/text()", namespaces={"w": W}
    ) == ["T"]
    assert fields(result) == set()


@pytest.mark.parametrize(
    "body,values",
    [
        (f'<w:p>{simple("missing")}</w:p>', {}),
        (
            '<w:p><w:fldSimple w:instr=" MERGEFIELD x \\@ yyyy "/></w:p>',
            {"x": "x"},
        ),
        ('<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r></w:p>', {}),
        (f'<w:p>{simple("x")}</w:p>', {"x": "\x00"}),
    ],
)
def test_fail_closed(body, values):
    with pytest.raises(MergeError):
        render(package(body), values)


def test_reject_external_relationships():
    with pytest.raises(MergeError):
        fields(
            package(
                "",
                **{
                    "word/_rels/document.xml.rels": '<Relationships><Relationship TargetMode="External"/></Relationships>'
                },
            )
        )


def test_empty_and_missing_anchor():
    template = package(
        f'<w:tbl><w:tr><w:tc><w:p>{simple("item")}</w:p></w:tc></w:tr></w:tbl>'
    )
    assert not fields(render(template, {}, rows={"item": []}))
    with pytest.raises(MergeError):
        render(template, {}, rows={"wrong": []})
