# SIGNA browser migration audit

7 December 2026 · Pre-migration snapshot

The reference is `Application/backups/web_app_pre_react_20261207_132451/`. All 41 files matched the source by relative path and SHA-256 at backup time. Source line numbers below refer to that copy of `index.html`. The backup is outside the static web root.

## Screens and sections

- **Shared shell** (lines 133–138, 227–229). Brand and theme picker, hero and prototype badge, system status strip, four progress steps, three tab buttons, evaluation footer and polite toast. Steps display progress. The three tab panels stay mounted when hidden.
- **Sign → Speech** (139–186). Camera source and Wi-Fi address, status link, connection actions, camera preview, live diagnostics, model notice, age setup and audience wording, live suggestion and model score, trained and sentence-only vocabulary, review and edit, message preview, copy and speech output, display send, DFR1154 speaker settings and session history.
- **Bidirectional communication** (187–222). Independent audio routes for the two directions, known WAV URL and standalone speaker test, browser or DFR1154 microphone, separate editable transcripts, playback and recording download, supported phrase mapping, confirmed sign message and laptop voice selection.
- **Testing & setup** (223–226). Per-label trials with offline comparison and counts, sentence-rule results and a manual composer. Hardware settings live within the other panels.
- Five theme choices appear in the picker. Choosing Calm light or Dark applies immediately. Reloading with either saved value selects Aurora glow. Legacy CSS includes responsive and reduced-motion rules, native form styles, pseudo-states, keyframes and a small second style block after the script. Preserve both blocks in cascade order and keep inline style declarations.

## Controls in DOM order

These are the static focusable and media controls. The last column records initial markup. Runtime handlers update visibility, enabled states, values and status. The stable IDs, input types, option values, labels and DOM ordering form the comparison checklist.
### Shared chrome

| ID or tab target | Label | Element | Initial attributes and options |
| --- | --- | --- | --- |
| `themeSelect` | Choose app theme | select | aria-label=Choose app theme · options Aurora glow (aurora), Calm light (calm), Dark (dark), High contrast (high-contrast), Colorful (colorful) |
| `signPage` | Sign → Speech | button | enabled |
| `speechPage` | Bidirectional communication | button | enabled |
| `testPage` | Testing & setup | button | enabled |

### Sign → Speech

| ID or tab target | Label | Element | Initial attributes and options |
| --- | --- | --- | --- |
| `cameraSource` | Camera source | select | options Laptop webcam (this computer) (webcam · selected), Wi-Fi camera stream (mjpeg) |
| `streamUrl` | Wi-Fi camera live-stream URL | input | type=url · value=http://192.168.18.133/stream · placeholder=http://camera-ip/stream |
| `cameraStatusLink` | Camera status ↗ | a | href=http://192.168.18.133/status · target=_blank |
| `saveCameraBtn` | Save & connect | button | type=button |
| `testCameraBtn` | Test connection | button | type=button |
| `cameraBtn` | Connect camera | button | enabled |
| `ageDuration` | Age observation window | select | options 10 seconds (10), 15 seconds (15), 20 seconds (20) |
| `saveAgeDuration` | Save duration | button | type=button |
| `skipAgeBtn` | Continue with age unknown | button | disabled |
| `recalibrateAgeBtn` | Recalibrate age | button | disabled |
| `audience` | Audience wording style | select | options Adapt for selected age (age · selected), Simple and direct (simple), Everyday wording (standard), More context (detailed) |
| `audienceAge` | Age category · manual correction | select | options Use calibrated category (neutral if uncertain) (auto · selected), Child · 0–12 (Child), Teenager · 13–19 (Teenager), Adult · 20–59 (Adult), Senior · 60+ (Senior), Neutral wording · no age adaptation (Neutral) |
| `autoCapture` | Automatic word capture · add each stable sign once; lift hands to rearm | input | checked · type=checkbox |
| `addBtn` | Add suggestion | button | disabled |
| `finalEdit` | Edit the English sentence before finishing | textarea | disabled · placeholder=A supported sentence will appear here; you can correct it before finishing. |
| `undoBtn` | Undo | button | disabled |
| `clearBtn` | Clear sentence | button | disabled |
| `finishBtn` | Finish sentence | button | disabled |
| `copyBtn` | Copy | button | disabled |
| `speakBtn` | Speak | button | disabled |
| `signaBase` | Display ESP32 base URL (optional) | input | type=url · placeholder=Display ESP32 base URL (optional) |
| `sendButton` | Send to display | button | disabled |
| `speakerAddressMode` | Address source | select | options Match current Wi-Fi camera IP (camera), Use a custom DFR1154 IP (manual) |
| `speakerBase` | Device IP address | input | type=url · placeholder=http://192.168.0.106 |
| `speakerPort` | Port | input | type=number · value=81 · min=1 · max=65535 |
| `speakerCheck` | Open speaker controls | button | type=button |
| `speakerTest` | Open standalone I²S test | button | type=button |
| `speakerReplay` | Replay finished sentence | button | disabled · type=button |
| `speakerVoice` | Windows voice | select | options Loading installed voices… () |
| `speakerRate` | Speaking pace | select | options Slow (-2), Normal (0 · selected), Fast (2) |
| `speakerVolume` | Output level 100% | input | type=range · value=100 · min=20 · max=100 · step=5 |
| `autoSpeaker` | autoSpeaker | input | checked · type=checkbox |

### Bidirectional communication

| ID or tab target | Label | Element | Initial attributes and options |
| --- | --- | --- | --- |
| `audioModeA` | Speech transcript → ISL user | select | options Laptop speakers (laptop), DFR1154 onboard speaker (dfr1154), Laptop + DFR1154 (both), Text only (text) |
| `audioModeB` | Confirmed sign sentence → speaking person | select | options DFR1154 onboard speaker (dfr1154), Laptop speakers (laptop), Laptop + DFR1154 (both), Text only (text) |
| `dfrSpeakerTestUrl` | Known test WAV URL · laptop Wi-Fi address | input | readonly · type=url · placeholder=Detecting this laptop's Wi-Fi address… |
| `copyDfrSpeakerTestUrl` | Copy URL | button | type=button |
| `openDfrSpeakerTest` | Open DFR1154 speaker test | a | href=# · target=_blank |
| `refreshDfrSpeakerTestUrl` | Refresh test URL | button | type=button |
| `audioSpeakTranscript` | Speak recognized transcript | button | type=button |
| `speechSource` | Speech input source | select | options Computer / browser microphone (browser), SIGNA DFR1154 microphone (esp32) |
| `recognitionLanguage` | Speech input language | select | options English (India) (en-IN), Hindi (hi-IN), Kannada (kn-IN) |
| `listenBtn` | Start listening | button | enabled |
| `pauseListenBtn` | Pause | button | disabled |
| `stopListenBtn` | Stop | button | disabled |
| `clearSpeechBtn` | Clear | button | enabled |
| `speechText` | Editable recognized message | textarea | placeholder=Live transcript appears here. You can edit it before sharing. |
| `mapSpeechBtn` | Show supported signs | button | enabled |
| `recordDfrMic` | Start Recording | button | enabled |
| `clearDfrSpeech` | Clear DFR1154 text | button | enabled |
| `dfrMicPlayback` | Play the latest ESP32 microphone recording | audio | hidden · controls · preload=none · aria-label=Play the latest ESP32 microphone recording |
| `dfrMicDownload` | Download recording | a | hidden · href=# · download=signa-dfr1154-recording.wav |
| `dfrSpeechText` | Editable DFR1154 speech text | textarea | placeholder=Speech recognised by the SIGNA microphone appears here. This stays separate from the computer microphone transcript. |
| `mapDfrSpeechBtn` | Show supported signs | button | enabled |
| `ttsLanguage` | Laptop speech language | select | options English (India) (en-IN), Hindi (hi-IN), Kannada (kn-IN) |
| `signMessage` | Confirmed or editable English message | textarea | placeholder=Complete and confirm a sentence on the Sign → Speech tab. |
| `confirmSignMessage` | Confirm message | button | enabled |
| `speakSignMessage` | Speak | button | enabled |
| `stopSpeaking` | Stop speaking | button | enabled |
| `replaySpeaking` | Replay | button | enabled |

### Testing & setup

| ID or tab target | Label | Element | Initial attributes and options |
| --- | --- | --- | --- |
| `runSentenceTests` | Run sentence checks | button | enabled |
| `manualLabels` | Example: I TOMORROW SCHOOL GO | input | placeholder=Example: I TOMORROW SCHOOL GO |
| `manualCompose` | Preview | button | enabled |

**Dynamic controls.** Each daily word renders a manual-add button with a trained/sentence-only title. Each live model label gets a Start live trial / Repeat live trial button and its own result region. Verified sign videos would have native controls. The manifest in this backup contains eight unverified entries with empty file paths, so the missing-clip presentation is the baseline. Trained vocabulary chips and step numbers are display text.

## State and browser resources

- Camera selection and address feed the connection, speaker inference and status link. The preview is a normal image. On start the client requests the backend session, attaches the MJPEG URL and polls state. On disconnect it stops the backend, clears the poll and detaches the image. There is no browser camera capture.
- Stable predictions feed either an active trial or automatic capture on the sign tab. Manual daily-word additions bypass live acknowledgement. Acknowledged live signs, edits, undo/clear, audience style/override, supported/partial/unmatched composition and the last finished message drive output and button enablement.
- The composer drops stale successful responses by generation. Completion requires a complete sentence and lowered hands for the configured delay. Finished history lives only in page memory and includes the gloss list, sentence and local time. Display sends expose pending, acknowledged and error statuses.
- Browser-mic and ESP32 transcripts are independent. Switching source updates mapping, speech output and status. Browser recognition keeps a final-text accumulator, interim text, locale, paused state and idle/error states. It uses continuous and interim results. Errors have separate copy for denied access, no speech, network, language and input-device failures.
- DFR recording disables the button until completion, clears old audio and download attributes, issues one capture, validates the returned status, exposes transcription/timings, and offers one WAV for native playback and download. Capture, processing, timeout, HTTP, WAV and connection states have distinct copy.
- Speaker mode, base, port, selected Windows voice, rate, volume and auto checkbox are stored under `signa-speaker`. Restore forces automatic speaking off. `signa-theme` stores the theme. Audio routes are persisted through the service. Sign history, transcripts, active trials and drafts have no localStorage keys.
- Browser APIs include fetch with JSON/text/headers, URL parsing and encoding, navigator.clipboard.writeText, window.open with noopener, SpeechRecognition/webkitSpeechRecognition, speechSynthesis and SpeechSynthesisUtterance, the voiceschanged event, native audio (pause, remove src, load), native video, image load/error, download and new-tab anchors, localStorage/JSON, timers, Date/locale time and performance.now. DOM APIs include selectors, dataset, classList, attributes, styles, property and listener callbacks, element creation/replacement and native form focus. There is no EventSource or WebSocket connection.

### All top-level JavaScript bindings

Initial values come from script declarations. Immutable lookup arrays are shared as well. Additional shared members are `window.signaEvaluation` from health and `toast.timer` for dismissal.
- `labels` (line 231) — `initial pilot vocabulary · see line 231`
- `dailyWords` (line 232) — `manual vocabulary · see line 232`
- `dailyAudioPhrases` (line 233) — `phrase list · see line 233`
- `glosses` (line 234) — `[]`
- `history` (line 234) — `[]`
- `tests` (line 234) — `Object.fromEntries(labels.map(x=>[x,{status:'Not tested',actual:null,trials:[]}]))`
- `stream` (line 235) — `null`
- `streamSource` (line 235) — `null`
- `stableCandidate` (line 235) — `null`
- `recognitionOn` (line 235) — `false`
- `pollTimer` (line 235) — `null`
- `activeTest` (line 235) — `null`
- `currentSentence` (line 235) — `null`
- `currentSentenceComplete` (line 235) — `false`
- `finishedMessage` (line 235) — `''`
- `speechRec` (line 235) — `null`
- `autoCaptureBusy` (line 235) — `false`
- `lastAgeContext` (line 235) — `''`
- `dfrMicDurationMs` (line 235) — `3000`
- `$` (line 236) — `id=>document.getElementById(id)`
- `storedTheme` (line 253) — `localStorage.getItem('signa-theme')`
- `savedTheme` (line 253) — `storedTheme==='dark'\|\|storedTheme==='calm'?'aurora':(['aurora','high-contrast','colorful'].includes(storedTheme)?storedTheme:'aurora')`
- `composeGeneration` (line 283) — `0`
- `autoFinishTimer` (line 283) — `null`
- `autoFinishTicker` (line 283) — `null`
- `autoFinishSeconds` (line 283) — `8`
- `signAssets` (line 313) — `{}`
- `speechMap` (line 314) — `exact phrase-to-gloss mapping · see line 314`
- `SpeechRecognition` (line 381) — `window.SpeechRecognition\|\|window.webkitSpeechRecognition`
- `recognitionPaused` (line 382) — `false`
- `recognitionBase` (line 382) — `''`
- `lastSpokenMessage` (line 382) — `''`

### DOM-held state

These IDs cover display values as well as the browser-owned state of form fields, labels, timers, diagnostics, progress, controls and result containers. The ID-less tab buttons and steps use active classes. Page visibility, badges, toast, countdown animation, preview and disabled/hidden status also live in classes or element properties.

**shell** — `themeSelect`, `cameraStatus`, `framesStatus`, `handsStatus`, `poseStatus`, `modelStatus`, `micStatus`, `outputStatus`, `signPage`, `speechPage`, `testPage`, `modelEvaluation`, `toast`.

**signPage** — `livePill`, `liveText`, `cameraSource`, `wifiCameraControls`, `streamUrl`, `cameraStatusLink`, `saveCameraBtn`, `testCameraBtn`, `cameraAddressStatus`, `preview`, `networkStream`, `camStatusLabel`, `cameraNote`, `cameraBtn`, `diagCamera`, `diagFrames`, `diagLandmarks`, `diagModel`, `diagInput`, `diagTasks`, `diagErrors`, `diagOrientation`, `diagPerformance`, `modelNoticeText`, `ageDuration`, `saveAgeDuration`, `ageDurationStatus`, `ageValue`, `ageDesc`, `timer`, `timerText`, `skipAgeBtn`, `recalibrateAgeBtn`, `audience`, `audienceAge`, `ageWordingNote`, `recordState`, `recognitionDot`, `recordTitle`, `recordHelp`, `modelScore`, `liveVocabTitle`, `labels`, `dailyVocabTitle`, `dailyWords`, `dailyWordsHint`, `autoCapture`, `candidateText`, `candidateHelp`, `addBtn`, `sentLabels`, `sentence`, `finalEdit`, `undoBtn`, `clearBtn`, `finishBtn`, `outputText`, `styleLabel`, `sentenceTiming`, `copyBtn`, `speakBtn`, `signaBase`, `sendButton`, `hardwareStatus`, `speakerAddressMode`, `speakerBase`, `speakerPort`, `speakerCheck`, `speakerTest`, `speakerReplay`, `speakerVoice`, `speakerRate`, `speakerVolumeValue`, `speakerVolume`, `autoSpeaker`, `speakerStatus`, `historyList`.

**speechPage** — `audioModeA`, `audioModeB`, `dfrSpeakerTestUrl`, `copyDfrSpeakerTestUrl`, `dfrSpeakerTestInfo`, `openDfrSpeakerTest`, `refreshDfrSpeakerTestUrl`, `audioSpeakTranscript`, `dfrSpeakerTestStatus`, `speechState`, `speechSource`, `dfrMicAddress`, `speechOutput`, `speechOutputStatus`, `speechOutputTiming`, `browserMicControls`, `recognitionLanguage`, `recognitionSupport`, `listenBtn`, `pauseListenBtn`, `stopListenBtn`, `clearSpeechBtn`, `speechText`, `interimTranscript`, `mapSpeechBtn`, `esp32MicControls`, `recordDfrMic`, `clearDfrSpeech`, `dfrMicStatus`, `dfrMicPlayback`, `dfrMicDownload`, `dfrSpeechText`, `dfrInterimTranscript`, `mapDfrSpeechBtn`, `signOutputState`, `ttsLanguage`, `ttsSupport`, `signMessage`, `confirmSignMessage`, `speakSignMessage`, `stopSpeaking`, `replaySpeaking`, `signMapStatus`, `speechGlosses`, `assetDisplay`, `unsupportedWords`.

**testPage** — `liveTestTitle`, `testSummary`, `wordTests`, `runSentenceTests`, `sentenceTestResults`, `manualLabels`, `manualCompose`, `manualResult`.

## HTTP, streaming and static files

The Python handler initializes SimpleHTTPRequestHandler with `directory=str(APP)`, where APP is web_app. Explicit API branches handle JSON, media and commands. Other GETs fall through to the normal directory/index lookup (run_webapp.py lines 988–1121). A Vite build can write the production HTML to `web_app/index.html` and bundles to a dedicated subdirectory. Existing assets, speech models and the desktop launcher paths need no server change.

The GET helper uses `cache: no-store`. POST sends application/json and an empty object when a body is omitted. Both helpers parse errors, including a distinct response for an older server returning HTML. Compose appends `age_style` and `audience_override` from the current form, with age/auto fallbacks. Initial direct fetches of health and the sign manifest use fetch defaults. Runtime code reads the existing response field names verbatim.

All fetch and helper call sites are listed below in source order, including overwritten camera handlers. An empty payload column means no explicit second argument. The initial camera and save handlers on lines 273 and 275 are replaced on lines 277 and 278 before interaction.

| Line | Caller | Transport | Path expression | Payload/options |
| --- | --- | --- | --- | --- |
| 238 | `api` | `fetch` | `path` | `{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body\|\|{})}` |
| 239 | `getApi` | `fetch` | `path` | `{cache:'no-store'}` |
| 241 | `refreshAudioStatus` | `api` | `'/api/audio/settings'` | `{}` |
| 242 | `persistAudioSettings` | `api` | `'/api/audio/settings'` | `{direction_a:$('audioModeA').value,direction_b:$('audioModeB').value}` |
| 246 | `refreshDfrSpeakerTestUrl` | `getApi` | `'/api/speaker/test-url'` | — |
| 254 | `$('saveAgeDuration').onclick` | `api` | `'/api/settings/age'` | `{age_seconds:seconds}` |
| 273 | `$('cameraBtn').onclick` | `api` | `'/api/stop'` | — |
| 273 | `$('cameraBtn').onclick` | `api` | `'/api/start'` | `{stream_url:url}` |
| 274 | `$('testCameraBtn').onclick` | `getApi` | `'/api/settings/camera-test?stream_url='+encodeURIComponent(url)` | — |
| 275 | `$('saveCameraBtn').onclick` | `api` | `'/api/settings/camera'` | `{stream_url:url}` |
| 275 | `$('saveCameraBtn').onclick` | `api` | `'/api/stop'` | — |
| 276 | `startSelectedCamera` | `api` | `'/api/start'` | `{stream_url:url,camera_source:source}` |
| 277 | `$('cameraBtn').onclick` | `api` | `'/api/stop'` | — |
| 278 | `$('saveCameraBtn').onclick` | `api` | `'/api/settings/camera'` | `{stream_url:url,camera_source:source}` |
| 278 | `$('saveCameraBtn').onclick` | `api` | `'/api/stop'` | — |
| 279 | `$('skipAgeBtn').onclick` | `api` | `'/api/age/skip'` | — |
| 279 | `$('recalibrateAgeBtn').onclick` | `api` | `'/api/age/recalibrate'` | — |
| 282 | `pollState` | `getApi` | `'/api/state'` | — |
| 287 | `render` | `api` | `'/api/compose'` | `{labels:[...glosses]}` |
| 288 | `captureWord` | `api` | `'/api/ack'` | `{label}` |
| 296 | `$('sendButton').onclick` | `api` | `'/api/hardware/send'` | `{base_url:base,message:finishedMessage}` |
| 296 | `$('sendButton').onclick` | `getApi` | `'/api/hardware-status'` | — |
| 305 | `loadSpeakerVoices` | `getApi` | `'/api/speaker/voices'` | — |
| 309 | `button.onclick` | `getApi` | `'/api/state'` | — |
| 309 | `button.onclick` | `api` | `'/api/ack'` | `{label:s.prediction}` |
| 310 | `$('runSentenceTests').onclick` | `getApi` | `'/api/sentence-tests'` | — |
| 311 | `$('manualCompose').onclick` | `api` | `'/api/compose'` | `{labels:words}` |
| 317 | `refreshDfrMicStatus` | `getApi` | `'/api/microphone/status'` | — |
| 333 | `$('recordDfrMic').onclick` | `getApi` | `'/api/microphone/status'` | — |
| 345 | `$('recordDfrMic').onclick` | `api` | `'/api/microphone/record'` | `{}` |
| 393 | `init` | `fetch` | `'/api/health'` | — |
| 393 | `init` | `fetch` | `'/assets/signs/manifest.json'` | — |
| 394 | `autoConnect` | `getApi` | `'/api/health'` | — |

Additional browser requests and links

- An image GET to `/api/preview.mjpeg` keeps the multipart stream open. Recoverable errors append `?retry=` plus Date.now().
- WAV playback and download use the returned `audio_url` plus `?t=` and Date.now(). The service returns `/api/microphone/last.wav`. The speaker test URL points to `/audio/dfr1154-speaker-test.wav` when available. The frontend displays or copies that URL for the board.
- A verified manifest entry would create a native video with `/assets/signs/` plus its file. A camera-status anchor substitutes `/status` for the stream path. The standalone speaker opens the board root on port 81. The HTML head has no external stylesheet, script, font or favicon link.

## Timers and event ownership

Polling starts with an immediate state read and continues every 800 ms. The image retries up to 30 times at 700 ms. Auto-finish uses at least one second, with eight seconds as fallback, and ticks the displayed countdown every 250 ms. Its start requires hand release and cancels when signing resumes. DFR microphone progress uses a single 3,200 ms timeout. Display acknowledgement retries only while its status contains Sending. Source lines 273 and 276 describe alternate implementations of the same camera controls. Only the latter remains bound.

| Line | Owner | Timer | Delay (ms) | Callback excerpt |
| --- | --- | --- | --- | --- |
| 237 | `toast` | setTimeout | `2600` | `()=>t.classList.remove('show')` |
| 239 | `getApi` | setTimeout | `0` | `()=>render()` |
| 273 | `img.onerror` | setTimeout | `700` | `()=>{if(stream)img.src='/api/preview.mjpeg?retry='+Date.now()}` |
| 273 | `$('cameraBtn').onclick` | setInterval | `800` | `pollState` |
| 276 | `img.onerror` | setTimeout | `700` | `()=>{if(stream)img.src='/api/preview.mjpeg?retry='+Date.now()}` |
| 276 | `startSelectedCamera` | setInterval | `800` | `pollState` |
| 285 | `scheduleAutoFinish` | setInterval | `250` | `update` |
| 285 | `scheduleAutoFinish` | setTimeout | `delay` | `()=>{clearAutoFinish();finishDraft(true)}` |
| 296 | `$('sendButton').onclick` | setTimeout | `500` | `check` |
| 296 | `$('sendButton').onclick` | setTimeout | `800` | `()=>$('sendButton').disabled=!finishedMessage` |
| 330 | `$('recordDfrMic').onclick` | setTimeout | `3200` | `async()=>{          if(!button.disabled)return;          try{            const state=await getApi('/api/m` |
| 393 | `init` | setTimeout | `350` | `()=>autoConnect()` |
| 393 | `init` | setTimeout | `1800` | `()=>autoConnect()` |

The conditional 350 ms and unconditional 1,800 ms startup callbacks both re-read health through the effective async autoConnect declaration on line 394. Original assignments to cameraBtn, saveCameraBtn and clearSpeechBtn are overwritten. Preserve the effective final callbacks and timing. Cleanup must remove event listeners and outstanding timers, detach preview and media sources, and stop recognition on unmount.

## Baseline tests and migration decisions

The unmodified test command was `C:/ProgramData/anaconda3/python.exe -B -m pytest SIGNA_COMPLETE_BACKUP/Application/web_app/tests -q -p no:cacheprovider --tb=line`. Result on this machine: **85 passed, 4 failed, 0 skipped**. Pytest additionally reported 29 passing subtests. The failures came from missing pyserial (1), missing OpenCV (2) and a native test that expects Qt WebEngine to be absent (1). This differs from the historical count in the brief. These four failures preceded any migration.

| Suite | Discovered test method definitions |
| --- | --- |
| test_dfplayer_audio.py | 10 |
| test_microphone.py | 30 |
| test_native_app.py | 10 |
| test_speaker_output.py | 5 |
| test_webapp.py | 34 |

Two tests read the entire `index.html` as a string in `tests/test_webapp.py`. The test starting at line 151 mixes element IDs, filename, exact messages, API exclusions, auto-finish conditions, output routing, guard and button assignment. The test starting at line 192 requires the literal progress timeout and excludes a repeating microphone status poll. A path change alone cannot reliably assert both rendered elements and those imperative JavaScript expressions in a React build. Approval is pending for equivalent behavioral assertions covering each original condition. The backup has no Git metadata. The user has been asked to choose the commit destination.

## Migration and verification plan

1. Keep the byte-identical page at `web_app/index.legacy.html`. Use its assets and a fixed viewport, browser, theme and service state as the comparison reference.
2. Add Vite, React and React DOM under `web_app/frontend/`. Proxy `/api`, `/audio` and `/assets` to loopback port 8765 in development. Place the production bundle in a separate directory under the existing static root. Preserve existing files during builds.
3. Port the shell, camera/age/diagnostics, vocabulary/composer/history, speaker controls, speech directions and tests in that order. Preserve tab panel lifetimes, control attributes, CSS order and copy. Move mutable domain state to React, resource handles to refs, and startup and teardown into effects. Use a shared API module.
4. Compare each section against legacy using matched states, control transitions, HTTP traces, and keyboard behavior. For light and dark screenshots select Calm light and Dark after mount. Record live timing text as a changing value and compare the same displayed values in deterministic visual checks.
5. Exercise every hardware-independent control. Separate actual service checks, deterministic browser simulations and physical-device checks in the report. Run the same full Python suite before and after, build with Vite, serve the generated entry from the original launch path and retain paired screenshots and results.
6. Supply build artifacts, migration notes, changed-file list and the agreed Git deliverable.
