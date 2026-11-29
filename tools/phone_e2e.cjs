// Demo step 6 on the phone (spec-v2 §4): P1 -> the agent "Clients" -> P3 -> P6.
// Called by e2e_replay.py: `node phone_e2e.cjs '<json>'`; prints one JSON line {checks, console}.
// args: base, k (one-time link key), out (frames dir), modules (node_modules with playwright),
// name, instruction, toast, deck.
const a = JSON.parse(process.argv[2]);
const { chromium } = require(require("path").join(a.modules, "playwright"));

(async () => {
  const checks = [];
  const bad = [];
  const ok = (name, pass, note = "") => checks.push([name, !!pass, note]);
  const br = await chromium.launch();
  try {
    const ctx = await br.newContext({
      viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    });
    const p = await ctx.newPage();
    p.on("console", (m) => { if (["error", "warning"].includes(m.type())) bad.push(m.text()); });
    p.on("pageerror", (e) => bad.push(String(e)));
    await p.goto(`${a.base}/m?k=${a.k}`); // the real sign-in: the one-time link -> session cookie
    await p.waitForLoadState("networkidle");
    const tile = p.locator('a[href^="/m/agents/"]', { hasText: a.name }).first();
    ok("phone P1: the agent tile is there", (await tile.count()) === 1);
    await p.screenshot({ path: `${a.out}/30_phone_p1.png`, fullPage: true });
    await tile.click();
    await p.waitForSelector("#ibox");
    const instr = await p.locator("#ibox .pre").innerText();
    ok("phone P3: the instruction has the edit", instr.includes(a.instruction), instr.slice(0, 80));
    const hist = await p.locator("[data-back]").count();
    ok("phone P3: a history row", hist >= 1, `rows=${hist}`);
    // the history is a folded section now: its rows are in the DOM, not necessarily shown
    const histText = await p.locator("[data-back]").first().evaluate((b) => (b.closest("details, section, .ag-fold, .card") || document.body).textContent);
    ok("phone P3: the history row has the edit", histText.includes(a.toast), histText.slice(0, 80));
    ok("phone P3: the view segment is chosen", (await p.locator(".seg.on[data-mode]").count()) === 1);
    await p.screenshot({ path: `${a.out}/30_phone_p3.png`, fullPage: true });
    await p.goto(`${a.base}/m/memory`);
    await p.waitForFunction(() => document.querySelector("#files")?.children.length > 0, null, { timeout: 8000 });
    const files = await p.locator("#files a").allInnerTexts();
    ok("phone P6: the deck is in the files list", files.includes(a.deck), JSON.stringify(files));
    await p.screenshot({ path: `${a.out}/30_phone_p6.png`, fullPage: true });
  } catch (e) {
    ok("phone: no exception", false, String(e).slice(0, 200));
    await br.contexts()[0]?.pages()[0]?.screenshot({ path: `${a.out}/30_phone_fail.png`, fullPage: true });
  } finally {
    await br.close();
  }
  ok("phone: console has no errors or warnings", bad.length === 0, bad.join("; ").slice(0, 200));
  console.log(JSON.stringify({ checks }));
})();
