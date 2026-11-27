import re
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from lxml import etree as E

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML = "http://www.w3.org/XML/1998/namespace"


def w(local):
    return f"{{{W}}}{local}"


class MergeError(ValueError):
    """Malformed, unsupported or incomplete template."""


@dataclass(frozen=True)
class Field:
    name: str
    nodes: tuple
    style: object = None


def parse_instruction(value):
    # Only simple identifiers and the cosmetic MERGEFORMAT switch are supported.
    if not re.match(r"\s*MERGEFIELD(?:\s|$)", value, re.I):
        return None
    match = re.fullmatch(
        r'\s*MERGEFIELD\s+(?:"([A-Za-z_][\w.-]*)"|([A-Za-z_][\w.-]*))(?:\s+\\\*\s+MERGEFORMAT)?\s*',
        value,
        re.I,
    )
    if not match:
        raise MergeError(f"Unsupported MERGEFIELD instruction: {value!r}")
    return match.group(1) or match.group(2)


def scan(root):
    result = []
    for simple in root.iter(w("fldSimple")):
        name = parse_instruction(simple.get(w("instr"), ""))
        if name:
            if simple.getparent().tag != w("p") or any(
                n.tag in (w("fldSimple"), w("fldChar"))
                for n in simple.iterdescendants()
            ):
                raise MergeError("Nested or non-paragraph simple field")
            result.append(
                Field(name, (simple,), simple.find(f".//{w('rPr')}"))
            )
    for p in root.iter(w("p")):
        stack = []
        for node in p:
            chars = list(node.iter(w("fldChar")))
            if not chars:
                if stack and any(n.tag == w("fldSimple") for n in node.iter()):
                    raise MergeError("Nested simple field is unsupported")
                if stack:
                    stack[-1][0].append(node)
                    if not stack[-1][2]:
                        stack[-1][1].extend(
                            t.text or "" for t in node.iter(w("instrText"))
                        )
                continue
            if len(chars) != 1 or node.tag != w("r"):
                raise MergeError("Unsupported field run structure")
            kind = chars[0].get(w("fldCharType"))
            if kind == "begin":
                if stack:
                    raise MergeError("Nested complex fields are unsupported")
                stack.append([[node], [], False, None])
            elif kind in ("separate", "end"):
                if not stack:
                    raise MergeError("Unbalanced complex field")
                state = stack[-1]
                state[0].append(node)
                if kind == "separate":
                    if state[2]:
                        raise MergeError("Repeated field separator")
                    state[2] = True
                else:
                    stack.pop()
                    name = parse_instruction("".join(state[1]))
                    if name:
                        if any(r.tag != w("r") for r in state[0]):
                            raise MergeError(
                                "Non-run content inside complex field"
                            )
                        style = next(
                            (
                                r.find(w("rPr"))
                                for r in state[0]
                                if r.find(w("rPr")) is not None
                            ),
                            None,
                        )
                        result.append(Field(name, tuple(state[0]), style))
            else:
                raise MergeError("Unknown field marker")
        if stack:
            raise MergeError("Fields spanning paragraphs are unsupported")
    # Every MERGEFIELD instruction must have been handled (including fields
    # inside unusual containers which the paragraph scanner cannot interpret).
    covered = {
        n for field in result for node in field.nodes for n in node.iter()
    }
    for n in root.iter(w("instrText")):
        if "MERGEFIELD" in (n.text or "").upper() and n not in covered:
            raise MergeError("Unsupported or orphan MERGEFIELD")
    return result


def replace(field, value):
    if not isinstance(value, str):
        raise MergeError(
            f"Field {field.name!r} requires a preformatted string"
        )
    if len(value) > 100_000:
        raise MergeError("Field value exceeds 100,000 characters")
    run = E.Element(w("r"))
    if field.style is not None:
        run.append(deepcopy(field.style))
    try:
        for i, line in enumerate(
            value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        ):
            if i:
                E.SubElement(run, w("br"))
            for j, segment in enumerate(line.split("\t")):
                if j:
                    E.SubElement(run, w("tab"))
                t = E.SubElement(run, w("t"), {f"{{{XML}}}space": "preserve"})
                t.text = segment
    except ValueError as exc:
        raise MergeError(
            f"Invalid XML character in field {field.name!r}"
        ) from exc
    parent = field.nodes[0].getparent()
    parent.insert(parent.index(field.nodes[0]), run)
    for node in field.nodes:
        parent.remove(node)


def load(data):
    if len(data) > 16 * 1024**2:
        raise MergeError("Template exceeds 16 MiB")
    try:
        with ZipFile(BytesIO(data)) as z:
            infos = z.infolist()
            names = [i.filename for i in infos]
            if (
                len(names) != len(set(names))
                or len(names) > 2048
                or sum(i.file_size for i in infos) > 64 * 1024**2
            ):
                raise MergeError("Invalid or excessive ZIP contents")
            if any("vbaproject" in n.lower() for n in names) or not {
                "[Content_Types].xml",
                "word/document.xml",
            } <= set(names):
                raise MergeError("Expected non-macro DOCX")
            parts = {i.filename: z.read(i) for i in infos}
    except (BadZipFile, RuntimeError, OSError) as exc:
        raise MergeError("Invalid DOCX package") from exc
    roots = {}
    try:
        for name, content in parts.items():
            if name.endswith((".xml", ".rels")):
                root = E.fromstring(
                    content,
                    E.XMLParser(
                        resolve_entities=False, no_network=True, load_dtd=False
                    ),
                )
                if root.getroottree().docinfo.doctype:
                    raise MergeError("DTD is not permitted")
                if name.endswith(".rels") and any(
                    e.get("TargetMode") == "External" for e in root
                ):
                    raise MergeError(
                        "External relationships are not permitted"
                    )
                if re.fullmatch(
                    r"word/(document|header\d+|footer\d+|footnotes|endnotes)\.xml",
                    name,
                ):
                    roots[name] = root
                elif any(
                    parse_instruction(n.get(w("instr"), ""))
                    for n in root.iter(w("fldSimple"))
                ) or any(
                    "MERGEFIELD" in (n.text or "").upper()
                    for n in root.iter(w("instrText"))
                ):
                    raise MergeError(
                        f"Merge fields in unsupported part: {name}"
                    )
                if (
                    name == "word/settings.xml"
                    and root.find(w("mailMerge")) is not None
                ):
                    root.remove(root.find(w("mailMerge")))
                    parts[name] = E.tostring(
                        root, encoding="UTF-8", xml_declaration=True
                    )
    except E.XMLSyntaxError as exc:
        raise MergeError("Invalid XML in template") from exc
    return parts, roots


def fields(template: bytes) -> frozenset[str]:
    _, roots = load(template)
    return frozenset(f.name for root in roots.values() for f in scan(root))


def render(
    template: bytes,
    values: Mapping[str, str],
    *,
    rows: Mapping[str, Sequence[Mapping[str, str]]] | None = None,
) -> bytes:
    """Return a new document; unresolved fields fail closed.
    Each row anchor must occur in exactly one table row. Values are explicitly formatted strings.
    """
    parts, roots = load(template)
    rows = rows or {}
    if not isinstance(values, Mapping) or not isinstance(rows, Mapping):
        raise MergeError("Values and rows must be mappings")
    if any(
        not isinstance(v, Sequence) or isinstance(v, (str, bytes))
        for v in rows.values()
    ):
        raise MergeError("Repeated rows must be sequences of mappings")
    if any(
        not isinstance(r, Mapping)
        for records in rows.values()
        for r in records
    ):
        raise MergeError("Repeated rows must be mappings")
    if sum(len(v) for v in rows.values()) > 1000:
        raise MergeError("Too many repeated rows")
    expanded_budget = sum(len(v) for v in parts.values())
    for anchor, records in rows.items():
        matches = []
        for root in roots.values():
            for f in scan(root):
                if f.name == anchor:
                    row = next(f.nodes[0].iterancestors(w("tr")), None)
                    if row is not None and row not in matches:
                        matches.append(row)
        if len(matches) != 1:
            raise MergeError(
                f"Expected exactly one template row for {anchor!r}"
            )
        row = matches[0]
        # Duplicating identifiers, drawings and nested tables can corrupt package semantics.
        if any(
            n.tag
            in {
                w(k)
                for k in (
                    "bookmarkStart",
                    "bookmarkEnd",
                    "drawing",
                    "sdt",
                    "tbl",
                    "commentRangeStart",
                    "commentRangeEnd",
                )
            }
            for n in row.iterdescendants()
        ):
            raise MergeError(
                "Repeated row contains unsupported structural content"
            )
        expanded_budget += len(E.tostring(row)) * max(0, len(records) - 1)
        expanded_budget += sum(
            len(v.encode("utf-8")) * 6
            for record in records
            for v in record.values()
            if isinstance(v, str)
        )
        if expanded_budget > 64 * 1024**2:
            raise MergeError("Repeated rows exceed expansion budget")
        parent = row.getparent()
        index = parent.index(row)
        for offset, record in enumerate(records):
            clone = deepcopy(row)
            for f in scan(clone):
                if f.name in record:
                    replace(f, record[f.name])
                elif f.name not in values:
                    raise MergeError(f"Missing row field: {f.name}")
            parent.insert(index + offset, clone)
        parent.remove(row)
    for name, root in roots.items():
        for field in scan(root):
            if field.name not in values:
                raise MergeError(f"Missing field: {field.name}")
            value = values[field.name]
            if isinstance(value, str):
                expanded_budget += len(value.encode("utf-8")) * 6
            if expanded_budget > 64 * 1024**2:
                raise MergeError("Rendered document exceeds expansion budget")
            replace(field, value)
        parts[name] = E.tostring(root, encoding="UTF-8", xml_declaration=True)
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return out.getvalue()
