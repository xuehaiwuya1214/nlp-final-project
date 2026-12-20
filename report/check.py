"""Check course template fidelity, citations, mathematical objects and report numbers."""
from __future__ import annotations
import json
import re
import subprocess
import shutil
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as E
from chart import fmt
from layout import FINAL, ROOT, REPORT, TEMPLATE


def require(ok,detail):
    if not ok:
        raise ValueError(detail)


NS=dict(w="http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        m="http://schemas.openxmlformats.org/officeDocument/2006/math",
        r="http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
        a="http://schemas.openxmlformats.org/drawingml/2006/main",
        s="http://schemas.microsoft.com/office/drawing/2016/SVG/main")


def xml(z, part):
    return E.fromstring(z.read("word/"+part+".xml"))


def signature(e):
    return (e.tag,dict(e.attrib),e.text,[signature(u) for u in e])


def nodes(root,expr):
    return root.xpath(expr,namespaces=NS)


def words(p):
    return "".join(nodes(p,".//w:t/text()"))


def package():
    with ZipFile(TEMPLATE) as src, ZipFile(FINAL) as out:
        require(out.testzip() is None and len(out.namelist())==len(set(out.namelist())),"bad package")
        delta={"[Content_Types].xml","word/document.xml","word/_rels/document.xml.rels","word/styles.xml"}
        require(all(src.read(p)==out.read(p) for p in src.namelist() if p not in delta),"template part changed")
        for part in ("word/_rels/document.xml.rels","[Content_Types].xml"):
            original=[signature(e) for e in E.fromstring(src.read(part))]
            new=[signature(e) for e in E.fromstring(out.read(part))]
            require(all(s in new for s in original),part)
        fixed=list(xml(src,"styles"))
        require([signature(e) for e in fixed]==[signature(e) for e in list(xml(out,"styles"))[:len(fixed)]],
                "modified styles")
        a=nodes(xml(src,"document"),"./w:body")[0]
        b=nodes(xml(out,"document"),"./w:body")[0]
        require(all(signature(a[i])==signature(b[i]) for i in [0,1,2,3,4,5,-1]),"front matter/section")
        require(len(nodes(b,".//w:sectPr"))==1,"new section")
        require(len(nodes(b,".//w:ins|.//w:del|.//w:commentRangeStart"))==0,"markup")
        require(len(nodes(b,".//wp:inline"))==8 and len(nodes(b,".//s:svgBlip"))==6,"illustrations")
        require(all(n.attrib.get("descr") for n in nodes(b,".//wp:inline/wp:docPr")),"missing alt text")
        require(len(nodes(b,'./w:p[w:pPr/w:pStyle[@w:val="正文公式"]]/m:oMath'))==3,"equations")
        cited=set(nodes(b,".//w:hyperlink/@w:anchor"))
        bookmarks=set(nodes(b,".//w:bookmarkStart/@w:name"))
        require(cited=={f"ref_{k}" for k in range(1,12)} and cited<=bookmarks,"citations")
        rels=E.fromstring(out.read("word/_rels/document.xml.rels"))
        links=[s.get("Target") for s in rels if s.get("TargetMode")=="External"]
        require(len(links)==11 and all(k.startswith("https://") for k in links),"reference links")
        text=words(b)
        for term in ["TODO","占位","校验稿","待补","C:\\","D:\\","sk-ws-"]:
            require(term not in text,"temporary content")
        tables=[[[words(c) for c in nodes(r,"./w:tc")] for r in nodes(tab,"./w:tr")] for tab in nodes(b,"./w:tbl")]
        require(len(tables)==8,"table count")
        return tables,text


def numbers(tables,text):
    s=json.loads((ROOT/"results/study/summary.json").read_bytes())
    cases=["students","league","hound"]
    methods=["prior","live","bookworld","evolving","final"]
    for row,c in zip(tables[0][1:],cases,strict=True):
        item=s["inventory"][c]
        vals=[item["paragraphs"],item["roles"],item["locations"],item["origins"]["source"],item["origins"]["adapted"]]
        require(vals==[int(x.replace(",","")) for x in row[1:6]],c)
    for row,a in zip(tables[1][1:],methods,strict=True):
        part=s["generation"][a]["window"]
        require(row[3:]==[f"{part[k]/n:.1f}" for k,n in zip(["calls","input","output"],[9,9000,9000])],
                "usage "+a)
    for table,track,keys in [(tables[2],"script","CF KB CA CR PC IS WQ mean"),
                             (tables[3],"dialogue","VO RE NA mean")]:
        for r,a in zip(table[1:],methods,strict=True):
            b=s["scores"][track]["board"][a]
            require([fmt(b[k]) for k in keys.split()]==r[1:1+len(keys.split())],a+" "+track)
            if track=="dialogue":
                require(r[-1]==f'{s["lengths"][track][a]["mean"]:.0f}',"dialogue length")
    for row,m in zip(tables[4][1:],["shared","projected","addressed"],strict=True):
        d=s["memory"][m]
        values=[d[k] for k in ("speech","mail","correct","both","hidden_exposed")]
        require(row[1:]==[str(k)+"/"+str(n) for k,n in zip(values,(24,24,48,24,24))],"memory")
    for r,a,i in zip(tables[5][1:],["prior","live","final","live","final"],range(5),strict=True):
        trace=(s if i<3 else s["continuation"])["long"][a]
        expected=[str(trace["total"][k])+"/9" for k in ("reached","submitted","correct")]
        expected.extend(str(trace["by_case"][c]["correct"])+"/3" for c in cases)
        require(r[1:]==expected,"completion")
    for row,a in zip(tables[6][1:],methods,strict=True):
        expected=[fmt(s["scores"][t]["by_case"][c][a]["mean"]) for c in cases for t in ["script","dialogue"]]
        require(row[1:]==expected,"by novel")
    from chart import signed
    for row,a in zip(tables[7][1:],methods[:-1],strict=True):
        expected=[signed(s["scores"][t]["direct"][a][p]["mean"])
                  for t in ("script","dialogue") for p in ("ours_first","ours_second","delta")]
        require(row[1:]==expected,"by position")
    require(s["judge"]["reviews"]==432 and len(s["gates"])==27,"study incomplete")
    require(all(f"{v}" in text for v in [s["audience"]["lines"],s["agency"]["final"]["steps"]]),"numbers")


def pdf():
    path=FINAL.with_suffix(".pdf")
    require(path.exists() and path.stat().st_mtime>=FINAL.stat().st_mtime,"stale PDF")
    if not shutil.which("pdftotext"):
        print("No pdftotext, skipping pagination cross-check")
        return
    raw=subprocess.check_output(["pdftotext","-layout",str(path),"-"]).decode("utf-8")
    pages=[re.sub(r"\s+","",p) for p in raw.split("\f") if p.strip()]
    starts=["面向交互式小说世界","2相关工作","4方法","4.3从角色","4.5从当前","5实验设计",
            "6实验结果","6.2角色","6.4跨地点","7轨迹分析","7.5跨题材","附录A"]
    require(len(pages)==len(starts),f"unexpected page count: {len(pages)}")
    for i,(page,title) in enumerate(zip(pages,starts),1):
        require(title in page and f"第{i}页共{len(starts)}页" in page, f"page {i}")
        require("�" not in page and "排版校验" not in page,"rendering")
    print(len(pages),"numbered pages, fresh PDF")


if __name__=="__main__":
    tables,text=package()
    numbers(tables,text)
    print("Template preserved, 11 sources, 3 display equations, 8 images, 8 tables verified.")
    pdf()
