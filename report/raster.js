// Render vector charts in Chromium at 4x for the Office PNG fallback.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");
const folder = path.join(__dirname,"figures");
(async()=>{
  const browser=await chromium.launch({headless:true,channel:process.env.TEST_CHROME||"chrome",
    args:["--disable-background-networking","--no-first-run"]});
  try {
    let files=process.argv.slice(2);
    if (!files.length) files=fs.readdirSync(folder).filter(f=>f.endsWith(".svg")).map(f=>f.slice(0,-4));
    for(const name of files){
      const file=path.join(folder,name+".svg");
      const url=pathToFileURL(file).href;
      for (const scale of [1,4]){
        const page=await browser.newPage({viewport:{width:900,height:940},deviceScaleFactor:scale});
        await page.goto(url);
        await page.evaluate(()=>document.fonts.ready);
        const geom=await page.evaluate(()=>{
          const view=document.documentElement.getBoundingClientRect();
          const bounds=[];
          for (const text of document.getElementsByTagName("text")){
            const rect=text.getBoundingClientRect();
            if(rect.left<-1 || rect.right>view.width+1 || rect.top<-1 || rect.bottom>view.height+1){
              throw Error(text.textContent+" outside chart");
            }
            for(const old of bounds){
              if(Math.min(old.right,rect.right)-Math.max(old.left,rect.left)>3 &&
                 Math.min(old.bottom,rect.bottom)-Math.max(old.top,rect.top)>3){
                throw Error("overlap: "+old.s+" / "+text.textContent);
              }
            }
            bounds.push({left:rect.left,right:rect.right,top:rect.top,bottom:rect.bottom,s:text.textContent});
          }
          return {width:view.width,height:view.height,x:0,y:0};
        });
        const dst=scale===1?path.join(folder,"../../runs/paper"):folder;
        fs.mkdirSync(dst,{recursive:true});
        await page.screenshot({path:path.join(dst,name+".png"),clip:geom});
        if(scale===1)console.log(name,geom.width,geom.height);
        await page.close();
      }
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
