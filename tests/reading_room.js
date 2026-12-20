// Optional end-to-end checks for the self-contained study viewer.
"use strict";
const {chromium} = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const preview = process.argv.includes("--preview");
const folder = path.resolve(__dirname, "..");
const photos = path.join(folder, "runs", "room");
const file = pathToFileURL(path.join(folder,preview?"runs":"results","study","index.html")).href;
(async()=>{
  const browser = await chromium.launch({channel:process.env.TEST_CHROME||"chrome", headless:true});
  try {
    fs.mkdirSync(photos,{recursive:true});
    for(const width of [1280,385]){
      const page=await browser.newPage({viewport:{width,height:851},offline:true});
      const problems=[];
      page.on("pageerror",e=>problems.push(String(e)));
      page.on("request",r=>{if (r.url()!==file)problems.push("Unexpected external request")});
      const shot=async label=>{
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),label+" overflows");
        if(process.argv.includes("--photos"))await page.screenshot({path:path.join(photos,label+"-"+width+".png"),fullPage:true});
      };
      const select=(name,v)=>page.locator('select[aria-label="'+name+'"]').selectOption(v);
      const click=t=>page.getByRole("button",{name:t,exact:true}).click({timeout:3500});
      await page.goto(file);
      await page.waitForTimeout(70);
      assert.deepEqual(problems,[]);
      assert.equal(await page.locator("tbody tr").count(),5);
      await shot("board");
      await click("对白");
      await select("汇总范围","hound");
      await click("核对本项评分 →");
      await click("回应质量");
      assert.equal(await page.locator(".selected").count(),2);
      assert.equal(await page.locator(".reason").count(),2);
      await shot("reason");
      const n=await page.locator("select[aria-label=A]").inputValue();
      await click("交换顺序");
      assert.equal(await page.locator("select[aria-label=B]").inputValue(),n);
      await click("等字数对白");
      await select("A","prior");
      await select("B","live");
      await click("剧本");
      await select("A","evolving");
      await select("B","bookworld");
      if (!preview)await select("开局","3");
      await page.waitForTimeout(80);
      assert.equal(await page.locator(".selected").count(),2);
      assert(await page.evaluate(()=>Array.from(document.querySelectorAll(".selected")).every(n=>{
        const t=n.getBoundingClientRect(),s=n.parentElement.getBoundingClientRect();return t.top<s.bottom&&t.bottom>s.top;
      })));
      await shot("script");
      await click("长程轨迹");
      await select("作品","students");await select("开局","1");
      assert.equal(await page.locator(".track button").count()>=40,true);
      await page.locator(".track button").nth(26).click();
      assert((await page.locator(".details").innerText()).includes("第 25 步"));
      await click("下一步 →");
      assert((await page.locator("#progress").textContent()).includes("28"));
      await shot("path");
      if(!preview){
        await page.locator(".track button").nth(40).click();
        assert((await page.locator("#progress").textContent()).includes("续跑"));
      }
      for(const agent of ["prior","live","final"]){
        await select("版本",agent);
        await page.locator(".track button").last().click();
        assert(await page.getByText("下一步 →",{exact:true}).isDisabled());
      }
      await select("作品","hound");
      await page.locator(".track button").nth(16).click();
      assert.match(await page.locator(".details").innerText(), /斯台普顿的一次发言因两次措辞均未通过核验/);
      await shot("withheld");
      await click("方法比较");
      await click("等字数对白");
      assert.equal(await page.locator("tbody tr").count(),4);
      if(!preview){
        await page.locator("summary").first().click();
        await click("§ 7.3　被撤下的发言");
        assert.match(await page.locator(".details").innerText(),/E174/);
        await click("机制检验");
        const samples=[["收话人","约定",24],["证据来源","替换的前提",24],["撤销配合","交涉",24],
                       ["路线执行","异地目标",6],["剧院换节目","通知",3]];
        for (const [i,[label,menu,count]] of samples.entries()){
          await click(label);
          const chooser=page.locator(".filters select");
          assert.equal(await chooser.getAttribute("aria-label"),menu);
          const ids=await chooser.locator("option").evaluateAll(ns=>ns.map(n=>n.value));
          assert.equal(ids.length,count);
          if(i===0){
            assert.equal(await page.locator(".wrong").count(),1);
            assert.equal(await page.locator(".cards small").count(),1);
            assert.equal(await page.locator(".cards .panel").nth(1).locator("small").count(),0);
          }
          if(i===4)assert.equal(await page.locator(".key").count(),2);
          await shot("probe"+i);
          const ok=await page.evaluate(values=>{
            for (const v of values){
              const el=document.querySelector(".filters select");
              el.value=v;el.dispatchEvent(new Event("change"));
              if(document.querySelectorAll(".cards .panel").length!==2 ||
                 /undefined|NaN/.test(document.querySelector("#work").textContent) ||
                 document.documentElement.scrollWidth>window.innerWidth)return v;
            }
            return "ok";
          },ids);
          assert.equal(ok,"ok",label+" rendering");
          if(i===2||i===3){
            await click("查看原始行动 →");
            assert.equal(await page.locator(".track .sel").count(),1);
            await click("机制检验");
          }
        }
      }
      assert.deepEqual(problems,[]);
      await page.close();
      console.log("offline reader: ok at",width);
    }
  } finally {await browser.close();}
})().catch(err=>{console.error(err); process.exitCode=1});
