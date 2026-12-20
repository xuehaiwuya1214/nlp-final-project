// Verify the offline report by comparing DOM text to the independent JSON files.
"use strict";
const path=require("node:path");
const fs=require("node:fs");
const assert=require("node:assert/strict");
const {pathToFileURL}=require("node:url");
const pw=require("playwright");
const root=path.resolve(__dirname,"..");
const file=process.argv[2] || "results/index.html";
const out=path.join(root,"runs","ui");
fs.mkdirSync(out,{recursive:true});
async function main(){
  const browser=await pw.chromium.launch({headless:true,channel:process.env.TEST_CHROME || "chrome",
    args:["--disable-background-networking","--no-first-run"]});
  try{
    for(const [width,height] of [[1440,940],[390,844]]){
      const page=await browser.newPage({viewport:{width,height},offline:true});
      const errors=[];
      page.on("pageerror",e=>errors.push(String(e)));
      page.on("request",r=>{if(!r.url().startsWith("file:"))errors.push(r.url());});
      await page.goto(pathToFileURL(path.resolve(root,file)).href);
      await page.screenshot({path:path.join(out,"reader-"+width+".png")});
      const views=await page.locator("#run option").evaluateAll(rows=>rows.map(x=>x.value));
      if(!process.argv[2])assert.deepEqual(views,["trial03","trial02","trial01"]);
      let n=0;
      for(const run of views){
        await page.selectOption("#run",run);
        for(const c of ["students","league","hound"]){
          const item=JSON.parse(fs.readFileSync(path.join(root,"results",run,c+".json"),"utf8"));
          const count=await page.evaluate(({c,item})=>{
            const $=s=>document.querySelector(s);
            $('#cases [data-id="'+c+'"]').click();
            let n=0;
            for(const track of ["script","dialogue"]){
              $('#track [data-id="'+track+'"]').click();
              item.reviews[track].forEach(({order,scores},pos)=>{
                $('#orders [data-id="'+pos+'"]').click();
                for(const key of Object.keys(scores.A)){
                  $('#dims [data-key="'+key+'"]').click();
                  ["baker","bookworld"].forEach((m,side)=>{
                    const [rating,id,why]=scores["AB"[order.indexOf(m)]][key];
                    const card=$("#evidenceCards").children[side];
                    const sample=item.samples[track][m][Number(id)-1];
                    if(card.querySelector("big").textContent!==rating+" / 5" ||
                       card.querySelector("p").textContent!==why ||
                       card.querySelector("blockquote").textContent!==sample ||
                       !$("#passages").children[side].querySelector(".mark").textContent.endsWith(sample)){
                      throw new Error([c,track,pos,key,m].join("/"));
                    }
                    n++;
                  });
                }
              });
            }
            $("#jump").click();
            if(!$("#all").open || document.body.scrollWidth>innerWidth)throw new Error("overflow or missing evidence");
            $("#all").open=false;
            return n;
          },{c,item});
          n+=count;
        }
      }
      assert.equal(n,views.length*120);
      assert.deepEqual(errors,[]);
      console.log(width,n,"rendered judgements verified offline");
      await page.close();
    }
  } finally {await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
