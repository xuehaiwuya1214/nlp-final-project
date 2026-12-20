// Capture the unmodified game UI using already recorded model responses.
// This optional authoring step needs the local study tape. Pre-rendered
// images are kept with the paper, so rebuilding the paper needs no tape.
"use strict";
const path = require("node:path");
const fs = require("node:fs");
const {spawn} = require("node:child_process");
const {chromium} = require("playwright");
const assert = require("node:assert/strict");

async function capture() {
  const root = path.resolve(__dirname, "..");
  const out = path.join(__dirname, "figures");
  fs.mkdirSync(out, {recursive:true});
  const script = [
    "from server import Server",
    "from experiments.study.common import read, ROOT",
    "tape=read(ROOT/'series1/final/students/tape.json')['calls']",
    "def playback(prompt, packet, tag, **opts):",
    "    return tape[tag.rsplit('/',2)[-2]]",
    "with Server(0,ask=playback) as s:",
    "    print(f'http://127.0.0.1:{s.server_port}/',flush=True)",
    "    s.serve_forever()",
  ].join("\n");
  const srv = spawn(process.argv[2] || "python", ["-B","-X","utf8","-c",script],
      {cwd:root, windowsHide:true, stdio:["ignore","pipe","inherit"]});
  const browser = await chromium.launch({headless:true,channel:process.env.TEST_CHROME||"chrome",
    args:["--disable-background-networking","--no-first-run"]});
  try {
    const url = await new Promise((resolve,reject) => {
      srv.stdout.once("data",b=>resolve(b.toString().trim()));
      srv.once("exit",()=>reject(new Error("loopback unavailable")));
      srv.once("error",reject);
    });
    const page = await browser.newPage({viewport:{width:820,height:574},
        deviceScaleFactor:2,reducedMotion:"reduce"});
    page.setDefaultTimeout(9000);
    const snap = async k=>{
      await page.evaluate(()=>document.fonts.ready);
      await page.waitForTimeout(550);
      assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
      await page.screenshot({path:path.join(out,k+".png")});
    };
    await page.goto(url);
    await page.locator("#case-students").waitFor();
    await snap("welcome");
    await page.locator("#case-students").click();
    await page.locator("#intent").waitFor();
    await page.locator("#book").click();
    const [response] = await Promise.all([
      page.waitForResponse(r=>r.url().endsWith("/api/step")),
      page.locator("#step").click()
    ]);
    const view = await response.json();
    assert(view.turn===1 && view.story.some(x=>x.text.includes("照原样摆出来")));
    await page.locator("#intent").waitFor();
    await snap("reading");
    console.log(view.turn,view.calls,"archived requests rendered");
  } finally {
    srv.kill();
    await browser.close();
  }
}
capture().catch(e=>{console.error(e);process.exitCode=1});
