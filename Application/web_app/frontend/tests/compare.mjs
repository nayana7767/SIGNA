import { openChrome } from './chrome.mjs';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const base=process.argv[2],dir=process.argv[3];
if(!base || !dir) throw new Error('Usage: node tests/compare.mjs http://127.0.0.1:8765 output-directory');
await mkdir(dir,{recursive:true});
const chrome=await openChrome();
try {
  // Stabilize only the browser-render-duration readout in this isolated profile.
  await chrome.call('Page.addScriptToEvaluateOnNewDocument',{source:`localStorage.clear(); performance.now=()=>100;
    // Installed/online voices arrive asynchronously. Use the same inventory for both screenshots.
    speechSynthesis.getVoices=()=>[{name:'Microsoft David - English (United States)',lang:'en-US'}];`});
  const details=[];
  for(const [version,path] of [['legacy','/index.legacy.html'],['react','/']]){
    await chrome.call('Page.navigate',{url:new URL(path,base).href});
    await chrome.until("document.getElementById('liveVocabTitle')?.textContent.includes('19')");
    await delay(3300);
    for(const theme of ['calm','dark'])for(const page of ['signPage','speechPage','testPage']){
      await chrome.evaluate(`(()=>{const theme=document.getElementById('themeSelect');theme.value=${JSON.stringify(theme)};theme.dispatchEvent(new Event('change',{bubbles:true}));document.querySelector('[data-page="${page}"]').click();window.scrollTo(0,0);document.activeElement?.blur()})()`);
      await chrome.until(`document.body.dataset.theme==='${theme}' && document.getElementById('${page}').classList.contains('active')`);
      await delay(400);
      const {cssContentSize:{width,height}}=await chrome.call('Page.getLayoutMetrics');
      const png=await chrome.call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y:0,width,height,scale:1}});
      const name=[version,theme,page].join('-');
      await writeFile(join(dir,name+'.png'),Buffer.from(png.data,'base64'));
      const controls=await chrome.evaluate("Array.from(document.querySelectorAll('main [id],main [data-page]')).map(e=>({id:e.id||e.dataset.page,rect:[e.offsetWidth,e.offsetHeight],text:e.children.length?undefined:e.textContent,value:e.matches('input,select,textarea')?e.value:undefined,disabled:e.disabled,hidden:e.hidden}))");
      details.push({name,width,height,controls});
      console.log(name,width,height);
    }
  }
  await writeFile(join(dir,'states.json'),JSON.stringify(details,null,2));
  if(chrome.errors.length)throw new Error(chrome.errors.join('\n'));
} finally {await chrome.close();}
