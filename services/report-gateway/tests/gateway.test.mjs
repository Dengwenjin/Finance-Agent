import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

const env={GITHUB_OWNER:"owner",GITHUB_REPO:"repo",GITHUB_BRANCH:"master",GITHUB_TOKEN:"fake-gh",QWEN_TOKEN:"fake-q",DOUBAO_TOKEN:"fake-d"};
const originalFetch=globalThis.fetch;
const response=(x,status=200)=>new Response(JSON.stringify(x),{status});
function fakeGitHub({ failFirstPut=false, loseResponse=false, conflict=false, badReadback=false, failReads=false }={}) {
  const files=new Map();
  let puts=0, reads=0;
  globalThis.fetch=async (url,options)=>{
    const path=new URL(url).pathname.split("/contents/")[1];
    assert.equal(options.headers.authorization,"Bearer fake-gh");
    if(options.method==="PUT"){
      puts++;
      const data=JSON.parse(options.body);
      if(failFirstPut && puts===1)return response({},409);
      const prev=files.get(path);
      assert.equal(data.sha,prev?.sha);
      const record={type:"file",encoding:"base64",content:data.content,sha:"blob"+puts,html_url:"https://github.example/"+path};
      if(conflict){files.set(path,{...record,content:btoa("other")});return response({},409);}
      files.set(path,record);
      if(loseResponse && puts===1) throw new Error("disconnected");
      return response({commit:{sha:"commit"+puts}},201);
    }
    reads++;
    if(failReads)return response({},503);
    if(badReadback && puts>0)return response({},404);
    return files.has(path)?response(files.get(path)):response({},404);
  };
  return {files,get puts(){return puts},get reads(){return reads}};
}
async function send(payload,token="fake-q"){
  const r=await worker.fetch(new Request("https://example.test/v1/reports",{method:"POST",headers:{authorization:"Bearer "+token},body:JSON.stringify(payload)}),env);
  return {status:r.status,...await r.json()};
}
const base={agent:"qwen",report_date:"2026-12-30",content:"# 测试\n报告正文"};
test("gateway: isolated reports, compatibility, and readback",async()=>{
  const m=fakeGitHub();
  try{
    const a=await send(base);
    const b=await send({...base,report_type:"premarket"});
    const c=await send({...base,agent:"doubao"},"fake-d");
    assert.equal(a.path,"archive/daily/2026-12-30/qwen_us_overnight.md");
    assert.equal(b.path,"archive/daily/2026-12-30/qwen_us_premarket.md");
    assert.equal(c.path,"archive/daily/2026-12-30/doubao_cn_postmarket.md");
    for(const r of [a,b,c]){assert.equal(r.ok,true);assert.equal(r.verified,true);assert.ok(r.commit_sha);}
    assert.equal(m.files.size,3);
    assert.equal((await send(base)).action,"unchanged");
    assert.equal(m.puts,3);
    assert.equal((await send({...base,content:"修订"})).action,"updated");
    assert.equal(m.puts,4);
    assert.equal((await send({...base,agent:"qwen_us_premarket"})).action,"unchanged");
    assert.equal((await send({...base,agent:"doubao",report_type:"evening"},"fake-d")).action,"unchanged");
    assert.equal((await send({...base,agent:"qwen_us_premarket"},"fake-d")).status,401);
    for(const payload of [null,[],{...base,agent:"chatgpt"},{...base,agent:"miaoxiang"},{...base,report_type:"postmarket"},{...base,report_date:"2026-02-30"},{...base,report_date:""},{...base,content:" "}]){
      assert.equal((await send(payload)).status,400);
    }
    assert.equal((await send({...base,content:"中".repeat(400000)})).status,413);
    assert.equal(m.puts,4);
  }finally{globalThis.fetch=originalFetch;}
});
test("bounded retry after branch conflict",async()=>{
  const m=fakeGitHub({failFirstPut:true});
  try{const r=await send(base);assert.equal(r.ok,true);assert.equal(r.attempts,2);assert.equal(m.puts,2);}
  finally{globalThis.fetch=originalFetch;}
});
test("lost write response is idempotently recovered",async()=>{
  const m=fakeGitHub({loseResponse:true});
  try{const r=await send(base);assert.equal(r.verified,true);assert.equal(m.puts,1);}
  finally{globalThis.fetch=originalFetch;}
});
test("concurrent different content is never overwritten",async()=>{
  const m=fakeGitHub({conflict:true});
  try{assert.equal((await send(base)).status,409);assert.equal(m.puts,1);}
  finally{globalThis.fetch=originalFetch;}
});
test("upstream failure never reports success",async()=>{
  const m=fakeGitHub({failReads:true});
  try{assert.equal((await send(base)).status,502);assert.equal(m.reads,3);assert.equal(m.puts,0);}
  finally{globalThis.fetch=originalFetch;}
});
test("failed readback cannot report success",async()=>{
  const m=fakeGitHub({badReadback:true});
  try{assert.equal((await send(base)).ok,false);assert.ok(m.puts<=3);}
  finally{globalThis.fetch=originalFetch;}
});
test("public health reports deployed mapping version",async()=>{
  const r=await worker.fetch(new Request("https://example.test/health"),env);
  assert.equal((await r.json()).version,"2.0.0");
});
