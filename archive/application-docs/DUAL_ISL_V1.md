# Samanvay — ISL Sentence Composer and Dual ISL Recognition

This separately named application runs the existing static and LSTM alphabet models with the DFR1154 camera, MiVOLO age lock, YOLO face/person detection, two-hand MediaPipe tracking, and upper-body pose overlays. It continuously displays results and builds editable fingerspelling text.

[Phase 2](PHASE2.md) adds user-bracketed recording and review for eight isolated signs. The controls and compatibility instructions below still apply.

## Compose and send a sentence

1. Launch the existing app and open **English sentence**. In **Sign labels**, type `ME TOMORROW COLLEGE GO` and press **Add labels** or Enter.
2. Check the draft labels and English preview. **Finish sentence** moves “I will go to college tomorrow.” into **Finished** and clears the draft. **Undo label** and **Clear draft** edit the current draft. An unsupported sequence stays in the draft with an explanation.
3. To send the finished sentence, launch with the SIGNA touchscreen's base URL and use **Send to SIGNA** on that tab. The existing **Live Messages** screen receives the text.

```powershell
.\Run_Samanvay_Dual_ISL_v1.cmd --signa-url http://192.168.1.20
```

Replace the example address with the one shown on SIGNA. The camera address is configured separately with `--stream-url`. Sending uses the firmware's existing `GET /update?message=…` and its acknowledgment. It sends only on a button press and leaves the firmware's letter field alone. The app reports success or failure beside the button.

The composer uses a small set of explicit English rules, including greetings, “How are you?”, “Where are you going?”, going to school, college or home, and requests for water, food or help. For example, `ME WATER WANT` becomes “I want water.” This works from manually entered sign labels and, when configured, stabilized word-model predictions. The **Fingerspelling** tab retains the original alphabet editor. Continuous ISL recognition remains untrained.

### Optional experimental isolated-sign model

The ZIP uses your existing alphabet and age model assets. Manual sentence entry works with the default launch. To use a compatible local Keras model in place of the bundled Phase 2 pilot, supply both arguments below.

```powershell
.\Run_Samanvay_Dual_ISL_v1.cmd --word-model C:\Models\words.keras --word-labels C:\Models\glosses.json
```

- Use a Keras model with a single `float32` input shaped `(batch, 30, 128)` and one softmax probability per label. Input uses the latest 30 consecutive tracked frames at camera cadence. Each frame is `[left_present, left_0_x, left_0_y, left_0_z, …, right_present, right_0_x, …]`. Each side has one mask followed by 21 raw MediaPipe normalized XYZ landmarks in detector order. The entire slot is zero if that side is missing. Left and right follow MediaPipe's reported labels with the chosen mirror setting. The selected hand supplies the continuity anchor. Train with the same feature order, orientation and representative frame timing.
- Supply a JSON array in exact model output order, for example `["<blank>", "WATER", "HELP"]`. Use unique uppercase glosses and one `<blank>` class for non-sign windows. `--validate-models` also checks the optional model's input, label order contract and probability output with synthetic input when both paths are supplied.
- After age locks, the default word confidence threshold is 0.90 (`--word-confidence`). A sign needs six accepted results spanning at least 0.4 seconds. A held sign commits once. A different stabilized sign can commit, and a sustained observed hands-off interval permits the same sign to commit again. Low confidence, a camera outage, or a brief blank cannot rearm it. **Pause / Resume** applies to camera-based commits in both tabs. Manual draft editing remains available.

This optional input is for isolated-sign experiments. ISL500 supplies isolated-word clips, while reliable continuous translation needs validated sign boundaries and evaluation on continuous signing. The app keeps the alphabet outputs separate from sentence labels. [ISL500 dataset card](https://huggingface.co/datasets/ISL500/ISL-DATA)

## Start

Double-click **`Run_Samanvay_Dual_ISL_v1.cmd`** in this folder. It selects the requested existing Python environment and launches `samanvay_dual_isl_v1.py`.

Or run from this folder:

```powershell
& C:/Users/asus/Downloads/ISL_Project/.venv311/Scripts/python.exe .\samanvay_dual_isl_v1.py
```

Defaults are the supplied Downloads project and `http://192.168.18.133:81/stream`. MiVOLO and YOLO initialize in their separate process; the ten-second age window starts only after warmup and a live frame, exactly as in the working reference. Recognition starts after the age controller locks. The camera and landmark display continue during age measurement and afterward.

The existing cached, pinned MiVOLO model is used by default. If it is not cached on another computer, `--allow-model-download` explicitly permits the reference runtime to retrieve it. An unavailable age model is visibly reported; it is not replaced with another estimator. Skip age is an explicit user action and locks age as Unknown.

## What is preserved

The original scripts and pretrained files were not overwritten. `dual_isl_v1/reference_runtime.py` is a byte-for-byte snapshot of `S:/Samanvay/outputs/final_integrated_prototype.py`; its manifest records the source and hash. The new app reuses its age controller/process, face/body crop preparation, age-window deadline, median lock, tracking behavior and overlays. Heavy age inference stops after locking. The hand landmarker is extended to two hands; pose handling remains the reference implementation.

The trusted YOLO checkpoint needs a compatibility setting with the requested environment's newer PyTorch default. That documented setting is scoped to the separate age child process; no checkpoint, installed package, or global `torch.load` function is changed. See [PyTorch serialization documentation](https://docs.pytorch.org/docs/stable/notes/serialization).

Both Keras archives load directly with `compile=False, safe_mode=True`. No model conversion, retraining, configuration rewriting, weight editing, architecture substitution, or confidence fusion is performed.

## Independent alphabet models

| Model | Existing assets | Input | Preprocessing |
|---|---|---|---|
| Static | `models/isl_model.keras`, `models/labels.npy` | float32 `(1,63)` | Subtract wrist XYZ, flatten, divide by max absolute value when nonzero |
| LSTM | `models/isl_lstm_model.keras`, `isl_lstm_pretrained/model/label_encoder.pkl` | float32 `(1,30,63)` | Convert landmarks to float32, subtract wrist XYZ, flatten; no max normalization; latest 30 consecutive valid frames |

Both have 26 outputs. Static labels and the trusted joblib-loaded encoder are verified independently as exactly A–Z, retaining their stored output order. All encoder indices/classes are checked with forward/inverse round trips. The encoder was saved using scikit-learn 1.8.0; the installed version is 1.9.1. The observed warning remains visible and is recorded in `archive/validation/validation_dual_v1/model_validation.json`; no encoder is retrained or rewritten. Mapping checks passed despite that version warning.

The same selected hand supplies both models. Hand selection uses MediaPipe side and palm movement rather than detection-list order. A blue wrist circle marks the selected hand. The dropdown can pin `left` or `right`; `auto` acquires a visible hand and maintains continuity. Missing/invalid hands, side changes, ambiguous crossings, camera reconnection, resolution changes and long frame gaps clear the LSTM sequence. No zero-filled missing-hand frames are appended.

Hand identity is geometric rather than biometric. An indistinguishable replacement hand at the same position cannot be proven to belong to the same person. Default image orientation preserves the working application. The older alphabet demos mirrored their webcam input; compare `--mirror` in controlled labeled tests before changing the camera convention. Age processing always receives the original camera orientation.

## Text controls

The LSTM is the primary source for commits; the static result is an independent reference. Disagreement is displayed without averaging or an agreement gate. Model confidence is the returned probability, not a measured accuracy guarantee.

- **Confidence:** default 0.80; change the spinbox and select Apply, or use `--confidence`.
- **Stabilization:** default six new accepted LSTM results spanning at least 0.4 seconds. Repainting the same result never counts as another vote.
- **Held letters:** one automatic commit per held candidate. Low-confidence flicker, pause, editing and camera gaps do not rearm repeats. A real selected-hand release lasting 0.3 seconds permits an intentional repeated letter. A different stabilized letter can also be committed.
- **Confirm candidate / Ctrl+Return:** explicitly add the current fresh candidate, including a deliberate repetition. No candidate means no insertion.
- **Space, Backspace, Clear:** edit committed text. These do not create model predictions.
- **Pause / Resume / Ctrl+P:** suspend automatic commits. Camera/landmark preview continues. Resume collects a new temporal window.
- **Manual correction:** click in the text editor and type, select, replace or delete at the cursor. A manual edit pauses automatic commits so recognition cannot overwrite corrections; select Resume when ready.
- **Restart age:** restart the preserved calibration process and invalidate old recognition results.
- **Esc / window close:** stop the application and release workers.

The Fingerspelling tab displays the committed letters separately from the current alphabet candidate. Sentence rules use the sign labels in the English sentence tab.

## Responsiveness and status

The camera continuously drains into a single latest-frame slot. Keras inference has one worker and one pending request; an older pending request is replaced by the newest. The main interface does not wait for the LSTM call. Tracking still uses the latest 30 valid selected-hand frames, independent of inference-worker scheduling.

Every request/result carries a generation and timestamp. Hand loss, selection changes, pause/edit actions and camera discontinuities invalidate pending and in-flight results. Results older than 0.8 seconds are discarded. No fresh valid hand means no actionable prediction and no automatic insertion.

Camera, model, hand, pose, age and stabilization status appear in the window. Optional JSONL metrics record independent predictions, buffer size, generations, committed text, timing and capture counters. Metrics are local files and may contain the composed text. No camera images/video are saved by the app.

## Diagnostics and tests

Validate the actual trained models without a camera:

```powershell
& C:/Users/asus/Downloads/ISL_Project/.venv311/Scripts/python.exe .\samanvay_dual_isl_v1.py --validate-models --validation-output ..\archive\validation\validation_dual_v1\model_validation.json
```

Run tests, including real Keras loading and inference:

```powershell
& C:/Users/asus/Downloads/ISL_Project/.venv311/Scripts/python.exe -m unittest discover -s .\tests_dual_v1 -v
```

Finite full live run:

```powershell
& C:/Users/asus/Downloads/ISL_Project/.venv311/Scripts/python.exe .\samanvay_dual_isl_v1.py --headless --duration 80 --metrics ..\archive\validation\validation_dual_v1\new_live_run.jsonl
```

`--no-age` is an explicit diagnostic bypass, not the normal launch mode. `--static-model`, `--lstm-model`, `--static-labels`, `--encoder`, `--project-dir`, `--hand`, `--hand-mode`, `--mirror`, timing settings and `--stream-url` can be configured without editing code. Use `--help` for all options.

The packaged source uses the existing trained files and cached age model at the supplied locations; it does not bundle or replace those weights. The specified environment already had all required dependencies, so it was not changed.

## Previous sentence upgrade verification

- 58 automated tests passed across the camera and recognition suites. They cover the existing alphabet models, the sentence rules and GUI state, prediction stabilization and age gating, the experimental Keras input contract, and SIGNA's existing HTTP message format using a local receiver.
- The `Water__session117__clip006` ISL500 video and its matching H5 annotation were checked locally. The app's tracker produced 18 valid 30-frame inputs from 153 decoded frames. The annotation was checked separately. This exercise verified preprocessing and did not train a model. [ISL500 dataset card](https://huggingface.co/datasets/ISL500/ISL-DATA)
- The configured physical camera URL returned HTTP 404. A local MJPEG replay exercised frame capture, hand and pose tracking, the cached MiVOLO age lock, and the original alphabet inference. With the default configuration, the replay produced no sign labels or sentences from the camera. Delivery to a physical SIGNA touchscreen was not tested.

## Original dual-model verification

**23 integration tests passed**, including actual model loading/inference, both exact preprocessing functions, independent A–Z mappings, shape validation, selected-hand consistency, temporal resets, in-flight result invalidation, age gating, duplicate prevention, intentional repetition, confidence filtering, pause and text editing. The working reference and original assets passed hash checks.

Live DFR1154 testing verified an actual MiVOLO lock, YOLO warmup/face-body inference, hand and pose tracking, both alphabet predictions, 30-frame inference, two simultaneous hand overlays, held-letter suppression, manual keyboard correction, automatic edit pause, Space and Backspace controls. Two default-age sessions locked estimates from two valid age samples each; that preserves the reference behavior and does not establish age accuracy. A separate control test explicitly used `--no-age`.

See **`DUAL_ISL_V1_VALIDATION.md`** and `archive/validation/validation_dual_v1/summary.json` for exact results and limitations. Per-letter signing accuracy, difficult hand crossings, repeat-letter timing under controlled signing, camera unplug/reboot recovery and extended reliability still need structured live validation.
