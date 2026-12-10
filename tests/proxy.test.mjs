import {test} from "node:test";
import assert from "node:assert/strict";
import {proxy} from "../server/proxy.mjs";

function response() {
  return {headers:{}, setHeader(k,v){this.headers[k]=v;},
    status(code){this.code=code;return this;}, json(data){this.data=data;return this;}};
}
test("proxy validates requests before forwarding", async()=>{
  for(const [req,code] of [
    [{method:"GET",url:"/api/ask",headers:{}},405],
    [{method:"POST",url:"/api/ask?q=secret",headers:{"content-type":"application/json"}},422],
    [{method:"POST",url:"/api/ask",headers:{"content-type":"text/plain"}},422],
  ]){
    const res=response();await proxy("/api/ask","POST")(req,res);
    assert.equal(res.code,code);assert.equal(res.headers["Cache-Control"],"no-store");
  }
});
test("proxy forwards only to configured endpoint and masks upstream errors", async()=>{
  const originalFetch=globalThis.fetch, originalURL=process.env.BACKEND_URL;
  process.env.BACKEND_URL="https://backend.example";
  try{
    globalThis.fetch=async(url,options)=>{
      assert.equal(url.href,"https://backend.example/api/ask");
      assert.equal(options.body,JSON.stringify({language:"en",intent:"ter"}));
      return {ok:false,status:500,json:async()=>({secret:"upstream diagnostic"})};
    };
    const res=response();
    await proxy("/api/ask","POST")({method:"POST",url:"/api/ask",headers:{"content-type":"application/json"},
      body:{language:"en",intent:"ter"}},res);
    assert.equal(res.code,500);assert.deepEqual(res.data,{error:"request_failed"});
    delete process.env.BACKEND_URL;
    const missing=response();
    await proxy("/api/catalogue","GET")({method:"GET",url:"/api/catalogue",headers:{}},missing);
    assert.equal(missing.code,503);
  }finally{
    globalThis.fetch=originalFetch;
    if(originalURL===undefined)delete process.env.BACKEND_URL;else process.env.BACKEND_URL=originalURL;
  }
});
