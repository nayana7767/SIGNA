# SIGNA web prototype validation

Run date: 2026-11-12. The test target was the extracted `SIGNA_Phase2\application_source\Application`; the existing `.venv` under `OneDrive\Desktop\ISL_Project` supplied OpenCV, MediaPipe, and model dependencies. Existing pretrained models and source recordings were not modified. Normal application mode retains frames in memory only. Four stills were saved separately for this requested diagnostic in `Application\diagnostics_tmp\camera_20261112_214104`; no video was saved.

## Passed

- Python compilation for the web app and tests — passed.
- JavaScript syntax check for `web_app/index.html` — passed.
- Web app tests — **7/7 passed**: existing Phase 2 model and labels; settings match; thresholded multi-window stabilization; preview overlay draws synthetic landmarks without changing the input frame; empty overlay behavior; all five existing sentence outputs; unsupported sentence remains unsupported.
- In-process HTTP smoke test — `GET /`, `/api/health`, and `/api/sentence-tests` returned successfully; model and exact labels loaded; sentence rules **5/5 passed**.
- Live app camera/preview smoke test — camera connected, **5 frames received and decoded**, the landmark diagnostic state was returned, and `/api/preview.mjpeg` returned HTTP 200 with a complete JPEG part. `video_files_saved=false`.
- ESP32 `/status` — HTTP 200 and `camera_ready=true`; 640×480, grayscale, IR enabled, 90% target. The stream used the expected multipart MJPEG boundary and decoded without errors.
- Four still camera frames were inspected and measured. Each is 480×640×3 `uint8`; all BGR channel means match exactly, saturation is 0, grayscale mean is about 167–168 and standard deviation about 54, with 1st–99th percentile around 55–59 to 254. The image is not simply black or low contrast. Visual inspection shows a tilted ceiling, wall, window and ceiling fan; no person, face, torso, shoulders or hands are visible.
- MediaPipe input audit — app sends contiguous `(480, 640, 3)` `uint8` RGB in SRGB format after OpenCV BGR→RGB conversion. On a grayscale source the channel values are equal, so the conversion is valid and has no channel-order effect. No mirroring, rotation, crop or contrast adjustment is applied. The live task modes are VIDEO, two hands at 0.50 confidence, one pose at 0.60 confidence, pose every three processed frames, and increasing monotonic timestamps.
- Exact replay preprocessing comparison — `phase2.extract.extract_video()` and its `DualLandmarkEngine`/`pilot` feature path detected hands and poses on the existing training replays: GO **23/82 hand-present frames, 28/82 pose frames**; HELLO **21/81 hand-present frames, 27/81 pose frames**. Replay and camera both use the same BGR→RGB task input and Phase 2 feature path. The model preprocessing was left unchanged.
- Root cause for the zero live landmarks — confirmed by the saved actual frames: the camera is aimed upward at the ceiling, outside any signer’s field of view. MediaPipe initialized without landmark runtime errors. This explains why it returned 0 hands and 0 poses; grayscale/IR is not established as the cause.
- Camera mode investigation — camera root page states grayscale and IR PWM target 90%; read-only `GET /control` returns 404. No ESP32 firmware source (`.ino`, `.cpp`, or `.h`) was found in the inspected application or project tree. A visible-color mode could not be safely configured or tested from the available project.
- Sentence composer was rerun for `HELLO`, `THANK_YOU`, `WHERE YOU GO`, `YOU WHERE GO`, and `I TOMORROW SCHOOL GO`: **5/5 passed**.

Frame captures and measured properties are in [diagnostics_tmp/camera_20261112_214104](../diagnostics_tmp/camera_20261112_214104/README.txt). For example, [frame_01.jpg](../diagnostics_tmp/camera_20261112_214104/frame_01.jpg) shows the current camera aim.

## Failed

- **Live hand detection: 0 detections.** This is a failed readiness condition, with the measured cause being no signer in frame.
- **Live pose detection: 0 detections.** This is a failed readiness condition, with the measured cause being no signer/body in frame.
- Individual live recognition trials and live accuracy: no valid hands/shoulders were available, so none of GO, HELLO, I, SCHOOL, THANK_YOU, TOMORROW, WHERE, YOU was scored. The UI does not mark any as passed.

## Not tested

- Repeat trials for the eight signs and empirical live word accuracy; requires a signer to stand in the camera field of view, upright with shoulders and both hands visible. Per-word UI retains every actual stabilized expected/predicted trial; manual text remains separate.
- Any image-processing workaround: none was justified by evidence, so the training preprocessing was preserved. No transformed camera frame was adopted.
- Browser microphone and audible speech output in a live browser.
- Visual sign playback; there are no supplied signer-verified ISL clips.

## Hardware dependent

- The current camera needs to be physically aimed at the signer before detections can be demonstrated. Its available root/status endpoints expose configuration facts, while `/control` is unavailable; hardware support for visible-light color mode remains unverified.
- The display receiver can be sent text through the existing `/update?message=...` protocol, but actual acknowledgment requires its HTTP 200 JSON `{"ok":true}` response. Display firmware, touchscreen input and ESP32 speaker playback were not available for this test.

## Existing project suites

These project suites were rerun after the diagnostic changes:

- `Application\tests`: **26/27 passed**. The remaining camera diagnostic subprocess returned exit code 2 without stderr because its child received no test frames.
- `Application\tests_dual_v1`: **31/34 passed**. Three legacy tests remain blocked by environment/path issues: two need TensorFlow (not installed in the selected `.venv`), and one references a missing old `S:\Samanvay\outputs\final_integrated_prototype.py` path.

The Phase 2 model’s previously reported **20/24 (83.3%)** is from held-out isolated clips, not a live-camera result or an 85% guarantee. Its Ridge scores are not calibrated probabilities; the web app reports only the raw decision-score gap.

## Daily-life model expansion — 2026-11-13

### Passed

- Built a separate signer-balanced manifest and verified **285/285** downloaded clips against SHA-256. It contains the original eight labels plus **DRINK, EAT, FOOD, WATER, HELP, MOTHER, FATHER, YES, NO, MEDICINE, PAIN**.
- Extracted all 285 clips with the Phase 2 landmark extractor. Train/validation/test splits are 190/38/57 clips, with signers 001–010 for training, 011–012 for validation, and 013–015 held out for testing.
- Trained a separate `Ridge alpha=1000` model selected on validation (33/38 correct, 86.8%). Final held-out test: **47/57 correct (82.5%), macro F1 0.822**. Per label: DRINK 3/3, EAT 1/3, FATHER 3/3, FOOD 3/3, GO 3/3, HELLO 3/3, HELP 3/3, I 2/3, MEDICINE 3/3, MOTHER 1/3, NO 3/3, PAIN 2/3, SCHOOL 2/3, THANK_YOU 2/3, TOMORROW 2/3, WATER 3/3, WHERE 2/3, YES 3/3, YOU 3/3.
- Integrated the separate artifact as the active model through `settings.json`. Runtime initialization loaded all 19 labels under the laptop app’s Python environment. The existing `phase2/pilot_model.npz` still matches its recorded SHA-256; original settings were backed up to `phase2_daily_life/settings_before_expansion.json`.
- Replayed the held-out feature cache through the app’s Python 3.12 / NumPy 2.5.3 runtime; the active model again scored **47/57** with the same per-label counts.
- Existing sentence rules for `I WANT FOOD`, `I NEED MEDICINE`, `I DRINK WATER`, and `I PAIN` remain available. Live vocabulary and per-word camera test cards now populate from the active model labels.

### Failed / needs more evidence

- On the small held-out split, **EAT** and **MOTHER** each scored only 1/3. PAIN, I, SCHOOL, THANK_YOU, TOMORROW, and WHERE each scored 2/3. These need more signer trials before they should be treated as dependable.
- One MLP candidate did not converge; it was skipped. The selected converged Ridge model remained the strongest validation candidate.

### Not tested

- Live webcam recognition for the 19-label model, live accuracy, and repeat camera trials for the 11 added words. The isolated test results must not be presented as live accuracy.
- HUNGRY, SICK, NEED, and WANT camera recognition. No suitable compatible labeled video examples were available in this training set; they remain manual sentence-composition options.

### Training compatibility and provenance

- The expansion model was extracted with the task assets currently in `ISL_Project` (hand task SHA-256 `fbc2a300…`, pose task SHA-256 `5134a3aa…`) so training and current app inference use those same assets. The previous eight-label metrics refer to an older pose task hash (`59929e1d…`); the original eight-label model was not modified, and the active expanded model retrains those classes with the current task assets.
- Daily-life clips came from signer-labeled ISL500 source rows. The mixed-source CISLR, INCLUDE, and ISLRTC rows in the 40-word aggregate were excluded. ISL500 is designated for research/academic use; see its [dataset card](https://huggingface.co/datasets/ISL500/ISL-DATA). The normalized subset and exact per-word examples are documented in `phase2_daily_life/README.md` and `phase2_daily_life/data/manifest.json`.
- Full model report and artifact hashes: `phase2_daily_life/artifacts/metrics.json`. This is offline isolated-clip evaluation only; no 85% live-accuracy claim is made.

## Sentence generation and audience wording — 2026-11-13

### Implemented

- Traced the existing flow: stabilized model label → manual or automatic capture → `/api/compose` → explicit rules in `dual_isl_v1/sentences.py` → age wording → preview/edit field → finish/history → browser Copy/Speak or existing ESP32 send. Existing device protocol and model/landmark code were not changed.
- The screenshot sequence `GO → HELLO → NO → YOU → EAT → FOOD` still returns unsupported. Its intent cannot be established from the glosses. The UI keeps all glosses and asks the signer to correct/reorder/remove them; it does not invent a sentence.
- Adjacent duplicate captures are collapsed only when the compacted sequence exactly matches an existing explicit rule; the original gloss list stays visible. Other repeats remain unsupported.
- Age boundaries now match Child 0–12, Teen 13–19, Adult 20–59, Senior 60+. The age selector supports automatic estimate, manual category selection, and neutral wording. For `YOU NEED HELP`, it generates “Do you need help?”; Child: “Do you need help?”, Teen: “Do you need any help?”, Adult: “Do you need assistance?”, Senior: “Would you like some help?”. `Hello!` becomes “Hi!” for Child/Senior. These variations do not infer medical or emergency details.
- Added an editable English field. Draft preview updates as the signer edits; draft Copy/Speak use that same edited text. Finish stores that exact string in history; after finish, preview, Copy, Speak, and the existing ESP32 send all use the finished string.
- Sentence test endpoint now includes the required ambiguous sequence as a passing “must remain unsupported” case.

### Passed

- New web sentence/age/backend tests: **9/9 passed** (templates, unsupported and ambiguous input, duplicate capture, all age boundaries, manual override, neutral mode, backend estimate/override reporting).
- Existing standalone sentence composer tests: **3/3 passed**.
- Python compile check: passed.
- Inline JavaScript syntax check with Node: passed.

### Failed / environment and pre-existing project issues

- Web app suite: **14/14 passed**. Two stale assertions were updated to load the model and camera URL actually configured by `web_app/settings.json`; no model or settings were changed.
- Application suite: **22/27 passed, 5 failed** in camera tests. The subprocess diagnostic exited 2 without stderr, and four camera transport tests received no frames/requests in this run.
- `tests_dual_v1`: **30/34 passed, 2 failed, 2 errors**. Failures: loopback ESP32 mock did not report send success in this restricted environment; `reference_runtime.py` SHA-256 does not match its manifest. Errors: TensorFlow is absent for two legacy model tests.
- TTS was syntax/path-checked in the UI but not exercised with audible browser output. The ESP32 transport mock was attempted and failed as described above; no hardware send is claimed as verified.

### Not established

- This is a small explicit grammar, not a general ISL-to-English translator. The active model labels do not include dedicated railway, bank, public-service, or emergency vocabulary. For those intents, no sentence is generated unless there is a safe explicit rule and supported gloss sequence.
- Age adaptation is intentionally modest and is not a validated communication-style study. A live camera, signer, browser speech device, and ESP32 receiver were not available for end-to-end verification here.




- Browser-driven checks of editing/finishing and audible speech were not performed in this environment. The application code now routes preview/copy/speak/history/device send through the draft or confirmed message as described above; verify those interactions in the desktop window.

## Follow-up check — sentence not appearing in the open desktop window

- The visible desktop page had the gloss draft `HELLO, YOU, NO, YES, EAT, THANK_YOU, WHERE, WATER`. Posting this exact list to the running app's `/api/compose` returned `supported: false` and an empty sentence. This is the reason its preview showed no English sentence: the whole sequence has no safe matching grammar rule, and its intent is unclear.
- The same running service returned `Where are you going?` for `WHERE → YOU → GO` and `I will go to school tomorrow.` for `I → TOMORROW → SCHOOL → GO`.
- A fresh app page loaded the current frontend. Clicking the trained `HELP` word added the gloss and displayed `Help.` in the editable field and message preview, with Copy, Speak and Finish enabled. The laptop camera produced frames and poses but 0 hand detections in that clean session, so no live sign was recognized there.
- The original desktop window still had its earlier unsaved unsupported draft and older helper text loaded in the browser. I left that draft intact. Refreshing that window reloads the latest helper text but clears its in-memory draft; its current labels are listed above. The unsupported state now gives supported phrase examples to try.

## Sentence composer module follow-up — 2026-11-14

- Added `dual_isl_v1/composer_module.py`, a local Python composition module that reuses the existing reviewed grammar rules. No external package install or model download is needed.
- Kept full-sequence rules first. When there is no full rule match, the module extracts the longest supported contiguous phrase spans, collapses only immediately repeated identical phrase captures, and reports leftover glosses separately. It refuses the previously specified ambiguous sequence `GO HELLO NO YOU EAT FOOD`.
- Added explicit order variants `WHERE I` → “Where am I?” and `PAIN I` → “I feel pain.”
- The app’s current screenshot sequence now produces this editable partial draft: **“Hello! Help. Hello! Where am I? Help. I feel pain.”** The UI lists `EAT, MEDICINE, MOTHER, YOU` as uncomposed signs for the signer to review; it does not claim these signs were translated.
- Started the updated service at `http://127.0.0.1:8766`. Health reports the 19-label model loaded. Posting the screenshot gloss sequence to `/api/compose` returned the draft and remainder above.
- Verification: web app tests **16/16 passed**; sentence test endpoint **16/16 passed**; Python compile and inline JavaScript syntax checks passed.
- Limitation: this produces a reviewed partial draft when part of a sequence maps to known phrases. It cannot establish the intended connection among unrelated signs or translate the remaining labels without added grammar/vocabulary.

Run the same local service from PowerShell with:

```powershell
$app = 'Application'
$project = 'Runtime_Assets'
$python = Join-Path $project '.venv\Scripts\python.exe'
Set-Location (Join-Path $app 'web_app')
& $python .\run_webapp.py --application-dir $app --project-dir $project --host 127.0.0.1 --port 8766
```

## Bidirectional laptop speech update — 2026-11-14

Implemented in the existing `web_app/index.html`; the trained ISL model and camera pipeline were not changed.

- Added a **BIDIRECTIONAL COMMUNICATION** view with separate speech input and sign-to-speech panels. The sign panel reuses the existing camera/model/composer and mirrors its sentence draft; no second recognition path was added.
- Speech input uses browser Web Speech Recognition when exposed by the current browser. It offers English (India), Hindi, and Kannada locale requests; interim and final text; continuous listening; pause, resume, stop; editable transcript; and clear. The browser/provider determines actual recognition availability; microphone hardware was not exercised in this automated run.
- Sign sentence speech uses browser speech synthesis with English (India), Hindi, and Kannada selectors, voice availability reporting, confirm, speak, stop, and replay. Matching installed language voices are required; physical audio output was not verified here.
- SIGNA does not record or save microphone audio. Browser/provider audio processing may be required; offline recognition and translation are not claimed.
- Automated regression: `python -m unittest discover -s web_app\tests -v` — **16 passed, 0 failed**, including the current 19-label model and sentence composer.
- Inline JavaScript syntax check with Node.js — **passed**.
- Not verified on the user's physical laptop: microphone permissions/input; actual English, Hindi, and Kannada recognition; installed voice playback; simultaneous physical camera and microphone use. The added UI has no TFT dependency.

## DFR1154 speaker-output integration — 2026-11-14

### Implemented

- The complete-sentence point in `index.html` (`render()` after `/api/compose` returns `supported` and `partial === false`) now queues the exact same `c.sentence` shown in `outputText`. Partial/incomplete compositions are not sent. A corrected sentence is sent as a new item when the existing Finish Sentence action commits it. A UI content guard and backend message-ID cache prevent duplicate playback requests caused by rerenders.
- Added the local `/api/speaker/send` and `/api/speaker/status` routes and `speaker_output.py`. Speech generation runs on a background worker; the laptop page and existing output remain independent of device errors. WAV data is generated locally using Windows System.Speech and normalized by the already-installed SciPy to 16 kHz mono 16-bit PCM. The app sends a bounded WAV to the DFR1154 and requires a matching playback-complete acknowledgement. Public IP targets are rejected.
- The speaker address control is separate from the older display `/update?message=...` control and defaults from the stream host where possible. It can be edited when the hotspot assigns a new address.
- No model, sentence rule, camera setting, or existing display endpoint was changed.

### Hardware and actual tests

- The extracted project originally had no Arduino/ESP-IDF firmware source. A later search found the separate camera sketch under `Desktop/SIGNA_ISL500_CLONE/Camera_Firmware`; no speaker receiver existed in the running sketch. The existing display `/update` endpoint only updates display text. The separate integrated copy and remaining limitation are recorded in `DFR1154_SPEAKER_BRIDGE.md`.
- DFRobot’s official reference documents the onboard MAX98357 I²S amplifier and MX1.25 speaker connector. Its official playback sample uses I²S pins BCLK/WS/DOUT 45/46/42 at 16 kHz, 16-bit mono. Recommended attached speaker: 4 Ω / 1.5 W or 8 Ω / 1 W. The supplied repo does not establish whether a speaker is physically attached.
- Mocked sender tests verify private-IP restrictions, exact WAV transfer, message ID, acknowledgement handling, and duplicate suppression. Regression: **19 passed, 0 failed**. Python compilation and Node inline-JavaScript syntax checks passed.
- The initial speech-generation attempt failed in the Windows PowerShell 5.1 child process with a `System.Speech` null-reference error. Subsequent inspection found the interactive PowerShell 7 process can use the installed voice; the sender was updated below to prefer PowerShell 7 and explicitly select a voice.

### Remaining to complete end-to-end playback

At this stage, firmware build and device playback had not yet been verified; the later follow-ups below supersede this status.

### Follow-up — receiver source located

- Located the original camera sketch and backup in `%USERPROFILE%\Desktop\SIGNA_ISL500_CLONE\Camera_Firmware`. They were not modified.
- Added a separate firmware copy in `Application/Camera_Firmware_SIGNA`. It retains the camera and existing `/stream` and `/status` routes and adds the bounded WAV PUT receiver using the DFR1154-documented I²S pins. The copy contains Wi-Fi placeholders rather than copied credentials.
- The MJPEG handler holds its port 80 connection open, so the receiver uses a second listener on port 81 and a separate FreeRTOS task. The laptop sender now always targets port 81, including when the camera URL explicitly specifies port 80.
- The user later compiled/uploaded a full sketch and reported `PSRAM detected: YES`, successful Wi-Fi, camera initialization, and speaker initialization. The sketch's startup strings differ from the earlier `Speaker I2S: ready` wording.
- See `Application/Camera_Firmware_SIGNA_Aligned/README.md` for the full sketch and setup instructions. Audible output from the physical speaker remains for the user to confirm.

### Follow-up — sender and live receiver check

- Updated `speaker_output.py` to prefer PowerShell 7 and explicitly select an enabled installed `System.Speech` voice. The old subprocess path invoked Windows PowerShell 5.1, which still raised a null-reference error even though an interactive shell listed voices.
- Confirmed WAV generation through the updated Python sender: 69,138 bytes, 16 kHz, mono, 16-bit PCM.
- Sent the WAV to the reported board address using `PUT http://10.111.86.129:81/api/speaker/wav`. The receiver returned HTTP 200 with `ok: true`, `played: true`, and the same message ID.
- **Confirmed:** the laptop created audio, the board accepted the expected request, and its speaker playback routine completed. **Still needs human confirmation:** that audible sound came from the connected physical speaker.

## Recognition reliability and calibration-based wording — 2026-11-14

### Active model and baseline

- `web_app/settings.json` selects `phase2_daily_life/artifacts/expanded_pilot_model.npz`, a 19-label two-layer feature pipeline whose saved training report identifies the winning classifier as **Ridge alpha=1000**. Its 8-label predecessor remains separate at `phase2/pilot_model.npz`.
- `dual_isl_v1/pilot.describe` constructs a 16-step sequence for two hands, wrist position relative to shoulder anchors, palm-relative hand coordinates, and per-feature mean/std; training standardizes from train-set mean/std. The live runtime averages mirrored landmark-view classifier scores.
- Saved signer-separated baseline (not a new run on hardware): train 190 clips (10/class; signers User001–010), validation 38 clips (2/class; User011–012), test 57 clips (3/class; User013–015). Validation: **33/38 accuracy 86.84%, macro F1 86.14%**. Test: **47/57 accuracy 82.46%, macro precision 87.89%, macro recall 82.46%, macro F1 82.18%**. One test clip was rejected by landmark tracking; it remains an error in accuracy/recall. Full labeled confusion matrix is in `phase2_daily_life/artifacts/metrics.json` (`labels` gives matrix order).
- Test per-class precision / recall / F1:

| Label | Correct | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| DRINK | 3/3 | 0.600 | 1.000 | 0.750 |
| EAT | 1/3 | 1.000 | 0.333 | 0.500 |
| FATHER | 3/3 | 1.000 | 1.000 | 1.000 |
| FOOD | 3/3 | 0.600 | 1.000 | 0.750 |
| GO | 3/3 | 1.000 | 1.000 | 1.000 |
| HELLO | 3/3 | 1.000 | 1.000 | 1.000 |
| HELP | 3/3 | 0.750 | 1.000 | 0.857 |
| I | 2/3 | 1.000 | 0.667 | 0.800 |
| MEDICINE | 3/3 | 1.000 | 1.000 | 1.000 |
| MOTHER | 1/3 | 1.000 | 0.333 | 0.500 |
| NO | 3/3 | 1.000 | 1.000 | 1.000 |
| PAIN | 2/3 | 1.000 | 0.667 | 0.800 |
| SCHOOL | 2/3 | 0.667 | 0.667 | 0.667 |
| THANK_YOU | 2/3 | 0.667 | 0.667 | 0.667 |
| TOMORROW | 2/3 | 1.000 | 0.667 | 0.800 |
| WATER | 3/3 | 1.000 | 1.000 | 1.000 |
| WHERE | 2/3 | 0.667 | 0.667 | 0.667 |
| YES | 3/3 | 1.000 | 1.000 | 1.000 |
| YOU | 3/3 | 0.750 | 1.000 | 0.857 |

Most frequent test confusions: EAT→FOOD (2), MOTHER→DRINK (2); then SCHOOL→HELP, THANK_YOU→SCHOOL, WHERE→THANK_YOU, PAIN→WHERE, and TOMORROW→YOU (one each). EAT and MOTHER need substantially more varied training examples. These are small test counts, not stable population estimates.
- Training accuracy/per-class training metrics are **not present** in the saved evaluation. The training script selected alpha on signer-held-out validation but did not save train predictions. Local `phase2_daily_life/cache` and `isl500-data` directories are empty of source clips/features, so neither train metrics nor confidence-threshold tuning can be reproduced here. The saved validation/test rows omit raw score gaps. The model returns uncalibrated Ridge scores; the existing default `minimum_score_margin=0.0` is retained rather than inventing a threshold. No model was retrained or replaced.

### Changes

- Live stabilization still requires three matching prediction windows and respects the configured raw score-gap threshold. Added a configurable **0.75-second per-label repeat cooldown** after explicit capture.
- A sign is no longer classified from old hand rows while the current sampled frame has no valid hand. After a 0.45-second hand release the rolling landmark buffer and stabilizer are cleared and the acknowledged label is rearmed. A prolonged camera-frame gap also clears stale windows, but does not change an already locked age category.
- Age groups are now explicit **Child (0–12), Teenager (13–19), Adult (20–59), Senior (60+)**. The first completed calibration category is stored in the live session and reused for each compose request. It remains stable if the face disappears; a new camera session resets it. Unknown age falls back to neutral/base wording.
- The UI displays the estimated category and sample range, clearly marked approximate; it does not present a point age as certain. Manual category correction remains available at any time. Added an explicit **Recalibrate age** action that restarts the existing YOLO/MiVOLO controller; recognition pauses until the new calibration locks.
- Added reviewed age wording for supported `I HUNGRY` and retained the existing `YOU NEED HELP` variants. Medical/emergency sentences and `WHERE YOU GO` retain their original intent and facts; the illustrative extra food request and “today” detail are not generated because those meanings are not signed.
- The adapted sentence remains the `sentence` returned by the existing compose API and is used by the current laptop preview/history/copy/speech/display paths. Speaker transmission still depends on the previously documented missing DFR1154 firmware bridge.

### Age model assets verified

- Existing code loads YOLO from `ISL_Project\MiVOLO\models\yolov8x_person_face.pt` (136,716,488 bytes; SHA-256 `2620f45609a65f909eb876bd7401308b5a8f3843ad5a03cb7416066a3e492989`) and MiVOLO from `ISL_Project\MiVOLO\models\mivolo_v2\model.safetensors` (115,078,528 bytes; SHA-256 `96efb47051c038ebee74b73b4253c5fd000433e5afcab7deee0bd8f3fa7bf18`). MiVOLO config identifies `mivolo_d1_384`; Transformers config version 4.51.0. Runtime environment: PyTorch 2.5.1+cpu, Ultralytics 8.1.0, Transformers 4.51.0.
- The 10-second age collection uses robust aggregation from the existing AgeController, then terminates age inference. The category is approximate; the detector does not provide a calibrated category probability. The displayed min/max sample span is variability, not a confidence interval.

### Tests and limitations

- Focused current web-app suite: **23 passed, 0 failed**, including model loading, signer baseline settings, stabilizer thresholds, hand-loss rejection, duplicate cooldown, age boundaries/manual override/session category reuse, and sentence intent examples.
- Python compile and inline JavaScript syntax checks: **passed**.
- Broader legacy `tests` suite: **22 passed, 5 failed**; failures were camera diagnostic/reconnect/packet tests unable to receive expected local mock-camera packets in this environment. Broader `tests_dual_v1` suite: **30 passed, 2 failed, 2 errors**; failures included an existing reference hash mismatch and local HTTP acknowledgement test; errors require missing TensorFlow. These suites are outside the active 19-label web-app pipeline and did not fail in the focused app suite.
- No physical live signs, ESP32 camera stream, MiVOLO age estimate or DFR1154 audio were tested during this run. The historical held-out metrics above are from the saved report, not a new camera evaluation. Collect more signer-independent samples, especially EAT and MOTHER, and regenerate validation score margins before selecting a nonzero rejection threshold or retraining.


## Phase 3 implementation checkpoint — 2026-11-14

### Changed and software-checked

- Created `Application/phase3_backup_20261114` before editing. It contains the current web app, recognition/composer modules, both model files, settings, validation notes and aligned DFR1154 firmware (82 files; about 1.53 MB).
- Configured age observation sampling to 15 seconds after model readiness (previously 10). The web panel now shows an approximate numeric age together with the existing category when the estimator provides a value; otherwise it displays category and availability without inventing a point estimate. Model loading time is not included in that 15-second observation window.
- Added configurable `auto_finish_seconds` (default 8) to the live state. A complete supported sentence begins its countdown only after hand landmarks disappear; any detected hand cancels it. Partial/unsupported drafts do not auto-finalize. The manual finish button remains.
- Changed DFR1154 playback to queue once when a sentence is finalized (manual or automatic), rather than on every complete draft preview. The existing replay control remains.
- Clarified in the speech tab that current browser speech recognition uses the computer microphone; it does not use the DFR1154 microphone.
- Re-ran the separate 19-class trainer into `Application/phase3_candidates/20261114`. It selected Ridge alpha=1000 and reproduced the baseline exactly: **47/57 (82.46%)**, macro F1 **0.8218**. Candidate SHA-256 exactly matches the existing active model (`e9218dec67a4338908ec0fa74e2a16c32cc0ac250c2ee31093fda0672411bc4f`). The candidate is preserved separately and was not promoted; the original eight-label model is also unchanged.
- Focused web-app tests: **25 passed, 0 failed**. Python compile and inline JavaScript syntax checks passed. Tests include configured finalization delay exposure, complete-sentence/hand-release wiring, numeric-age display, and no speaker queue from draft preview.

### Still pending or hardware-dependent

- The held-out dataset has only three positive test clips per class and contains no casual, incomplete, transition, or unknown gestures. Therefore unknown rejection, a calibrated acceptance threshold, and robust accuracy improvement remain blocked on new labeled negative and signer-diverse recordings. The existing runtime still stabilizes multiple windows, requires tracked hands, clears its buffer after hand release, and reports an uncalibrated score gap; it does not claim that these mechanisms identify intent.
- No additional vocabulary was added: no further verified labeled ISL data was available. The 19-class ISL500 dataset remains designated for research/academic use.
- Automatic sentence timeout is software-wired but has **not** been validated on real signing pauses. Its default 8-second value is configurable, not a measured optimum.
- Age observation time is now 15 seconds after model readiness, but total camera-connect-to-lock time and age-estimation accuracy were not measured in this run.
- DFR1154 board documentation identifies an onboard PDM microphone (GPIO 38/39 example), separate from the speaker example pins GPIO 45/46/42. The current SIGNA firmware still has no mic capture/upload implementation. No Vosk/Whisper-style local speech package or model is installed in the project environment, and no DFR1154 microphone hardware test was performed. Browser speech remains laptop-microphone input.
- No physical camera, signer, age, speaker, microphone, Wi-Fi concurrency, or touchscreen test was run for this checkpoint.


## ESP32 microphone integration checkpoint — 2026-11-14

### Implemented

- Added `microphone.py` with dynamic ESP32 IP/port/duration URL construction, request timeouts, connection/HTTP error reporting, strict WAV validation, digital-silence detection, latest-WAV in-memory retention, and a lazy optional offline Vosk adapter.
- Added `POST /api/microphone/record`, `GET /api/microphone/status`, and `GET /api/microphone/last.wav` to the existing `ThreadingHTTPServer`. The 3-second request is handled by its worker thread. Captured audio is not written to disk.
- Added a source selector and **Record using SIGNA Microphone** push-to-talk flow. The computer/browser microphone feature remains present with a separate transcript. DFR1154 transcript text is editable separately; captured WAV can be played when transcription is unavailable.
- Moved the ESP32 IP to one `esp32_ip` value in `settings.json`; camera URL is derived from IP/port/path, and saving a new private camera stream URL updates that value. Existing camera and speaker firmware/settings were not edited.
- Added optional `requirements-speech.txt` for Vosk. The current environment has no Vosk package or model; therefore the Vosk path is implemented but actual model transcription is not available until the dependency/model is installed.

### Automated checks

- Focused web-app suite: **47 passed, 0 failed**. Added coverage for valid 3-second WAV, RIFF/WAVE, PCM/mono/16 kHz/16-bit, duration, empty/corrupt/wrong-format/silent audio, configured endpoint construction, connection failure, timeout, HTTP error, content-type rejection, API route behavior, retained playback audio, missing engine behavior, and a mocked Vosk transcript. Existing sign model, composer, sentence, and speaker tests remain passing.
- Python compilation and inline JavaScript syntax checks: **passed**.
- All HTTP and transcription integration tests use mocks; no physical board request or actual Vosk model inference was performed in this run.

### Physical status and remaining setup

- The project owner supplied prior results for `192.168.0.105:82/api/mic/record?duration_ms=3000`: 96,044-byte, mono 16 kHz 16-bit WAV with audible voice. Those are user-provided prior hardware results, not a test repeated in this run.
- `192.168.0.105` is the initial configured address, not a permanent address. When the ESP32 address changes, update the camera stream in SIGNA; the same private IP setting is then used by microphone requests without restarting the app. Directly editing `settings.json` still takes effect on app restart.
- To enable local transcription, install the optional Vosk requirement and download/extract the official `vosk-model-small-en-in-0.4` model into the configured folder. The official catalog lists it as 36 MB and Apache 2.0. No external speech service is used.
- Actual DFR1154 capture through the SIGNA UI, acoustic quality, Wi-Fi concurrency, and live Vosk transcription remain to be verified on the user's board and machine. Firmware and Wi-Fi credentials were intentionally left unchanged.

## ESP32 microphone UI completion checkpoint — 2026-11-15

### Implemented

- The DFR1154 section now has a dedicated **ESP32-S3 microphone recording** panel and **Start Recording** button for one configured 3-second WAV request.
- The interface shows recording/processing/final status, keeps the existing WAV format validation and microphone errors, and adds in-app audio playback plus a **Download recording** link.
- The record button is disabled while a request is active; the service rejects overlapping recordings. The browser makes one time-limited status check during a long recording rather than continuously polling. The backend uses `ThreadingHTTPServer`, so unrelated app requests remain serviceable.
- Microphone configuration follows the live ESP32 IP used by SIGNA. Saving the camera stream address updates the microphone client; subsequent status and record requests sync the current settings without a server restart. Camera stream behavior, firmware, Wi-Fi credentials, speaker output, and touchscreen code were not changed.
- The computer/browser microphone and its separate transcript remain available.
- The WAV remains in memory only. If optional Vosk speech recognition is unavailable, SIGNA still returns playable/downloadable audio and reports the transcription dependency/model status.

### Automated verification

- Focused web-app suite: **50 passed, 0 failed**, including dynamic IP synchronization, one-record endpoint behavior, WAV validation, WAV playback/download UI, and no repeating microphone status poll.
- Python syntax compilation: passed.
- Inline JavaScript syntax check: passed.
- No physical ESP32 recording was triggered during this code verification. The board endpoint must be reachable on the current configured IP for a live recording.

### Open the UI without terminal commands

Double-click `Application\Start_SIGNA_Desktop.cmd`, click **Start SIGNA**, open **Bidirectional Communication**, choose **SIGNA DFR1154 microphone**, and click **Start Recording**. Speak near the ESP32-S3 microphone for three seconds, then use the audio player or **Download recording**. After an update, if the app is already running, use **Stop SIGNA service** in the desktop controller, then **Start SIGNA** to reload the backend.

## Native Windows desktop application — final verification (2026-11-15)

### Implemented

- Added the native PySide6 application in desktop_app/main.py. It uses native widgets, has no browser address bar or Qt WebEngine, and preserves the existing browser application as a backup.
- Added seven working screens: Home, Sign Recognition, Speech Communication, Sentence Composer, Voice Output, History, and Settings.
- Added a custom SIGNA window/executable icon, collapsible navigation, dark and light themes, persisted layout/theme/voice settings, and local message history.
- Reused the existing Python standard-library ThreadingHTTPServer, loaded recognition model, MediaPipe landmark path, age runtime, explicit sentence composer, ESP32 microphone service, and DFR1154 queued speaker sender. Native service calls and video/audio work use background threads.
- Added non-blocking shutdown: pending UI requests finish before the app closes, and a backend started by the desktop window shuts down with it. An already-running external service is left running.
- Kept camera and microphone addressing tied to the editable ESP32 host setting. Camera status testing is one request; camera streaming begins only after recognition starts; microphone capture is a single three-second request.
- Added local laptop speech preview with Play and Stop controls using the selected Windows voice. Generated preview WAVs are validated and temporary files are removed when SIGNA closes. The DFR1154 device path remains queued; its firmware does not expose a stop command.
- Automatic live phrase completion saves and clears a complete supported sequence after the configured hand-release delay. Partial or unsupported sequences remain for signer review and are not automatically spoken.
- Added launch_signa.bat, Start_SIGNA_Native.cmd, Install_SIGNA_Native.cmd, Build_SIGNA_Native.cmd, Run_SIGNA_Packaged.cmd, desktop_app/build_native.ps1, native requirements, theme files, icon asset, and current run instructions in web_app/README.md.

### Existing model and data preserved

The active configuration still selects phase2_daily_life/artifacts/expanded_pilot_model.npz, loaded successfully at runtime with 19 labels: DRINK, EAT, FATHER, FOOD, GO, HELLO, HELP, I, MEDICINE, MOTHER, NO, PAIN, SCHOOL, THANK_YOU, TOMORROW, WATER, WHERE, YES, and YOU. Its held-out isolated-clip evaluation remains 47/57 (82.5%, macro F1 0.822); this is not a live camera accuracy guarantee. The original eight-label model remains at phase2/pilot_model.npz. No model, training data, or camera firmware was changed for the desktop UI.

Current SHA-256 checksums:

- phase2/pilot_model.npz: 7D50BFCAA25E2061E955F308E49B3AACE790A63F7727D5D801490D53EA46D3E4
- phase2_daily_life/artifacts/expanded_pilot_model.npz: E9218DEC67A4338908EC0FA74E2A16C32CC0AC250C2EE31093FDA0672411BC4F

### Passed

- Python compile check for desktop_app and web_app: passed.
- Full web_app/tests regression suite: 70 passed, 0 failed. This includes native navigation/theme/history behavior, complete and partial automatic sentence finalization, non-blocking close, local-only speech preview endpoint, microphone WAV validation, speaker bridge mocks, sentence rules, model loading, and camera-setting persistence.
- Native source smoke: opened all seven Qt pages, started the local service, loaded expanded_pilot_model.npz with 19 labels, passed 16/16 sentence rules, enumerated nine Windows voices, generated a valid 16 kHz mono 16-bit PCM speech WAV, and shut down its owned backend with exit code 0. Camera capture was deliberately not started.
- PyInstaller 6.22.3 onedir build via Build_SIGNA_Native.cmd: passed. Output is ISL_Project/signa-native-build/dist/SIGNA, containing SIGNA.exe, Run_SIGNA.cmd, Qt runtime files, the icon, and both themes. SIGNA.exe is 4,844,234 bytes; the complete package is about 106 MB.
- Packaged executable smoke: SIGNA.exe launched without a console in headless mode, started the existing service, loaded the same 19-label model, and generated a valid local speech-preview WAV. Its backend was shut down after the check.
- Application/tests legacy suite: 26/27 passed. The remaining pre-existing camera diagnostic subprocess returned exit code 2 without stderr and did not receive frames.
- Application/tests_dual_v1 legacy suite: 31/34 passed. Two legacy Keras tests cannot run because TensorFlow is not installed in the selected environment. One unrelated legacy reference-file hash assertion fails against its recorded manifest.

### Not tested or hardware dependent

- Physical camera preview and live hand/pose detection were not exercised in this desktop packaging run; no camera was opened by the smoke test.
- Physical ESP32-S3 microphone recording and acoustic playback were not exercised. The microphone request, WAV validation, timeout/error handling, and configured-IP behavior are covered by mocked tests.
- DFR1154 speaker playback was not physically repeated for this desktop build. Sender/acknowledgement behavior remains covered by the existing mock tests. Laptop System.Speech generated a valid WAV, but audible laptop playback was not listened to here.
- No local Vosk speech model is installed under web_app/speech_models, so microphone recording/playback/download are available but offline transcription remains unavailable until a model is supplied.
- The DFR1154 firmware/API has no stop-playback route. The new Stop button stops laptop preview audio; queued device playback cannot be cancelled from SIGNA.
- The packaged application is an onedir machine-dependent build, not a standalone installer. It depends on the existing Application source, project Python environment, active model, MediaPipe task files, and MiVOLO assets. Clean-machine installation, live camera recognition, ESP32 microphone capture, and physical speaker output still require validation on the laptop and devices.

PyInstaller installation completed despite a pre-existing pip warning about an invalid “~ip” distribution in the project environment. The warning did not prevent package creation or executable launch.

## Existing browser app and Phase 3 research checkpoint — 2026-11-16

This checkpoint targets the original browser application at `web_app/index.html` and `web_app/run_webapp.py`. It is not the native wrapper. The browser app is running at `http://127.0.0.1:8765/` using the project `.venv`; `GET /` returned HTTP 200, `/api/health` loaded the configured 19-label model, and `/api/sentence-tests` passed 16/16 cases. The updated interface was opened in the browser and showed the editable camera test, 10-second calibration control, timing diagnostics, and new speech output panel.

The saved backup before code changes is `phase3_candidates/20261116/backups/web_app_pre_implementation_20261116_183843`.

### Passed

- Full `web_app/tests` suite after the changes: **76 passed, 0 failed**. Coverage includes low-margin rejection/reset, camera URL test routing, configurable age duration, microphone timing values, valid/invalid WAV handling, model loading, sentence composition, and prior app regressions.
- Python compilation for `run_webapp.py`, `microphone.py`, and the coverage/evaluation scripts passed. The current inline JavaScript in `index.html` passed `node --check`.
- Active production model remains `phase2_daily_life/artifacts/expanded_pilot_model.npz`, still 19 labels, SHA-256 `E9218DEC67A4338908EC0FA74E2A16C32CC0AC250C2EE31093FDA0672411BC4F`. Existing eight-label model is preserved. No model was overwritten or deployed from Phase 3.
- The app now rejects raw model score gaps below **0.25**, clears the candidate stability window on a low gap, and shows “Sign not recognized / uncertain; no word was added.” The gap is explicitly described as uncalibrated, not a probability. The check requires the configured consecutive stable windows before suggestions.
- Threshold selection is a coverage/precision tradeoff only: at 0.25, validation accepted 29/38 clips, 26 correct; held-out test accepted 39/57 clips, 35 correct (89.7% among accepted, 68.4% coverage). The original unthresholded held-out result remains 47/57 (82.5%). This does not establish improved total accuracy or unknown-gesture rejection.
- Age observation now defaults to 10 seconds, with 10/15/20-second choices and a save endpoint. This shortens only the observation window; age-model startup is measured separately. The diagnostics now display camera start, first-frame delay, task setup, age-model warm-up, landmark, classifier, stabilizer, frame, age-calibration, composer, and browser-render timings when available.
- Microphone output now has a visible transcript/sentence area for browser and DFR1154 input. Actual recognized words are displayed; absent transcripts remain explicitly empty. The DFR backend reports capture, transcription, and total latency. The local `vosk-model-small-en-in-0.4` and Vosk package are available to the server. A Windows SAPI-generated 16 kHz mono PCM sample saying “Please help me” was transcribed by Vosk as “please help me.” This is a synthetic speech smoke test, not an ESP32 microphone demonstration.
- A one-shot camera status test against the configured `192.168.0.105` timed out. The URL remains editable. No new camera IP was guessed.
- The reproducible 100-label inventory now records **53/100** labels with samples in the separate candidate, and **47** without candidate examples. Candidate counts sum to 704/157/206 train/validation/test clips (629 usable training clips). Detailed per-label counts, sources, signer notes, held-out clips, and suitability are in `phase3_candidates/20261116/coverage_100_report.md` and `.csv`.
- Separate per-class precision/recall/F1 and confusion matrices were derived from saved predictions. On the exact same 57 original-19 held-out source clips, production scored 47/57 (82.5%, macro-F1 0.8218); the 53-class candidate scored 40/57 (70.2%, macro-F1 0.7784). On all 206 candidate test clips it scored 136/206 (66.0%, macro-F1 0.7180) with 25 no-predictions. The candidate remains research-only and must not be deployed. Per-class CSVs and confusion matrices are in `phase3_candidates/20261116/evaluation_reports/20261116`.
- The ISL-CSLTR archive download remains active. Last sampled size: **6,810,607,616 / 8,905,445,444 bytes (76.5%)**. It is sentence-level data; extraction and training wait on inspection of word boundaries, labels, and signer metadata.
- FDMSE-ISL access-request draft is saved at `phase3_candidates/20261116/FDMSE-ISL_ACCESS_REQUEST_DRAFT.md`; it has **not** been sent. The gated CISLR archive was not downloaded.

### Failed or below target

- The 53-label candidate is worse than production on both the matched 19-class subset and its full test split. No training or model replacement is justified by those results.
- Camera status at `192.168.0.105` timed out, so no current live camera connection has been demonstrated.
- The available candidate still lacks 47 of the requested 100 labels. The 53 covered labels are not a production-ready 100-word recognizer.

### Not tested / hardware dependent

- Live webcam or ESP32 frames, live hand/pose detection, actual sign predictions, age calibration, and measured camera/model timing were not tested because the configured ESP32 status request timed out. A live camera session is required for those timing values.
- Physical DFR1154 microphone recording, audio playback/download from the board, browser microphone permission/input, and DFR1154 speaker output were not exercised. Mocked request/WAV tests and the synthetic Vosk sample do not prove hardware operation.
- Unknown gestures were not available as a labeled negative set. The score-gap gate can reject close predictions, but a high-margin out-of-vocabulary movement may still resemble a known class.
- Automatic interpretation of arbitrary speech into ISL signs is not provided; the existing sign references only map exact supported phrases. The new speech panel displays the actual recognized transcript and does not invent a translation.

## Daily vocabulary integration — 2026-11-16

### Passed

- Added 12 everyday and urgent-use words to the existing sentence composer: SLEEP, DOCTOR, TOILET, BATHROOM, FEVER, THIRSTY, TIRED, PLEASE, STOP, WAIT, HOME, and EMERGENCY.
- The sentence page now presents 27 daily-life words. It marks the words that exist in the active camera model as live-trained and marks the rest as sentence-only manual entries. A manual selection is not reported as camera recognition.
- Added reviewed sentence rules for common needs and requests, including “I need a doctor,” “I need to use the bathroom,” “I am thirsty,” “Please wait,” and “Where is the bathroom?”
- Added an Audio Settings action to prepare DFPlayer speech tracks from the current model labels, daily-life words, and reviewed example phrases.
- Generated `audio_cache/signa-daily-life-words.zip` using the installed Microsoft David Desktop voice: 49 WAV tracks total (41 newly generated, plus the 8 previously cached tracks). The ZIP also contains its manifest and microSD copy instructions. The audio cache uses 49 of the 255 available track slots.
- Confirmed the live sentence endpoint composes “I need water,” “I need a doctor,” “I am thirsty,” “Please wait,” “Where is the bathroom?” and “I am going home.” The ZIP download endpoint returned HTTP 200.
- Full browser app test suite: 88 tests passed, 10 skipped because optional PySide6 is not installed. Inline JavaScript passed `node --check`.
- Active camera model remains the existing 19-label `expanded_pilot_model.npz`. No model or training data was modified.

### Hardware dependent / not verified

- DFPlayer is currently not connected in this app session. SIGNA cannot verify the microSD card contents or physical playback. Download the pack, copy its `01` folder to the microSD card root, insert the card, and then use “I copied the pack to the card” in Audio Settings. After that, connect the DFPlayer through its USB-to-UART adapter (not the ESP32 camera COM port) before testing playback.
- The 12 added words are sentence-composer and audio-track options only. They are not trained camera classes, so the live camera cannot recognize them until labeled training examples are collected and a separately evaluated model is built.



## DFR1154 onboard I²S correction — 2026-11-16

### Implemented

- Removed the DFPlayer Mini/COM-port/card-pack controls and UART command endpoints from the active SIGNA web service. COM7 is described only as the ESP32 USB programming/debug interface. Legacy pack files and standalone helper modules remain on disk; the app no longer routes output to them.
- Added a standalone DFR1154 speaker-test Arduino sketch in `Camera_Firmware_SIGNA_SpeakerTest/`. It uses ESP32-audioI2S, HTTP WAV streaming from a laptop URL, and provides play, stop, 0–21 volume, status and separate Wi-Fi/I²S/playback errors on port 81. It does not alter the existing camera firmware file.
- Generated `web_app/audio/dfr1154-speaker-test.wav` as a known 16 kHz mono PCM WAV. Added `/api/speaker/test-url` so SIGNA displays the laptop's current Wi-Fi URL when the service is bound to the LAN. The Audio Settings panel links to the standalone DFR1154 test page.
- DFRobot online example pinout: BCLK GPIO 45, WS/LRCLK GPIO 46, DOUT GPIO 42. The board documentation specifies an MX1.25 connector and 4 Ω / 1.5 W or 8 Ω / 1 W speakers. The TR-WS-2014B is listed at 7.2 Ω ±10%, 1 W; this is close to but nominally below 8 Ω, so it is not called a certified match and should be tested at low volume.
- Created backup folder `firmware_backups/before_dfr1154_audio_url_test_20261116_230443` for the existing camera sketch and relevant app files.

### Not yet verified / gated

- The new Arduino sketch compiled successfully with Arduino-ESP32 core 3.3.12 and ESP32-audioI2S 4.0.1 for `esp32:esp32:esp32s3`, using 16 MB flash, OPI PSRAM, and the 3 MB Huge APP partition. The image is 1,963,759 bytes (62% of the 3,145,728-byte app partition); globals use 60,988 bytes (18% of internal RAM). The default 1.2 MB app partition is too small. The sketch has not been flashed or tested with the physical speaker. Audible output is unverified.
- Dynamic sentence TTS through a laptop-served URL, stop/volume/status through the integrated camera firmware, and both-direction DFR1154 routing remain paused until the standalone physical speaker test is confirmed. The current camera firmware is preserved and remains the working camera image.
- A live network URL can only work when SIGNA is listening on the laptop LAN interface and Windows Firewall permits private-network access. Use the provided Start_SIGNA_WebApp.ps1 launcher, which binds to `0.0.0.0`.

### Verification status

- Python compilation passed. Inline frontend JavaScript passed `node --check`. Browser app suite: 89 passed, 10 skipped because optional PySide6 is not installed.
- Generated test WAV validated as RIFF PCM, 16 kHz, mono, 16-bit, 7.17 seconds. No physical playback pass is claimed.
- Initial Arduino CLI build used the default 1.2 MB app partition and failed size validation. Rebuilding with the DFR1154's 16 MB flash, OPI PSRAM, and 3 MB Huge APP no-OTA partition compiled successfully. DFRobot's board reference specifies 16 MB flash and 8 MB PSRAM. Arduino IDE upload settings must match the successful build described in the speaker-test README.
- Laptop endpoint verification: `/api/speaker/test-url` reports the current LAN URL `http://192.168.0.105:8765/audio/dfr1154-speaker-test.wav`; the endpoint responds HTTP 200 with `audio/wav`. The URL is computed from the currently configured DFR1154 address and can change with the laptop's network.
