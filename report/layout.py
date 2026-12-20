"""Word layout helpers for the original one-section UCAS exam template."""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib
import re

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align, WD_TAB_ALIGNMENT as Tab
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.part import Part
from docx.opc.packuri import PackURI
from lxml import etree as ET

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parent
TEMPLATE = REPORT / "课程模板.docx"
FINAL = REPORT / "贝克街案卷-课程报告.docx"
if hashlib.sha256(TEMPLATE.read_bytes()).hexdigest().upper() != \
   "93E52B12F46776AB5676A736E94499FA19B045D728148A21407ADB49448BFE89":
    raise ValueError("The original course template has changed.")
doc = Document(TEMPLATE)
for p in doc.paragraphs[6:]:
    p._element.getparent().remove(p._element)
for name, level in (("论文标题", None), ("一级节标题", 0), ("二级节标题", 1),
                    ("图表标题", None), ("参考条目", None), ("正文公式", None), ("论文正文", None)):
    st = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    st.base_style = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(10.5)
    st.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    if level is not None:
        ob = OxmlElement("w:outlineLvl")
        ob.set(qn("w:val"), str(level))
        st.element.get_or_add_pPr().append(ob)
        st.paragraph_format.keep_with_next = True

def element(tag, **attrs):
    el = OxmlElement(tag)
    for key, val in attrs.items():
        el.set(qn(tag.split(":")[0] + ":" + key), str(val))
    return el

def run(p, text, size=10.5, bold=False, cjk="宋体", color="111111", latin="Times New Roman"):
    r = p.add_run(text)
    r.bold = bold
    r.font.name = latin
    r.font.size = Pt(size)
    r.font.color.rgb = RGBColor.from_string(color)
    r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), cjk)
    return r

def fmt(p, after=4, line=17.5, before=0, align=Align.JUSTIFY):
    f = p.paragraph_format
    f.space_after, f.space_before = Pt(after), Pt(before)
    f.line_spacing = Pt(line) if line else 1.0
    f.widow_control = True
    p._p.get_or_add_pPr().append(element("w:snapToGrid", val=0))
    p.alignment = align
    return p

def block(style="论文正文", **kwargs):
    return fmt(doc.add_paragraph(style=style), **kwargs)

def title(text):
    p = block("论文标题", line=25.0, before=8, after=9, align=Align.CENTER)
    run(p, text, 16.5, True, "黑体")
    p.paragraph_format.keep_with_next = True

def head(text, sub=False, new=False):
    p = block("二级节标题" if sub else "一级节标题", after=4, line=19 if sub else 22,
              before=0 if new else (4 if sub else 6), align=Align.LEFT)
    p.paragraph_format.page_break_before = new
    run(p, text, 11.5 if sub else 13, True, "黑体")

def math_run(s, upright=True):
    r = element("m:r")
    pr = element("m:rPr")
    pr.append(element("m:sty", val="p" if upright else "i"))
    r.append(pr)
    wpr = element("w:rPr")
    wpr.append(element("w:rFonts", ascii="Cambria Math", hAnsi="Cambria Math"))
    wpr.append(element("w:sz", val=23))
    r.append(wpr)
    t = element("m:t")
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = s
    r.append(t)
    return r

def indexed(base, suffix, sup=False):
    tag = "sSup" if sup else "sSub"
    z = element("m:" + tag)
    a = element("m:e")
    a.append(math_run(base, False))
    end = element("m:sup" if sup else "m:sub")
    end.append(math_run(suffix, suffix == "+"))
    z.extend([a, end])
    return z

def typed(p, text, size=10.5):
    for part in re.split(r"(\[\d+\]|\$[^$]+\$)", text):
        if not part:
            continue
        if re.fullmatch(r"\[\d+\]", part):
            n = int(part[1:-1])
            h = element("w:hyperlink", anchor=f"ref_{n}")
            h.append(run(p, part, size-0.5, color="16394A")._r)
            p._p.append(h)
        elif part.startswith("$"):
            code = part.strip("$")
            math = element("m:oMath")
            if "_" in code:
                math.append(indexed(*code.split("_")))
            elif "^" in code:
                math.append(indexed(*code.split("^"), sup=True))
            else:
                math.append(math_run(code, False))
            p._p.append(math)
        else:
            part = re.sub(r"(表|图|式|第) (\d+)", "\\1\u00a0\\2", part)
            run(p, part, size)

def para(text, label=None, *, indent=True, size=10.5, line=17.5, after=4):
    p = block(after=after, line=line)
    if indent and not label:
        p.paragraph_format.first_line_indent = Pt(size*2)
    if label:
        run(p, label+"　", size, True, "黑体")
    typed(p, text, size)
    return p

def eq(idx, symbols):
    """Native editable OMML with right-aligned equation number."""
    p = block("正文公式", before=0, after=4, line=24, align=Align.LEFT)
    f = p.paragraph_format
    f.tab_stops.add_tab_stop(Cm(8.0), Tab.CENTER)
    f.tab_stops.add_tab_stop(Cm(15.85), Tab.RIGHT)
    p.add_run("\t")
    math = element("m:oMath")
    for token in symbols:
        if isinstance(token, tuple):
            math.append(indexed(*token))
        else:
            math.append(math_run(token, len(token) != 1 or not token.isalpha()))
    p._p.append(math)
    run(p, f"\t({idx})")


def interfaces(idx, caption):
    p = block(after=1.5, line=None, before=2, align=Align.CENTER)
    p.paragraph_format.keep_with_next = True
    for j, (key, desc) in enumerate((("welcome", "贝克街书桌与三份委托"), ("reading", "首轮查验校样后的实时界面"))):
        if j:
            run(p, "  ", 9)
        img = p.add_run().add_picture(str(REPORT/"figures"/(key+".png")), width=Cm(7.82))
        img._inline.docPr.set("descr", desc)
    cap("图", idx, caption)


def cap(what, idx, title):
    p = block("图表标题", before=1, after=5, line=15.4, align=Align.CENTER)
    p.paragraph_format.keep_with_next = what == "表"
    run(p, f"{what} {idx}　", 9.5, True, "黑体", "1C3646")
    run(p, title, 9.5, color="1C3646")
    return p

def fig(idx, key, description, caption, width=15.86, vector=True):
    p = block(after=2, line=None, before=3, align=Align.CENTER)
    p.paragraph_format.keep_with_next = True
    img = p.add_run().add_picture(str(REPORT/"figures"/(key+".png")), width=Cm(width))
    img._inline.docPr.set("descr", description)
    if vector:
        svg = (REPORT/"figures"/(key+".svg")).read_bytes()
        part = Part(PackURI(f"/word/media/plot_{idx}.svg"), "image/svg+xml", svg, doc.part.package)
        rid = doc.part.relate_to(part, RT.IMAGE)
        ext = element("a:ext")
        ext.set("uri", "{96DAC541-7B7A-43D3-8B79-37D633B846F1}")
        ns = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
        child = ET.SubElement(ext, "{"+ns+"}svgBlip", nsmap={"asvg":ns})
        child.set(qn("r:embed"), rid)
        extra = element("a:extLst")
        extra.append(ext)
        img._inline.graphic.graphicData.pic.blipFill.blip.append(extra)
    cap("图", idx, caption)

def table(idx, caption, rows, widths, numeric=(), center=(), *, size=9.5, pad=2.2, line=15, highlight=()):
    if sum(widths)>16.01 or any(len(r)!=len(widths) for r in rows):
        raise ValueError(idx)
    cap("表", idx, caption)
    tb = doc.add_table(rows=len(rows), cols=len(widths))
    tb.alignment=WD_TABLE_ALIGNMENT.CENTER
    tb.autofit=False
    for j, col in enumerate(tb.columns):
        col.width=Cm(widths[j])
    props=tb._tbl.tblPr
    edges=element("w:tblBorders")
    for side in ("top","left","bottom","right","insideH","insideV"):
        edges.append(element("w:"+side, val="nil" if side in ("insideV","left","right") else "single",
                             sz=8 if side in ("top","bottom") else 3,
                             color="244052" if side in ("top","bottom") else "CED8DC"))
    props.append(edges)
    margins=element("w:tblCellMar")
    for side in ("left","right"):
        margins.append(element("w:"+side, w=70, type="dxa"))
    props.append(margins)
    for i, data in enumerate(rows):
        props=tb.rows[i]._tr.get_or_add_trPr()
        if not i:
            props.append(element("w:tblHeader"))
        props.append(element("w:cantSplit"))
        for j, text in enumerate(data):
            c=tb.cell(i,j)
            c.width=Cm(widths[j])
            c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if i==0:
                c._tc.get_or_add_tcPr().append(element("w:shd", fill="E8EFF0"))
            align=Align.RIGHT if j in numeric else Align.CENTER if j in center else Align.LEFT
            p=fmt(c.paragraphs[0],pad,line,pad,align)
            p.paragraph_format.keep_with_next = not i
            run(p,str(text),size,i==0 or (i,j) in highlight,"黑体" if not i else "宋体",
                color="0C5758" if (i,j) in highlight else "111111")
    block(after=0, line=3)
    return tb

def cite(n, names, name, venue, url):
    p = block("参考条目", after=3.4, line=13.7, align=Align.LEFT)
    p.paragraph_format.left_indent=Pt(19)
    p.paragraph_format.tab_stops.add_tab_stop(Pt(19))
    p.paragraph_format.keep_together=True
    p.paragraph_format.first_line_indent=Pt(-19)
    p._p.append(element("w:bookmarkStart", id=1000+n, name=f"ref_{n}"))
    run(p,f"[{n}]\t{names}. ",9.5)
    h = element("w:hyperlink")
    h.set(qn("r:id"), p.part.relate_to(url, RT.HYPERLINK, is_external=True))
    h.append(run(p,name,9.5,color="184A5D")._r)
    p._p.append(h)
    run(p,". "+venue+".",9.5)
    p._p.append(element("w:bookmarkEnd",id=1000+n))

def save():
    """Keep the university's artwork, section margins, header and page fields intact."""
    buf = BytesIO()
    doc.save(buf)
    changed = {"word/document.xml","word/styles.xml","word/_rels/document.xml.rels","[Content_Types].xml"}
    with ZipFile(buf) as new, ZipFile(TEMPLATE) as old, ZipFile(FINAL,"w",ZIP_DEFLATED) as out:
        for part in old.namelist():
            out.writestr(part,(new if part in changed else old).read(part))
        for part in sorted(set(new.namelist())-set(old.namelist())):
            out.writestr(part,new.read(part))
    print(FINAL)
