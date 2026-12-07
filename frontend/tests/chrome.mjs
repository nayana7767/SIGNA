import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { once } from 'node:events';
import { setTimeout as delay } from 'node:timers/promises';

export async function openChrome() {
  const exe = [process.env.CHROME_BIN,process.env.PROGRAMFILES && join(process.env.PROGRAMFILES,'Google/Chrome/Application/chrome.exe'),'/usr/bin/google-chrome','/usr/bin/chromium','/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].find(p=>p&&existsSync(p));
  if (!exe) throw new Error('Set CHROME_BIN to the installed Chrome executable.');
  const profile = await mkdtemp(join(tmpdir(),'signa-ui-test-'));
  const proc=spawn(exe,['--headless=new','--disable-gpu','--force-color-profile=srgb','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-extensions','--disable-sync','--hide-scrollbars','--window-size=1365,900','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore',windowsHide:true});
  const closed=once(proc,'exit');
  let socket;
  async function close() {
    socket?.close();proc.kill();await Promise.race([closed,delay(2000)]);
    await rm(profile,{recursive:true,force:true,maxRetries:6,retryDelay:100}).catch(()=>{});
  }
  try {
    let port;
    for(let i=0;i<120&&!port;i++){try{port=(await readFile(join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0]}catch{await delay(100)}}
    if(!port)throw new Error('Test Chrome did not publish its DevTools port.');
    const targets=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();
    socket=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
    await once(socket,'open');
    let seq=0; const pending=new Map(),errors=[];
    socket.addEventListener('message',event=>{
      const msg=JSON.parse(event.data);
      if(msg.id){const job=pending.get(msg.id);pending.delete(msg.id); if(job){if(msg.error)job.reject(new Error(msg.error.message));else job.resolve(msg.result);}}
      if(msg.method==='Runtime.exceptionThrown')errors.push(msg.params.exceptionDetails.exception?.description||msg.params.exceptionDetails.text);
      if(msg.method==='Runtime.consoleAPICalled'&&msg.params.type==='error')errors.push(msg.params.args.map(x=>x.value||x.description).join(' '));
    });
    const call=(method,params={})=>new Promise((resolve,reject)=>{pending.set(++seq,{resolve,reject});socket.send(JSON.stringify({id:seq,method,params}));});
    const evaluate=async expression=>{const out=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true,userGesture:true});if(out.exceptionDetails)throw new Error(out.exceptionDetails.exception?.description||out.exceptionDetails.text);return out.result.value;};
    const until=async (expression,ms=7000)=>{const stop=Date.now()+ms;do{if(await evaluate(expression))return;await delay(45);}while(Date.now()<stop);throw new Error('Timed out waiting for '+expression+'; errors: '+errors.join(' | '));};
    await Promise.all([call('Page.enable'),call('Runtime.enable')]);
    await call('Emulation.setDeviceMetricsOverride',{width:1365,height:900,deviceScaleFactor:1,mobile:false});
    return {call,errors,evaluate,until,close};
  } catch(e){await close();throw e;}
}
