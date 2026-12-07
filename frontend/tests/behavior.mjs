import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';
import {fixture,browserStubs} from './fixture.mjs';
import {openChrome} from './chrome.mjs';

const group=process.argv[2]||'all', version=process.argv[3]||'react';
const service=await fixture(),chrome=await openChrome();
const ev=chrome.evaluate, wait=chrome.until;
const click=id=>ev('clickId('+JSON.stringify(id)+')');
const field=(id,v,event)=>ev('field('+[id,v,...event?[event]:[]].map(x=>JSON.stringify(x)).join(',')+')');
const tab=page=>ev(`document.querySelector('[data-page="${page}"]').click()`);
const called=path=>service.calls.filter(c=>c.path===path);
const calledWith=(path,body)=>assert.ok(called(path).some(c=>c.method==='POST'&&JSON.stringify(c.body)===JSON.stringify(body)),path+' '+JSON.stringify(body));
const visible=id=>ev(`document.getElementById('${id}').checkVisibility()`);
const daily=word=>ev(`Array.from(document.querySelectorAll('.daily-word')).find(b=>b.textContent===${JSON.stringify(word)}).click()`);
async function screen(){
  for(const t of ['dark','calm','high-contrast','colorful','aurora']){await field('themeSelect',t);await wait(`document.body.dataset.theme==='${t}' && localStorage.getItem('signa-theme')==='${t}'`);}
  for(const p of ['speechPage','testPage','signPage']){await tab(p);await wait(`document.getElementById('${p}').classList.contains('active')`);}
  assert.equal(await ev("document.querySelectorAll('.daily-word').length"),27);
  await field('ageDuration','15');await click('saveAgeDuration');await wait("textOf('ageDurationStatus').includes('15 seconds')");calledWith('/api/settings/age',{age_seconds:15});
  await field('cameraSource','mjpeg');assert.ok(await visible('wifiCameraControls'));
  await field('streamUrl','bad');await click('testCameraBtn');await wait("textOf('toast').includes('valid private')");await click('saveCameraBtn');await wait("textOf('toast').includes('Wi-Fi camera /stream URL')");
  await field('streamUrl','http://127.0.0.1/stream');await click('testCameraBtn');await wait("textOf('cameraAddressStatus').includes('640')");assert.ok(called('/api/settings/camera-test').some(r=>r.search==='?stream_url=http%3A%2F%2F127.0.0.1%2Fstream'));
  assert.equal(await ev("document.getElementById('cameraStatusLink').pathname"),'/status');
  await click('saveCameraBtn');await wait("textOf('cameraBtn')==='Disconnect camera'");calledWith('/api/settings/camera',{stream_url:'http://127.0.0.1/stream',camera_source:'mjpeg'});await click('cameraBtn');await wait("textOf('cameraBtn')==='Connect camera'");
  await field('speakerAddressMode','manual');await field('speakerBase','http://127.0.0.1');await field('speakerPort','82');await field('speakerVoice','Test English');await field('speakerRate','2');await field('speakerVolume','75','input');await field('speakerVolume','75');await wait("textOf('speakerVolumeValue')==='75%' && JSON.parse(localStorage.getItem('signa-speaker')).rate==='2'");
  await click('speakerCheck');await click('speakerTest');assert.equal(await ev("testIO.opened.filter(x=>x.url==='http://127.0.0.1:81/').length"),2);
  await tab('speechPage');await click('refreshDfrSpeakerTestUrl');await wait("document.getElementById('openDfrSpeakerTest').href.includes(':81/')");await click('copyDfrSpeakerTestUrl');await wait("testIO.copied.some(x=>x.includes('.wav'))");
  for(const mode of ['text','both','dfr1154','laptop'])await field('audioModeA',mode);
  await field('audioModeB','laptop');await field('speechText','hello','input');await click('mapSpeechBtn');await wait("textOf('speechGlosses')==='HELLO' && textOf('assetDisplay').includes('verified ISL sign clip missing')");
  await field('speechText','unknown phrase','input');await click('mapSpeechBtn');await wait("textOf('unsupportedWords').includes('unknown, phrase')");
  await click('audioSpeakTranscript');await wait("testIO.spoken.includes('unknown phrase')");
  await field('recognitionLanguage','hi-IN');await click('listenBtn');await wait("disabled('listenBtn') && !disabled('pauseListenBtn')");
  await ev("testIO.recognition.onresult({resultIndex:0,results:[Object.assign([{transcript:'hello'}],{isFinal:true})]})");
  await click('pauseListenBtn');await wait("textOf('speechState').includes('Paused')");await click('listenBtn');await click('stopListenBtn');await wait("!disabled('listenBtn')");await click('clearSpeechBtn');await wait("document.getElementById('speechText').value==='' && textOf('speechOutputStatus')==='Transcript cleared.'");
  await field('ttsLanguage','kn-IN');await wait("textOf('ttsSupport').includes('No installed KN')");await field('ttsLanguage','en-IN');
  await field('signMessage','Edited speech','input');await click('confirmSignMessage');await click('speakSignMessage');await click('stopSpeaking');await click('replaySpeaking');await wait("testIO.spoken.filter(x=>x==='Edited speech').length===2");
  await tab('signPage');await field('signaBase','http://127.0.0.1','input');await click('sendButton');await wait("textOf('hardwareStatus')==='Receiver acknowledged message.'");
  await daily('WATER');await wait("!disabled('finishBtn')");await field('audience','simple');await field('audienceAge','adult');await click('copyBtn');await click('speakBtn');await click('speakerReplay');await click('undoBtn');await wait("disabled('finishBtn')");
  await daily('FOOD');await wait("!disabled('clearBtn')");await click('clearBtn');await wait("textOf('sentLabels')===''");
  await tab('testPage');await click('runSentenceTests');await wait("textOf('sentenceTestResults').includes('PASS · HELLO')");
  await field('manualLabels','unsupported','input');await click('manualCompose');await wait("textOf('manualResult').includes('no matching sentence rule')");
  await field('manualLabels','i water','input');await click('manualCompose');await wait("textOf('manualResult').includes('I need water.')");
  await ev("document.querySelector('#wordTests button').click()");await wait("textOf('toast').includes('Connect a camera')");
}
async function sign(){
  for(const id of ['speechSource','recordDfrMic','dfrMicDownload','dfrSpeakerTestUrl','openDfrSpeakerTest','dfrSpeechText','speechOutput','ageDuration','diagPerformance'])
    assert.ok(await ev('!!document.getElementById('+JSON.stringify(id)+')'),id);
  assert.equal(await ev("document.querySelectorAll('[id^=dfplayer i],[value=dfplayer i]').length"),0);
  assert.ok(await ev("document.body.textContent.includes('COM7 remains for firmware upload/debug only')"));
  assert.equal(await ev("document.getElementById('dfrMicDownload').download"),'signa-dfr1154-recording.wav');
  await field('audioModeB','dfr1154');await field('signMessage','hardware route','input');await click('speakSignMessage');await wait("textOf('dfrSpeakerTestStatus').includes('DFR1154 sentence TTS is paused until the standalone')");
  await field('audioModeB','laptop');await field('audioModeA','text');await field('autoSpeaker',true);
  await field('cameraSource','webcam');await click('cameraBtn');await wait("document.getElementById('networkStream').getAttribute('src')==='/api/preview.mjpeg'");
  calledWith('/api/start',{stream_url:'webcam://0',camera_source:'webcam'});
  await wait("textOf('ageValue').includes('~30 years')");await click('recalibrateAgeBtn');
  service.state.age_locked=false;await wait("!disabled('skipAgeBtn')");await click('skipAgeBtn');assert.ok(called('/api/age/recalibrate').length);
  await daily('WAIT');await wait("textOf('sentence').includes('Partial sentence')");
  service.state.hand_landmarks_detected=false;await delay(2200);assert.equal(await ev("textOf('historyList')"),'');
  await click('clearBtn');service.state.hand_landmarks_detected=true;await daily('WATER');await wait("!disabled('finishBtn')");await delay(2200);assert.equal(await ev("textOf('historyList')"),'');
  await field('finalEdit','My edited sentence.','input');service.state.hand_landmarks_detected=false;
  await wait("textOf('signOutputState').includes('Sentence forming')");service.state.hand_landmarks_detected=true;
  await wait("textOf('signOutputState').includes('signing continues')");await delay(1200);assert.equal(await ev("textOf('historyList')"),'');
  service.state.hand_landmarks_detected=false;await wait("textOf('historyList').includes('My edited sentence.')",4500);
  assert.equal(await ev("testIO.spoken.filter(x=>x==='My edited sentence.').length"),1);
  assert.equal(called('/api/audio/connect').length,0);assert.ok(!service.calls.some(c=>c.path.includes('queue')));
  await daily('WATER');await wait("!disabled('finishBtn')");await click('finishBtn');await wait("textOf('historyList').includes('I need water.')");
  await field('autoCapture',false);service.state.prediction='HELLO';service.state.stable=true;await wait("!disabled('addBtn')");await click('addBtn');await wait("textOf('sentLabels').includes('HELLO')");
  await tab('testPage');await ev("document.querySelector('#wordTests button').click()");await wait("textOf('wordTests').includes('#1 expected')");await tab('signPage');await click('cameraBtn');await wait("textOf('cameraBtn')==='Connect camera'");
  assert.ok(called('/api/ack').length && called('/api/age/skip').length);
}
async function microphone(){
  await tab('speechPage');await field('speechSource','esp32');await wait("!document.getElementById('esp32MicControls').hidden");
  await field('dfrSpeechText','hello','input');await click('mapDfrSpeechBtn');await wait("textOf('speechGlosses')==='HELLO'");
  await delay(150);const baseline=called('/api/microphone/status').length;
  await click('recordDfrMic');await click('recordDfrMic');await wait("disabled('recordDfrMic') && textOf('recordDfrMic')==='Recording…'");
  await wait("textOf('recordDfrMic')==='Processing…'",5500);await delay(3350);
  assert.equal(service.records,1);assert.equal(called('/api/microphone/status').length,baseline+1);
  const elapsed=called('/api/microphone/status').at(-1).time-called('/api/microphone/record')[0].time;assert.ok(elapsed>=2950&&elapsed<4300,'one progress request at 3200 ms, actual '+elapsed);
  service.finishRecord();await wait("textOf('recordDfrMic')==='Start Recording' && !disabled('recordDfrMic')");
  await wait("document.getElementById('dfrMicDownload').href.includes('/api/microphone/last.wav?t=') && !document.getElementById('dfrMicPlayback').hidden");
  assert.equal(await ev("document.getElementById('dfrMicDownload').href===document.getElementById('dfrMicPlayback').src"),true);
  await click('clearDfrSpeech');await wait("document.getElementById('dfrMicPlayback').hidden && document.getElementById('dfrMicDownload').hidden");
  service.failures.set('/api/microphone/record','ESP32 connection refused');await click('recordDfrMic');await wait("textOf('speechOutputStatus').includes('ESP32 connection refused') && !disabled('recordDfrMic')");
}
try{
  await chrome.call('Page.addScriptToEvaluateOnNewDocument',{source:browserStubs});
  await chrome.call('Page.navigate',{url:service.base+(version==='legacy'?'/index.legacy.html':'/')});
  await wait("document.getElementById('liveVocabTitle')?.textContent.includes('19')");
  await delay(2000);
  for(const [key,test] of Object.entries({screen,sign,microphone})){
    if(group==='all'||group===key){await test();console.log(version+' '+key+' passed');}
  }
  assert.deepEqual(chrome.errors,[]);
}finally{await chrome.close();service.close();}
