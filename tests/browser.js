// No paid calls. Exercise real tape playback and live controls with a test double.
"use strict";
const path = require("node:path");
const fs = require("node:fs");
const {spawn} = require("node:child_process");
const assert = require("node:assert/strict");
const pw = require("playwright");
const root = path.resolve(__dirname, "..");
const playback = { students: "return1", league: "stage04", hound: "stage06" };
const out = path.join(root, "runs", "ui");
fs.mkdirSync(out, { recursive:true });

async function testMode(browser, live) {
  const fixture = [
    "from server import Server",
    "from tests.test_server import browser_fixture",
    "with Server(0, ask=browser_fixture) as srv:",
    "    print(f'http://127.0.0.1:{srv.server_port}/', flush=True)",
    "    srv.serve_forever()",
  ].join("\n");
  const args = live ? ["-c", fixture] : ["server.py", "--port", "0", "--offline"];
  const srv = spawn(process.argv[2] || "python", ["-B", "-X", "utf8", ...args],
    {cwd:root, windowsHide:true, stdio:["ignore","pipe","inherit"]});
  try {
    const address = await new Promise((resolve, reject) => {
      srv.stdout.once("data", buf => resolve(buf.toString().match(/http:\/\/127.0.0.1:\d+\//)[0]));
      srv.on("error", reject);
      srv.once("exit", () => reject(new Error("Cannot launch web demo")));
    });
    for (const [name, width, height] of [["students",1440,900], ["league",1280,720], ["hound",390,844]]) {
      const page = await browser.newPage({viewport:{width,height}, reducedMotion:"reduce"});
      page.setDefaultTimeout(8500);
      const errors = [];
      page.on("pageerror", err => errors.push(String(err)));
      page.on("response", r => {
        if (!r.ok() && !(live && r.status() === 503 && r.url().endsWith("/api/step"))) {
          errors.push([r.status(),r.url()]);
        }
      });
      const next = () => page.waitForResponse(r => r.url().endsWith("/api/step"));
      const screen = async tag => {
        await page.waitForTimeout(400);
        assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
        await page.screenshot({path:path.join(out,tag+".png")});
      };
      await page.goto(address);
      const select = page.locator("#case-" + name);
      await select.waitFor();
      assert.match(await page.locator("#welcome").innerText(), live ? /实时/ : /回放/);
      if (name === "students") await screen(live ? "home" : "archive-home");
      await select.click();
      let session;
      if (live) {
        await page.locator("#intent").waitFor();
        await screen(name);
        assert(!await page.locator("#archive").isVisible());
        session = await page.evaluate(() => game.id);
        const note = next();
        await page.locator("#intent").fill("我怀疑有人说谎");
        await page.locator("#intent").press("Enter");
        let view = await (await note).json();
        assert(view.online && !view.replay && view.notes.some(n=>n.kind==="推测"));
        if (name === "league") {
          // Delegate one step, start autonomous play, then take back the same case.
          await page.locator("#book").click();
          const first = next();
          await page.locator("#step").click();
          await page.locator("#turn-status").filter({ hasText:"角色正在决定行动" }).waitFor();
          view = await (await first).json();
          assert(view.id === session && view.turn === 1 && view.calls > 0);
          const second = next();
          await page.locator("#delegate").click();
          await page.locator("#proceed").click();
          await page.locator("#pause").click();
          view = await (await second).json();
          assert(view.id === session && view.turn === 2);
          await page.locator("#intent").waitFor();
          await page.locator("#more").click();
          const manual = next();
          await page.locator("#choices button").filter({hasText:"衣袖"}).first().click();
          view = await (await manual).json();
          assert(view.id === session && view.turn === 3);
          await page.locator("#book").click();
          assert.match(await page.locator("#model-counts").innerText(), /[1-9]/);
          await page.locator("#model-counts").click();
          assert.doesNotMatch(await page.locator("#model-voices").innerText(), /undefined/);
          assert.match(await page.locator("#model-control").innerText(), /由你操作 1 步，委托千问 2 步/);
          await page.locator("#notebook .close").click();
        }
        const failure = next();
        await page.locator("#delegate").click();
        await page.locator("#proceed").click();
        assert.equal((await failure).status(), 503);
        await page.locator("#turn-status.error").waitFor();
        assert.equal(await page.evaluate(() => game.rev), view.rev);
        assert(await page.locator("#intent").isVisible());
        await page.locator("#book").click();
        await page.locator("#watch").click();
        await page.locator("#proceed").click();
      }
      await page.locator("#archive").waitFor();
      assert(!await page.locator("#intent").isVisible());
      assert(!await page.locator("#delegate").isVisible());
      if (!live) await screen("archive-"+name);
      const response = next();
      await page.locator("#play-replay").click();
      await page.locator("#pause").click();
      const replay = await (await response).json();
      assert(replay.replay && replay.rev===1 && !replay.online && replay.playback===playback[name]);
      await page.locator("#archive").waitFor();
      await page.locator("#book").click();
      assert(!await page.locator("#hint").isVisible());
      assert(!await page.locator("#model-run").isVisible());
      assert.match(await page.locator("#field-guide").innerText(), /仅供观看/);
      const step = next();
      await page.locator("#step").click();
      assert((await (await step).json()).replay);
      await page.reload();
      await page.locator("#archive").waitFor();
      assert.equal(await page.evaluate(() => game.turn), 2);
      if (live) {
        await page.locator("#back").click();
        await select.click();
        await page.locator("#intent").waitFor();
        assert.equal(await page.evaluate(() => game.id), session);
        await page.locator("#book").click();
        assert.match(await page.locator("#notes").innerText(), /有人说谎/);
      }
      assert.deepEqual(errors, []);
      console.log(name, width, height, live ? "live error + archive" : "read-only archive", "OK");
      await page.close();
    }
  } finally {
    srv.kill();
  }
}

async function test() {
  const browser = await pw.chromium.launch({headless:true, channel:process.env.TEST_CHROME || "chrome",
    args:["--disable-background-networking", "--no-first-run"]});
  try {
    await testMode(browser, false);
    if (!process.env.ARCHIVE_ONLY) await testMode(browser, true);
  } finally {
    await browser.close();
  }
}
test().catch(e=>{console.error(e);process.exitCode=1;});
