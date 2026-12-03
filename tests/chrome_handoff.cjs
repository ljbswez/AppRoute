/* Exercise the shipped DNR redirect with a disposable Chrome profile and a simulated
 * enabled host. The Windows native messaging executable is tested in desktop_smoke. */
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const {once} = require("node:events");
const sleep = ms => new Promise(done => setTimeout(done,ms));

async function test(){
  const profile=await fs.mkdtemp(path.join(os.tmpdir(),"approute-handoff-"));
  const app=spawn(path.join(process.env.ProgramFiles,"Google/Chrome/Application/chrome.exe"),[
    "--headless=new","--no-first-run","--disable-background-networking","--remote-debugging-pipe",
    "--enable-unsafe-extension-debugging","--host-resolver-rules=MAP gemini.google.com ~NOTFOUND",
    "--user-data-dir="+profile,"about:blank"],{stdio:["ignore","ignore","ignore","pipe","pipe"],windowsHide:true});
  const pending=new Map();
  let seq=0,buffer="";
  app.stdio[4].setEncoding("utf8");
  app.stdio[4].on("data",data=>{
    buffer+=data;
    let split;
    while((split=buffer.indexOf("\0"))>=0){
      const value=JSON.parse(buffer.slice(0,split));buffer=buffer.slice(split+1);
      if(pending.has(value.id)){pending.get(value.id)(value);pending.delete(value.id);}
    }
  });
  async function call(method,params={},sessionId){
    const id=++seq;
    const reply=await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error(method+" timed out")),8000);
      pending.set(id,value=>{clearTimeout(timer);resolve(value)});
      app.stdio[3].write(JSON.stringify({id,method,params,sessionId})+"\0");
    });
    if(reply.error)throw Error(reply.error.message);
    return reply.result;
  }
  async function evaluate(s,expression){
    const r=await call("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true},s);
    if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);
    return r.result.value;
  }
  try{
    const {id}=await call("Extensions.loadUnpacked",{path:path.resolve(__dirname,"../extension")});
    let worker,page;
    for(let i=0;i<35&&!worker;i++){
      const {targetInfos}=await call("Target.getTargets");
      worker=targetInfos.find(t=>t.type==="service_worker"&&t.url.startsWith("chrome-extension://"+id+"/"));
      page=targetInfos.find(t=>t.type==="page");
      if(!worker)await sleep(100);
    }
    assert(worker&&page);
    const w=(await call("Target.attachToTarget",{targetId:worker.targetId,flatten:true})).sessionId;
    const p=(await call("Target.attachToTarget",{targetId:page.targetId,flatten:true})).sessionId;
    await evaluate(w,"chrome.runtime.sendNativeMessage=async()=>({enabled:true});sync()");
    const target="https://gemini.google.com/app?source=bookmark";
    await call("Page.navigate",{url:target},p);
    let actual="";
    for(let i=0;i<40;i++){
      actual=await evaluate(p,"location.href");
      if(actual.startsWith("chrome-extension:"))break;
      await sleep(100);
    }
    assert.equal(actual,"chrome-extension://"+id+"/open.html#"+target);
    await evaluate(w,"chrome.runtime.sendNativeMessage=async()=>({enabled:false});sync()");
    assert.equal(await evaluate(w,"chrome.declarativeNetRequest.getDynamicRules().then(r=>r.length)"),0);
    console.log("Chrome loaded the extension, redirected a bookmark with its query intact, and removed the rule when disabled.");
  } finally{
    const exited=once(app,"exit");
    app.kill();
    await exited;
    await fs.rm(profile,{recursive:true,force:true,maxRetries:5,retryDelay:150});
  }
}
test().catch(e=>{console.error(e.message);process.exitCode=1});
