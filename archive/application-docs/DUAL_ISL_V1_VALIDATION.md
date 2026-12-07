# Dual ISL v1.0 — actual validation results

Date: 30 October 2026. Interpreter: `C:/Users/asus/Downloads/ISL_Project/.venv311/Scripts/python.exe`.

## Passed

| Validation | Result / evidence |
|---|---|
| Static archive loading | Original `isl_model.keras`, input `(None,63)`, output `(None,26)`; real inference passed |
| LSTM archive loading | Original `isl_lstm_model.keras`, input `(None,30,63)`, output `(None,26)`; real inference passed |
| Static mapping | Stored labels are A–Z; original order retained |
| Temporal mapping | Trusted encoder loaded with joblib; A–Z classes and all 26 forward/inverse mappings verified |
| Encoder version difference | Warning observed: saved scikit-learn 1.8.0, installed 1.9.1; recorded rather than hidden |
| Automated integration suite | **23 tests passed**, `archive/validation/validation_dual_v1/test_results.txt` |
| Original preservation | 16 existing source/asset files checked against initial hashes; all unchanged, including the two pretrained archives and the working S: reference |
| Live default-age pipeline | Actual MiVOLO/YOLO loaded, warmed up and locked an estimate; hand/pose tracking and both alphabet predictions ran |
| Live window | Camera view, selected-hand marker, both-hand and upper-body overlays, age/status panels, independent confidence display and candidate/text controls rendered |
| Composer UI | A model-emitted B committed once and remained a single B during the observed hold; a native keyboard correction paused auto-commit; Space and Backspace changed test text correctly |

The model-only validation uses synthetic inputs solely to exercise models; those outputs are never displayed as real recognized signs or added to the composer. Automated tests use synthetic landmarks/predictions for deterministic cases. Those are distinct from the live results below.

## Live corrected default-age run

Source: `archive/validation/validation_dual_v1/live_pipeline_run3.jsonl`; the configured 80-second run excludes some initialization, while the recorded total span includes it.

- 1,428 tracked camera frames over a recorded 88.187 seconds, including startup.
- 219 frames with a detected hand; 476 frames with a detected pose.
- YOLO/MiVOLO became ready, then the preserved ten-second controller locked an estimate of approximately 19.9 years from two valid samples. This is an uncalibrated model estimate, not a verified age.
- 69 inference requests completed. Periodic logs captured both static outputs and three LSTM outputs after a full 30-frame window.
- Observed LSTM periodic confidences topped out around 70.7%, below the configured 80% commit threshold. Text correctly remained empty in that run.
- No model errors, camera reconnect failures or JPEG decode errors were recorded in the corrected run. Missing/gapped hand sequences were reset.

## Live UI and controlled input checks

The first full-age UI session also locked a real age estimate, displayed live tracking, and recorded up to two hands. It was closed after inspecting the layout. A separate UI control run explicitly disabled age to test recognition and editing independently; it does not replace the default-age validation above.

`archive/validation/validation_dual_v1/ui_controls.jsonl` records:

- 2,172 tracked camera frames; up to two simultaneous detected hands; 1,886 hand-containing frames and 502 pose-containing frames.
- 282 completed alphabet inference requests. Periodic logs captured 35 static results and 30 temporal results. The 30-frame buffer was reached.
- A high-confidence model output B stabilized and committed at about 19.7 seconds. The text remained B through the observed hold until manual input at approximately 54.1 seconds.
- A native keyboard test inserted a lowercase t, producing `Bt`, and automatically paused commits. Space produced `Bt `; Backspace restored `Bt`. These are test edits, not model predictions.
- No model, reconnect or decode errors were recorded. LSTM calls observed in the UI took roughly 125–155 ms; the separate inference worker kept the camera/tracking interface running. Periodic timings are the latest call durations, not a benchmark distribution.

The computer-use tool's Unicode text injection did not enter characters in this Tk environment; native keyboard input worked and was the basis of the successful manual-edit check. A potential redraw/edited-text race was also repaired and covered by a regression test. The final layout was visually checked after resizing the video container and editor so the controls/footer fit.

## Fixes established by live testing

1. Concurrent TensorFlow initialization from MediaPipe startup and the inference thread caused a Python module-lock error in the first development run. Initialization is now ordered so the MediaPipe/TensorFlow import finishes before starting the Keras worker. Corrected live runs loaded both models without that error.
2. The requested environment's PyTorch default rejected the existing trusted YOLO checkpoint with the reference loader. A documented loader compatibility environment setting is now restricted to the age child process. The original reference code, model files and inference logic remain unchanged. Corrected live runs loaded the detector and MiVOLO and produced actual age samples. [PyTorch serialization reference](https://docs.pytorch.org/docs/stable/notes/serialization).

The local files `live_full_pipeline.jsonl` and `live_pipeline_run2.jsonl` are development failure traces, retained for diagnosis. They are not counted as passing validation and are omitted from the curated delivery archive.

## Still requires controlled live verification

- **Accuracy for each alphabet class.** No ground-truth A–Z test set was supplied or collected. A high confidence value or a committed model output is not proof of a correct letter. The two models sometimes disagreed; this is intentionally visible and does not change the primary LSTM policy.
- **Hand identity at crossings/replacement.** Two-hand tracking/overlays and resets were observed; geometrically ambiguous swaps still need scripted tests. Handedness and mirror orientation should be checked with labeled input.
- **Repeat-letter usability.** Unit tests cover release, explicit confirmation and held-letter prevention; long scripted fingerspelling sessions should assess natural release timing and mistaken transitions.
- **Age calibration.** Actual locks used two valid samples per default-age run, preserving the reference's deadline behavior. Age correctness and robustness across subjects/lighting were not established.
- **Physical recovery and soak tests.** No camera reboot, power removal or controlled Wi-Fi interruption was performed. Existing capture tests cover simulated disconnect/stall behavior; extended combined operation and physical recovery need further sessions.

No models were retrained or substituted. No camera settings/firmware were changed. No camera photos or video were saved. Optional JSONL logs contain model results and composed test text only.
