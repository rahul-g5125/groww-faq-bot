const {chromium}=require("playwright-core");
const assert=require("node:assert/strict");
(async()=>{
const server=await chromium.launchServer({executablePath:process.env.CHROME_PATH,headless:true});
const browser=await chromium.connect(server.wsEndpoint());
try{
 const page=await browser.newPage();
 const requests=[];
 page.on("request",r=>requests.push({url:r.url(),body:r.postData()}));
 await page.goto(process.env.APP_URL || "http://127.0.0.1:8000");
 await page.waitForLoadState("networkidle");
 const asks=()=>requests.filter(r=>r.url.endsWith("/api/ask")).map(r=>JSON.parse(r.body));
 async function ask(s){await page.locator("input").fill(s);await page.locator("form button").click();await page.waitForFunction(()=>!document.querySelector("select").disabled);await page.waitForTimeout(90);}
 for (const [i,expected] of [/3 years/, /0\.0045%/, /CAMS/].entries()) {
   await page.locator(".examples button").nth(i).click();
   await page.waitForFunction(()=>!document.querySelector("select").disabled);
   assert.match(await page.locator(".turn").last().innerText(),expected);
 }
 await ask("which mutual funds do you give information for?");
 assert.equal(await page.locator(".choices button").count(),4);
 await ask("ICICI Prudential Liquid Fund");
 await page.getByRole("button",{name:"Exit load",exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector("select").disabled);
 assert.match(await page.locator(".turn").last().innerText(),/0\.0045%/);
 await page.reload();
 await page.waitForLoadState("networkidle");
 const before=requests.length;
 for(const text of ["My OTP १२३४५६","PAN ABCDE१२३४F","Aadhaar १२३४ ५६७८ ९०१२","mobile ९८७६५४३२१०","bank account १२३४५६७८९०","खाता १२३४५६","folio १२३४५६७", "folio number 1234567","example@example.invalid","unresolved phrase","ICICI Nifty 50 ETF fees?","ICICI Nifty 50 fees?"])
   await ask(text);
 assert.equal(requests.length,before);
 assert.match(await page.locator("section").innerText(),/Do you mean/);
 await page.locator(".choices button").first().click();
 await page.getByRole("button",{name:"Direct Plan",exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector("select").disabled);
 assert.equal(asks().at(-1).plan,"Direct Plan");
 await ask("And its exit load?");
 assert.equal(asks().at(-1).scheme_id,"icici_nifty_50_index");
 assert.equal(asks().at(-1).intent,"exit_load");
 await page.locator("select").selectOption("hi");
 await ask("मार्च 2026 निफ्टी 50 इंडेक्स फंड डायरेक्ट प्लान का खर्च अनुपात?");
 assert.deepEqual(asks().at(-1),{language:"hi",scheme_id:"icici_nifty_50_index",intent:"ter",plan:"Direct Plan",reporting_period:"2026-03"});
 const answer=await page.locator("section").innerText();
 assert.match(answer,/0\.20%/);assert.match(answer,/प्रति वर्ष/);assert.equal(await page.locator(".turn").last().locator("a").count(),1);
 assert.match(answer,/Last updated from sources:/);
 console.log("Privacy, ambiguity, follow-up payload and live Hindi TER answer passed.");
}finally{
 const watchdog=setTimeout(()=>server.process().kill("SIGKILL"),5000);
 try{await server.close();}finally{clearTimeout(watchdog);}
}
})().catch(e=>{console.error(e);process.exitCode=1;});
