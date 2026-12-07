# Validation — 30 October 2026

## Automated checks

27 automated tests passed. The detailed run is saved in `archive/diagnostics/test_results.txt`.

Coverage includes length-delimited multipart parsing with byte-by-byte fragmentation and coalesced frames; incorrect MIME/status; malformed or oversized headers/JPEG lengths; incomplete streams; read stalls and continuous junk that never forms a valid frame; reconnect after close and HTTP errors; fresh unique frames; stale rejection; latest-frame overwriting; reader cleanup; valid/invalid age samples; face loss/replacement; ambiguous acquisition; minimum sample count and elapsed measurement time; immutable age lock and explicit reset; discontinuous sign clips; face/body crop separation and BGR input; age inference stopping before ISL; import/help without AI dependencies; and original ISL preprocessing/prediction preservation.

The 30-frame numeric preprocessing check produced `(30, 154)` landmark features and `(30, 3, 128, 128)` visual input. Landmark output matched the recovered implementation exactly for the tested input. The relevant function syntax trees also match. Model weights were not available, so this is not a trained-model output comparison.

All delivered Python files passed compilation. Recovery hashes were compared with the source files in Downloads.

## Live camera checks

These were read-only checks against the address recovered from the DFRobot scripts. No firmware uploads, device resets, camera setting changes, saved images or video were involved.

| Check | Observed result | Evidence |
|---|---|---|
| `http://192.168.18.133/stream` | Valid HTTP multipart MJPEG; boundary `frame`; decoded 640×480 JPEG | `hardware_probe.json` |
| Same host, port 81 | No connection before configured timeout | `hardware_probe.json` |
| `/status` | PSRAM true, width 640, height 480 | `hardware_status.json` |
| Capture only, nominal 15 seconds | 335 frames consumed; ~22.3 average FPS including startup; 0 failures/decode errors | `archive/diagnostics/hardware_metrics.jsonl` |
| Artificially slow consumer, ~6 seconds | 148 frames decoded, 28 consumed, 119 overwritten; median local frame age ~16 ms, maximum ~62 ms | `archive/diagnostics/hardware_slow_consumer.json` |
| MediaPipe IMAGE, 10.016 seconds | 224 frames processed, ~22.36 FPS; 0 tracking/decode errors | `archive/diagnostics/hardware_tracking_image.jsonl` |
| MediaPipe VIDEO, 10.015 seconds | 260 frames processed, ~25.96 FPS; 0 tracking/decode errors | `archive/diagnostics/hardware_tracking_video.jsonl` |

Both tracking runs used the existing `Downloads/ISL_Project/.venv311` environment and its real hand/pose task models. Both recorded zero hands and zero poses. This validates model creation, image conversion, timestamped VIDEO invocation, feature extraction's absent-landmark path, and cleanup against a live stream. It cannot establish hand jitter, two-hand continuity, pose quality or signing accuracy.

The sequential IMAGE/VIDEO measurements had different stream pauses and are not a controlled performance comparison. Do not infer a guaranteed speedup. A camera-only periodic sample observed roughly 765 ms since the latest decoded frame; the IMAGE run had a longer brief pause. Neither crossed the configured reconnect watchdog. The code reports these pauses and prevents an ISL clip spanning gaps above its configured threshold; the cause of the pauses was not established.

Local receiver age starts when the final JPEG bytes arrive on the PC. It excludes exposure, camera encoding and network transit. Source timestamps, where supplied, have no established clock synchronization. Clock granularity in the measured environment is visible in the logs. The numbers do not establish true end-to-end latency.

## Full inference limitations

The requested Python scripts are recovered. Required `TwoStreamTransformer` source and `best_model_new.pth` were not found in accessible searched project files. The selected Downloads project has other Keras/LSTM models; these are not replacements. Full MiVOLO inference was also not run against a complete compatible model installation. The refactored face/body path is tested using injected detector/model outputs.

Accordingly, the following are implemented but not validated for real predictions: age accuracy/category assignment, same-subject behavior during real face crossings, and combined age-plus-ISL recognition. Full checkpoint/model compatibility, sign accuracy and combined CPU/GPU performance remain unverified.

## Required next physical sessions

1. Restore the original TwoStream source/checkpoint/config/class metadata and a complete compatible MiVOLO installation. Verify the same labeled saved clips with original and refined preprocessing/inference, then live signing with timestamped clips.
2. Run controlled single/two-hand gestures, hand crossings, fast motion, occlusion and different lighting/distances. Compare IMAGE and VIDEO on equivalent recordings, measuring recognition accuracy and missed tracking.
3. Measure real face age estimates for one subject, an ambiguous two-face scene, loss/reacquisition and subject replacement. Confirm reset behavior and Unknown handling. Geometric tracking does not establish personal identity when people replace each other in the same location.
4. Reboot or disconnect the physical camera during capture, then reconnect Wi-Fi. Confirm clean recovery and clip reset. Repeat longer runs to assess the pauses observed here.
5. Use a visible timer or synchronized timestamps to measure exposure-to-result latency. Compare clip cadence with the training data before tuning resolution, frame skipping or temporal sampling.
