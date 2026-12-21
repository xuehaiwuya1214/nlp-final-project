"use strict";
// No inference. Validate every reading dimension, swapped judgment and highlighted row.
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const {pathToFileURL}=require("node:url");
const path=require("node:path"), fs=require("node:fs");
const root=path.resolve(__dirname,"../.."), out=path.join(root,"runs/hybrid-browser");
fs.mkdirSync(out,{recursive:true});
(async()=>{
 const browser=await chromium.launch({channel:process.env.TEST_CHROME||"chrome",headless:true,args:["--disable-background-networking","--no-first-run"]});
 try{
  const page=await browser.newPage({viewport:{width:1450,height:950}});
  const errors=[];
  page.on("request",r=>{if(!r.url().startsWith("file:")) errors.push(r.url())});
  page.on("pageerror",err=>errors.push(err.message));
  await page.goto(pathToFileURL(path.join(root,"results/hybrid/index.html")).href);
  await page.screenshot({path:path.join(out,"desktop.png"),fullPage:true});
  const result=await page.evaluate(()=>{
    const $=id=>document.getElementById(id);
    const spec=JSON.parse($("data").textContent);
    const select=(node,key)=>{node.value=key;node.dispatchEvent(new Event("change"))};
    const must=(ok,msg)=>{if(!ok)throw Error(msg)};
    let quotes=0, swaps=0, expected=0, actions=0;
    for(const [ci,c] of spec.cases.entries()){
      $("books").children[ci].click();
      const width=c.timeline.final.length;
      must($("storytitle").textContent.includes(c.title),"wrong timeline");
      $("incoming").click();
      for(const [ai,a] of spec.arms.entries()){
        const all=spec.cases.flatMap(b=>b.timeline[a].slice(0,spec.horizon||width));
        must($("coverage").textContent.includes(all.filter(r=>r.incoming).length+"/"+all.length+" 步"),"coverage totals");
        for(const [s,r] of c.timeline[a].entries()){
          const b=$("plot").querySelectorAll("button")[ai*width+s];
          must(b.textContent===String(r.incoming||"–")&&b.dataset.audio===(r.incoming?"heard":"silent"),"audience filter");
        }
      }
      $("incoming").click();
      for(let s=0;s<width;s++){
        const column=s%3;
        $("plot").querySelectorAll("button")[column*width+s].click();
        must($("now").textContent==="第 "+(s+1)+" 步","wrong step");
        must($("prev").disabled===(s===0)&&$("next").disabled===(s===width-1),"bad boundary");
        for(const [i,a] of spec.arms.entries()){
          const rec=c.timeline[a][s],panel=$("storylines").children[i];
          const cell=$("plot").querySelectorAll("button")[i*width+s];
          must(cell.getAttribute("aria-pressed")==="true","unselected action");
          must(cell.dataset.audio===(rec.heard?"heard":rec.other?"other":"silent"),"visibility");
          must(panel.querySelector("small").textContent.includes("调用 "+rec.calls),"call count");
          must(Array.from(panel.querySelectorAll("p"),x=>x.textContent).join("|")===rec.text.join("|"),"action script");
          actions++;
        }
      }
      if(width>1){$("prev").click();must(!$("next").disabled,"navigation");$("next").click()}
      for(const [vi,key] of spec.views.entries()){
        $("views").children[vi].click();
        const data=c.scenes[key],dims=Object.keys(spec.board[key].final).filter(k=>k!=="mean");
        expected+=dims.length*12;
        must($("board").rows.length===4,"missing comparison");
        for(const dim of dims){
          select($("dim"),dim);
          must($("reason").textContent===spec.rubric[dim],"wrong rubric");
          for(const [ai,a] of spec.arms.entries()){
            const item=$("grid").children[ai], choice=item.querySelector("select");
            must(choice.options.length===4,"bad permutation count");
            for(const [ji,j] of data.judgments[a].entries()){
              select(choice,String(ji));
              const [score,num,note]=j.scores[dim], got=item.querySelector("li.current");
              must(item.querySelector(".note").textContent.includes(note),"comment mismatch");
              must(item.querySelector(".note button").textContent.startsWith(score+" 分"),"score mismatch");
              must(got.lastChild.textContent===data.text[a][+num-1],"text mismatch");
              must(+got.firstChild.textContent===+num,"citation mismatch");
              if(dim===dims[0]) swaps++;
              quotes++;
            }
          }
        }
      }
    }
    must(quotes===expected&&swaps===spec.n*2,"lost records");
    return {reviews:spec.n,quotes,actions};
  });
  await page.locator("#story").screenshot({path:path.join(out,"timeline.png")});
  for (const width of [390,720,980,1370]){
   await page.setViewportSize({width,height:860});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),"page overflow");
   if(width===390)await page.screenshot({path:path.join(out,"mobile.png")});
  }
  assert.deepEqual(errors,[]);
  console.log("Browser verified",result);
 } finally {await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
