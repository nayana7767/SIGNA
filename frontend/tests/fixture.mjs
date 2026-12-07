import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {resolve,extname,sep} from 'node:path';

const web=fileURLToPath(new URL('../../backend/web_app/',import.meta.url));
const settings=JSON.parse(await readFile(resolve(web,'settings.json'),'utf8'));

export async function fixture(){
  const calls=[];
  const state={auto_finish_seconds:1,age_locked:true,age_estimate:29.7,age_category:'Adult',age_samples:4,hand_landmarks_detected:true,model_loaded:true,labels:settings.model_labels};
  const prefs={direction_a:'laptop',direction_b:'dfr1154'};
  const failures=new Map();
  let record,records=0;
  const mic={duration_ms:3000,esp32_ip:'127.0.0.1',microphone_port:82,speech_engine:{available:true,language:'en-IN'},status:'Processing audio...'};
  const server=createServer(async(req,res)=>{
    const url=new URL(req.url,'http://localhost'),path=url.pathname;
    try{
      const data=[];for await(const chunk of req)data.push(chunk);
      const body=data.length?JSON.parse(Buffer.concat(data)):null;
      const send=(value,status=200)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(value));};
      if(path.startsWith('/api/')){
        calls.push({path,search:url.search,method:req.method,body,time:Date.now()});
        if(failures.has(path))return send({error:failures.get(path)},400);
        switch(path){
          case '/api/health':return send({model_loaded:true,labels:settings.model_labels,settings:{age_seconds:10,auto_connect_camera:false,camera_source:'webcam'},default_stream_url:'http://127.0.0.1/stream'});
          case '/api/audio/settings':Object.assign(prefs,body);return send({settings:prefs});
          case '/api/speaker/test-url':return send({test_audio_url:'http://127.0.0.1:8765/audio/dfr1154-speaker-test.wav',message:'Test WAV ready'});
          case '/api/speaker/voices':return send({voices:[{name:'Test English',language:'en-US'}]});
          case '/api/settings/camera-test':return send({connected:true,width:640,height:480});
          case '/api/start':return send({running:true});
          case '/api/stop':case '/api/age/skip':case '/api/age/recalibrate':case '/api/hardware/send':case '/api/ack':case '/api/settings/camera':return send({});
          case '/api/settings/age':return send({age_seconds:body.age_seconds});
          case '/api/hardware-status':return send({acknowledged:true});
          case '/api/state':return send(state);
          case '/api/preview.mjpeg':res.writeHead(200,{'Content-Type':'image/png'});return res.end(Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j7QAAAABJRU5ErkJggg==','base64'));
          case '/api/compose':{
            const unsupported=body.labels.includes('UNSUPPORTED'),partial=body.labels.includes('WAIT');
            return send({supported:!unsupported,partial,unmatched_labels:partial?['WAIT']:[],sentence:unsupported?null:'I need water.',age_style:'everyday',compose_ms:1});
          }
          case '/api/sentence-tests':return send({passed:1,total:1,results:[{passed:true,labels:['HELLO'],expected:'Hello!',actual:'Hello!'}]});
          case '/api/microphone/status':return send(mic);
          case '/api/microphone/record':records++;await new Promise(r=>record=r);return send({status:'Ready',transcribed:true,transcript:'hello',audio_url:'/api/microphone/last.wav',capture_ms:3000,transcription_ms:12,total_ms:3012});
          case '/api/microphone/last.wav':res.writeHead(200,{'Content-Type':'audio/wav'});return res.end(await readFile(resolve(web,'audio/dfr1154-speaker-test.wav')));
          default:return send({error:'Unexpected API '+path},404);
        }
      }
      const file=resolve(web,'.'+(path==='/'?'/index.html':path));
      if(!file.startsWith(web.replace(/[\\/]+$/,'')+sep))return send({},404);
      const bytes=await readFile(file);res.writeHead(200,{'Content-Type':({'.html':'text/html; charset=utf-8','.js':'text/javascript','.css':'text/css','.json':'application/json'})[extname(file)]||'application/octet-stream'});res.end(bytes);
    }catch(e){res.writeHead(404);res.end();}
  });
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  return {base:'http://127.0.0.1:'+server.address().port,calls,failures,state,prefs,get records(){return records;},finishRecord(){record?.()},close(){record?.();server.closeAllConnections();server.close();}};
}

export const browserStubs = `
window.testIO={copied:[],spoken:[],opened:[],recognition:null};
Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>testIO.copied.push(text)}});
window.open=(url,target,features)=>testIO.opened.push({url,target,features});
window.SpeechRecognition=class {constructor(){testIO.recognition=this}start(){this.onstart?.()}stop(){this.onend?.()}abort(){}};
window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}};
Object.defineProperty(window,'speechSynthesis',{value:{getVoices:()=>[{name:'Test English',lang:'en-US'}],speak:u=>{testIO.spoken.push(u.text);u.onstart?.();u.onend?.()},cancel(){},addEventListener(){},removeEventListener(){}}});
window.field=(id,value,event='change')=>{const el=document.getElementById(id);if(el.type==='checkbox')el.checked=value;else Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),'value').set.call(el,value);el.dispatchEvent(new Event(event,{bubbles:true}));};
window.clickId=id=>document.getElementById(id).click();
window.textOf=id=>document.getElementById(id).textContent;
window.disabled=id=>document.getElementById(id).disabled;
`;
