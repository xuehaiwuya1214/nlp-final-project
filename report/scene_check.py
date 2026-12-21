"""Verify school template, editable tables, comparison counts and physical pages."""
from collections import Counter
import json
import re
import shutil
import subprocess
from zipfile import ZipFile

import check
from check import require, nodes, xml
from layout import ROOT, REPORT

FINAL=REPORT/"贝克街案卷-场景调度版.docx"
T=ROOT/"results/tempo"
CASES=["students","league","hound"]


def check_counts(s,body):
    totals=Counter()
    for f in (T/"blocks").glob("*.json"):
        b=json.loads(f.read_bytes())
        for name,r in b["reviews"].items():
            kind=name.split("/")[0]
            if kind=="fresh" and set(r["order"]) & {"relay","scene"}:
                kind="development"
            totals[kind]+=1
        for src in ("reader","symmetric"):
            totals["reader"]+=len(b[src]["reviews"])
    require(totals==dict(fresh=162,development=60,reader=90,horizon=6,archive=36),"review group sizes")
    require(sum(totals.values())==s["reviews"],"total review mismatch")
    for msg in ["162 份评阅","新增的 60 份","分段实验的 36 份","旁白实验的 90 份","18 步实验的 6 份","共 354 份"]:
        require(msg in body,msg)
    require([len(json.loads((T/"blocks"/f"students{i}.json").read_bytes())["intervention"]["extra_testimony"])
             for i in (1,2,3)]==[3,1,2],"intervention")
    require("3、1、2 条位置证词" in body,"witness numbers")
    for key,run in (("final",160),("coupled",89)):
        require(s["main"]["window"]["totals"][key]["steps"]==run and str(run)+" 步" in body,"window size")


def check_tables(t):
    s=json.loads((ROOT/"results/study/summary.json").read_bytes())
    u=json.loads((T/"summary.json").read_bytes())
    dims="CF KB CA CR PC IS WQ".split()
    arms=["final","coupled","evolving"]

    def expect(n,rows,subset=slice(1,None)):
        raw=[row[subset] for row in t[n-1][1:]]
        expected=[[str(v) for v in row] for row in rows]
        require(raw==expected,f"table {n}\n{raw}\n{expected}")
    def signed(x):
        return (f"{x:+.2f}" if abs(x)>.004 else "0.00").replace("-","−")
    def rated(src,k,keys):
        v=src["script"]["board"][k]
        return [f"{v[f]:.2f}"for f in keys]+[f'{src["dialogue"]["board"][k]["mean"]:.2f}']
    inventory=[s["inventory"][c] for c in CASES]
    expect(1,[[f'{r["paragraphs"]:,}',r["roles"],r["locations"],r["origins"]["source"],r["origins"]["adapted"]]
              for r in inventory],slice(1,6))
    expect(2,[rated(s["scores"],a,"KB CA PC IS mean".split()) for a in ["prior","live","bookworld","evolving","final"]])
    expect(3,[[str(z[k])+"/"+str(n)for k,n in zip(("speech","mail","correct","both","hidden_exposed"),(24,24,48,24,24))]
              for z in [s["memory"][a]for a in ("shared","projected","addressed")]])
    v=u["main"]
    expect(4,[rated(v,a,dims+["mean"]) for a in arms])
    m=v["matched"]["totals"]
    expect(5,[["/".join(str(m[a][k]) for k in keys) for a in arms[:2]] for keys in
              (["npc"],["initiatives"],["answered","questions"],["uptake","shared"],["records"],["calls"])],slice(1,3))
    d=[v["script"]["pairs"]["coupled-final"],u["reader"]["pairs"]["coupled"],
       u["symmetric"]["control"],u["symmetric"]["contrast"],u["horizon"]]
    expect(6,[[sum(z["PC"]["wtl"])]+[signed(z[k]["delta"])for k in ("PC","CA","WQ")]+
              [" / ".join(map(str,z["PC"]["wtl"]))]for z in d])
    pairs=[(q,k)for q,k in [("script",k)for k in dims]+[("dialogue","mean"),("volume","mean")]]
    expect(7,[[signed(v[q]["pairs"]["coupled-final"][k]["by_case"][c])for q,k in pairs]for c in CASES])
    expect(8,[[f'{v["profile"][a][k]:.1f}'for k in ("script_chars","dialogue_chars","volume_chars","volume_lines","calls")]+
              [f'{v["volume"]["board"][a]["mean"]:.2f}'] for a in arms])
    return u


def pages():
    pdf=FINAL.with_suffix(".pdf")
    require(pdf.stat().st_mtime>=FINAL.stat().st_mtime,"outdated PDF")
    if not shutil.which("pdftotext"):
        print("Install pdftotext for PDF checks")
        return
    raw=subprocess.check_output(["pdftotext","-layout","-enc","UTF-8",str(pdf),"-"]).decode("utf8")
    parts=[re.sub(r"\s","",p)for p in raw.split("\f") if p.strip()]
    heads=["面向交互式小说的多智能体系统设计与场景调度","2研究动机","3任务定义","4系统方法","4.3从一次行动","5实验设计",
           "6实验结果","6.4场景调度","6.5一次查验","6.6阅读篇幅","8跨题材应用","附录A"]
    require(len(parts)==len(heads),f"page count {len(parts)}")
    for i,(title,p) in enumerate(zip(heads,parts),1):
        require(title in p and f"第{i}页共12页" in p and "�" not in p,f"bad page {i}")
    require(all(s in parts[-1] for s in ("新增的60份","共354份","results/tempo/index.html")),"old appendix")
    print("12 numbered pages verified.")


if __name__=="__main__":
    check.FINAL=FINAL
    tables,body=check.package()
    check_counts(check_tables(tables),body)
    with ZipFile(FINAL) as pkg:
        require(len(nodes(xml(pkg,"document"),'./w:body/w:p[w:pPr/w:pStyle[@w:val="图表标题"]]'))==15,"caption count")
        for i,key in enumerate(("turn-motive","evidence","turn-model","itinerary","turn-effect","turn-pattern"),1):
            require(pkg.read(f"word/media/plot_{i}.svg")== (REPORT/"figures"/(key+".svg")).read_bytes(),"illustration mismatch")
    print("Template, 11 references, six SVG figures, two screenshots, three equations and eight data tables verified.")
    pages()
