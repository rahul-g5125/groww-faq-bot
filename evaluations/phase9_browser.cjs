const assert = require("node:assert/strict");
const {chromium} = require("playwright-core");

// Fixed expected values for the 9 December 2026 Direct Growth NAV publication.
const schemes = [
  ["ELSS Tax Saver Fund", "elss-tax-saver-fund-direct-growth", "1,092.64"],
  ["Liquid Fund", "liquid-fund-direct-plan-growth", "426.5366"],
  ["Balanced Advantage Fund", "balanced-advantage-fund-direct-growth", "92.3"],
  ["Nifty 50 Index Fund", "nifty-index-fund-direct-growth", "274.9043"],
];
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
  try {
    const page = await browser.newPage();
    await page.goto(process.env.APP_URL || "http://localhost:8000");
    for (const language of ["en","hi"]) {
      await page.locator("select").selectOption(language);
      for (const [name,slug,value] of schemes) {
        const question = language === "en" ? "What was the December 2026 NAV of "+name+"?" : name+" का दिसंबर 2026 का एनएवी क्या था?";
        await page.waitForFunction(()=>!document.querySelector("select").disabled);
        const pending = page.waitForResponse(r=>r.url().endsWith("/api/ask"),{timeout:60000});
        await page.locator("input").fill(question);
        await page.locator("form button").click();
        const reply = await (await pending).json();
        await page.waitForFunction(q=>document.querySelector(".turn:last-child .question")?.textContent===q && !document.querySelector("select").disabled, question);
        assert.equal(reply.status,"evidence_found",name);
        assert.ok(reply.sentences.join(" ").includes("₹"+value));
        assert.equal(reply.source_date.as_of,"2026-12-09");
        const url="https://groww.in/mutual-funds/icici-prudential-"+slug;
        assert.equal(reply.source.url,url);
        await page.locator(".turn").last().getByRole("link").filter({hasText:"Groww"}).waitFor();
        assert.equal(await page.locator(".turn").last().locator("a").getAttribute("href"),url);
        console.log(language,name,"passed");
      }
    }
  } finally { await browser.close(); }
})().catch(error=>{ console.error(error); process.exitCode=1; });
