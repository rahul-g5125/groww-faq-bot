const assert = require("node:assert/strict");
const {chromium} = require("playwright-core");
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
  try {
    const page = await browser.newPage();
    await page.goto(process.env.APP_URL || "http://localhost:8000");
    await page.waitForLoadState("networkidle");
    const requests=[];
    page.on("request", r=>requests.push(r.url()));
    for (const question of ["PAN ABCDE1234F","PAN ABCDE१२३४F","Aadhaar 1234 5678 9012","आधार १२३४ ५६७८ ९०१२","mobile 9876543210","फोन ९८७६५४३२१०","OTP 123456","ओटीपी १२३४५६","folio 12345","फोलियो १२३४५","account 12345678","खाता १२३४५६७८","fiction@example.invalid","ICICI Nifty 50 ETF NAV?","Compare Liquid Fund and Balanced Advantage Fund"]) {
      await page.locator("input").fill(question);
      await page.locator("form button").click();
      const last = await page.locator(".turn").last().innerText();
      if (question.includes("ETF")) assert.match(last,/outside/);
      else if (question.startsWith("Compare")) assert.match(last,/first/);
      else {assert.match(last,/personal details/);assert.ok(!last.includes(question));}
    }
    assert.deepEqual(requests,[]);
    console.log("13 fictional identifier cases, ETF exclusion and comparison clarification stayed local.");
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
