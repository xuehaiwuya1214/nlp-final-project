// Open the distributed HTML locally. No server, funding or API credentials.
"use strict";
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { pathToFileURL } = require("node:url");
const path = require("node:path");
const fs = require("node:fs");
const root = path.resolve(__dirname, "../..");
const base = path.join(root, "runs/paper");
fs.mkdirSync(base, {recursive:true});
(async()=>{
 const browser=await chromium.launch({headless:true,channel:process.env.TEST_CHROME||"chrome",args:["--disable-background-networking","--no-first-run"]});
 try{
  const p=await browser.newPage({viewport:{width:1430,height:1020}});
  const issues=[];
  p.on("pageerror",err=>issues.push(err.message));
  p.on("request",r=>{if(!r.url().startsWith("file:"))issues.push(r.url())});
  await p.goto(pathToFileURL(path.join(root,"results/tempo/index.html")).href);
  await p.screenshot({path:path.join(base,"reader-desktop.png"),fullPage:true});
  const result=await p.evaluate(()=>{
    let count=0, rows=0, citations=0;
    function must(v,m){if(!v)throw Error(m)}
    const change=(id,value)=>{const f=document.getElementById(id);f.value=value;f.dispatchEvent(new Event("change"))};
    const values=id=>[...document.getElementById(id).options].map(o=>o.value);
    const DB=JSON.parse(document.getElementById("bundle").textContent);
    for(const work of values("case")){
      change("case",work);
      for(const rep of values("rep")){
        change("rep",rep);
        const modes=DB.data[work+rep].modes;
        must(values("mode").length===Object.keys(modes).length,"mode coverage");
        for(const mode of values("mode")){
          change("mode",mode);
          must(values("pair").length===Object.keys(modes[mode]).length,"pair coverage");
          for(const pair of values("pair")){
            change("pair",pair);
            const item=modes[mode][pair];
            const keys=Object.keys(item.ratings[item.arms[0]][item.arms[0]]);
            for(const [idx,id] of ["ab","ba"].entries()){
              document.getElementById(id).click();
              count++;
              for(const [i,k] of keys.entries()){
                document.querySelectorAll("#dims button")[i].click();
                const a=[...document.querySelectorAll("article")];
                must(a.length===2,"missing side");
                a.forEach((side,j)=>{
                  const arm=item.arms[j];
                  const [score,n,why]=item.ratings[item.arms[idx]][arm][k];
                  must(side.querySelector(".assess").textContent.endsWith(why),"wrong comment");
                  must(side.querySelector(".tagbar").textContent.includes("得 "+score+" 分"),"wrong score");
                  const hit=side.querySelector(".picked");
                  must(hit && hit.lastChild.textContent===DB.texts[item.lines[arm]][n-1],"citation mismatch");
                  const box=side.querySelector(".scroller");
                  must(hit.offsetTop<box.scrollTop+box.clientHeight&&hit.offsetTop+hit.offsetHeight>=box.scrollTop,"jump");
                  citations++;
                  if(i===0)rows+=side.querySelectorAll("li").length;
                });
              }
            }
          }
        }
      }
    }
    return {count,rows,citations};
  });
  assert.equal(result.count,354);
  for(const key of ["slips","lamp","moor"]){
    await p.click("#"+key);
    assert.equal(await p.locator(".example").count(),1);
    if(key==="slips"){
      assert.match(await p.locator("#calls").textContent(),/demonstrate/);
      assert.match(await p.locator("#experiment").textContent(),/3 条位置证词/);
    }
  }
  for(const w of [1024,768,390,330]){
    await p.setViewportSize({width:w,height:850});
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"overflow "+w);
    if(w===390)await p.screenshot({path:path.join(base,"reader-mobile.png"),fullPage:true});
  }
  assert.deepEqual(issues,[]);
  console.log("Reader OK",result);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
