// Optional end-to-end test. No external requests or personal Chrome profile.
"use strict";
const path = require("node:path");
const fs = require("node:fs");
const {spawn} = require("node:child_process");
const assert = require("node:assert/strict");
const pw = require("playwright");
const root = path.resolve(__dirname, "..");
const routes = require("../experiments/player-routes.json");
const playback = { students: "return1", league: "stage04", hound: "stage06" };
const out = path.join(root, "runs", "ui");
fs.mkdirSync(out, {recursive: true});
const srv = spawn(process.argv[2] || "python", ["-B", "-X", "utf8", "server.py", "--port", "0"],
  {cwd:root, windowsHide:true, stdio:["ignore","pipe","inherit"]});
let browser;

async function test() {
  const address = await new Promise((resolve, reject) => {
    srv.stdout.once("data", buf => resolve(buf.toString().match(/http:\/\/127.0.0.1:\d+\//)[0]));
    srv.on("error", reject);
    srv.once("exit", () => reject(new Error("Cannot launch web demo")));
  });
  browser = await pw.chromium.launch({headless:true, channel:process.env.TEST_CHROME || "chrome",
    args:["--disable-background-networking", "--no-first-run"]});
  for (const [name, width, height] of [["students",1440,900], ["league",1280,720], ["hound",390,844]]) {
    const page = await browser.newPage({viewport:{width,height}, reducedMotion:"reduce"});
    page.setDefaultTimeout(8500);
    const errors = [];
    page.on("pageerror", err => errors.push(String(err)));
    page.on("response", r => {if (!r.ok()) errors.push([r.status(),r.url()]);});
    await page.goto(address);
    const select = page.locator("#case-" + name);
    await select.waitFor();
    if (name === "students") await page.screenshot({path:path.join(out,"home.png")});
    await select.click();
    await page.locator("#intent").waitFor();
    await page.waitForTimeout(450);
    await page.screenshot({path:path.join(out,name+".png")});
    const next = () => page.waitForResponse(r => r.url().endsWith("/api/step"));
    async function act(label, submit=false) {
      const response=next();
      if (label.startsWith("!")) {
        await page.locator("#intent").fill(label.slice(1));
        await page.locator("#intent").press("Enter");
      } else {
        if (!await page.locator("#actions").isVisible()) await page.locator("#more").click();
        await page.locator("#choices button").filter({hasText:label}).first().click();
        if (submit) await page.locator("#proceed").click();
      }
      const data = await (await response).json();
      assert(!data.error, data.error);
      if (!data.done) assert.deepEqual(data.review, []);
      await page.locator("#book").isEnabled();
      return data;
    }
    for (const scenario of Object.keys(routes).filter(k => routes[k].case === name &&
        (process.env.ALL_ROUTES === "1" || k === name || k === "league-public" || k === "hound-letter"))) {
      const {commands: route, turns} = routes[scenario];
      let last;
      for (let i=0;i<route.length;i++) {
        const cmd = route[i];
        last=await act(cmd.startsWith("#") ? cmd.slice(1) : "!" + cmd, i===route.length-1);
        if (scenario === "hound" && i === 31) {
          await page.reload();
          await page.locator("#intent").waitFor();
          assert.equal(await page.evaluate(() => game.turn), last.turn);
        }
      }
      assert.equal(last.turn, turns);
      assert.equal(last.outcome, scenario === "hound-delay" ? "查明原委，亨利受伤" : "推断成立");
      console.log(scenario, last.turn, last.time, last.outcome);
      assert(last.done);
      await page.locator("#review").click();
      if (scenario === "league-public") assert.match(await page.locator("#events").innerText(), /取消原定会合/);
      if (scenario === "hound-letter") assert.match(await page.locator("#events").innerText(), /拉到门后/);
      await page.locator("#retrospect .close").click();
      await page.locator("#replay").click();
      await page.locator("#proceed").click();
      await page.locator("#intent").waitFor();
    }
    await page.locator("#book").click();
    if (await page.locator("#watch").isVisible()) {
      const response=next();
      await page.locator("#watch").click();
      await page.locator("#proceed").click();
      await page.locator("#pause").click();
      const replay=await (await response).json();
      assert(replay.replay && replay.rev===1 && !replay.online && replay.playback===playback[name]);
      await page.locator("#intent").waitFor();
      await page.locator("#book").click();
      const hint=next();
      await page.locator("#hint").click();
      assert((await (await hint).json()).replay);
      await page.locator("#book").click();
      const step=next();
      await page.locator("#step").click();
      assert((await (await step).json()).replay);
    } else {
      await page.locator("#notebook .close").click();
    }
    const view=await act("!我怀疑有人说谎");
    assert(!view.replay && view.notes.some(n=>n.kind==="推测"));
    await page.reload();
    await page.locator("#intent").waitFor();
    assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
    await page.locator("#book").click();
    assert.match(await page.locator("#notes").innerText(), /有人说谎/);
    assert.deepEqual(errors, []);
    console.log(name, "OK", width, height, "rev",view.rev);
    await page.close();
  }
}
test().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{
  if(browser) await browser.close();
  srv.kill();
});
