const assert = require("node:assert/strict");
const {chromium} = require("playwright-core");

(async () => {
  const server = await chromium.launchServer({executablePath:process.env.CHROME_PATH,headless:true});
  try {
    const browser = await chromium.connect(server.wsEndpoint());
    const page = await browser.newPage({viewport:{width:320,height:720}});
    await page.goto(process.env.APP_URL || "http://127.0.0.1:8000");
    const targets = new Set();
    for (const language of ["en","hi"]) {
      await page.locator("select").selectOption(language);
      assert.equal(await page.locator(".examples button").count(),3);
      for (const [i,intent] of ["elss_lock_in","exit_load","statement"].entries()) {
        const received = page.waitForResponse(r=>r.url().endsWith("/api/ask"));
        await page.locator(".examples button").nth(i).click();
        const response = await received;
        const payload = response.request().postDataJSON();
        assert.equal(payload.language,language);
        assert.equal(payload.intent,intent);
        if (intent==="statement") assert.equal(payload.document_type,"realised_capital_gains");
        const reply = await response.json();
        await page.waitForFunction(n=>document.querySelectorAll(".turn").length===n,(language==="hi"?3:0)+i+1);
        const link = page.locator(".turn").last().locator("a");
        assert.equal(await link.count(),1);
        assert.equal(await link.getAttribute("href"),reply.source.url);
        targets.add(reply.source.url);
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      }
    }
    const lastLink = page.locator(".turn").last().locator("a");
    // Exercise a long unbroken disclosure title at the narrowest tested width.
    await lastLink.evaluate(el=>{el.textContent="ICICI Prudential ".repeat(10)+"प्रकटीकरण".repeat(25);});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await lastLink.scrollIntoViewIfNeeded();
    if (process.env.CHAT_SCREENSHOT) await page.screenshot({path:process.env.CHAT_SCREENSHOT});
    await page.reload();
    assert.equal(await page.locator(".turn").count(),0);
    const input = page.locator("input");
    await input.focus();
    await page.keyboard.type("ICICI Nifty 50 fees?");
    await page.keyboard.press("Enter");
    await page.keyboard.press("Shift+Tab");
    assert.equal(await page.locator(":focus").innerText(),"ICICI Prudential Nifty 50 Index Fund");
    await page.keyboard.press("Enter");
    await page.keyboard.press("Shift+Tab");
    assert.equal(await page.locator(":focus").innerText(),"Regular Plan");
    await page.keyboard.press("Enter");
    await page.waitForFunction(()=>!document.querySelector("select").disabled);
    await page.keyboard.type("And its exit load?");
    const follow = page.waitForResponse(r=>r.url().endsWith("/api/ask"));
    await page.keyboard.press("Enter");
    const fields = (await follow).request().postDataJSON();
    assert.equal(fields.scheme_id,"icici_nifty_50_index");
    assert.equal(fields.intent,"exit_load");
    for (const url of targets) {
      const result = await page.request.get(url,{timeout:30000});
      assert.ok(result.ok(),result.status()+" "+url);
      assert.ok((await result.body()).length>0);
    }
    console.log("Six example replies, mobile layout, keyboard clarification and follow-up, reload reset, and "+targets.size+" live citation destinations passed.");
  } finally {
    const timer=setTimeout(()=>server.process().kill("SIGKILL"),5000);
    try { await server.close(); } finally {clearTimeout(timer);}
  }
})().catch(err=>{console.error(err);process.exitCode=1;});
