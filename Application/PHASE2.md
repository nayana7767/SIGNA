# SIGNA Phase 2

## Record and compose

Extract the ZIP and run `Run_Samanvay_Dual_ISL_v1.cmd` in `Application`. The launcher uses the original ISL Project Python environment and model assets under Downloads. The bundled pilot uses NumPy and the existing MediaPipe tracker. [Original app and asset setup](DUAL_ISL_V1.md#start)

1. Open **English sentence** and wait for a live camera and the age lock. Keep your shoulders and hands in view.
2. Select **Record sign**, perform one sign, then select **Stop recording**. A recording can last up to 12 seconds.
3. Check the suggested label. Select **Add suggestion** to append it, record again, or enter a label manually. Finish the draft with **Finish sentence**.
4. To send the finished English to SIGNA, launch with `--signa-url` followed by the touchscreen's base URL and select **Send to SIGNA**. The camera defaults to the working stream at `http://192.168.18.133:81/stream`. Set `--stream-url` for a different camera URL.

The pilot vocabulary is **GO, HELLO, I, SCHOOL, THANK_YOU, TOMORROW, WHERE, YOU**. Confirming `I TOMORROW SCHOOL GO` produces “I will go to school tomorrow.” The existing manual `ME TOMORROW COLLEGE GO` example also works. `--no-pilot` hides the pilot controls. Supplying the existing `--word-model` and `--word-labels` arguments selects the legacy Keras word-model path.

The model chooses among eight isolated signs from a recording you bracket. Review its suggestions, including when the sign you performed falls outside that list. Continuous ISL recognition and real-camera accuracy remain unmeasured. The model and dataset are intended for research and academic use. [ISL500 dataset card](https://huggingface.co/datasets/ISL500/ISL-DATA)

## Signer-independent evaluation

I used 120 original ISL500 clips, one clip per label for each of 15 source signer IDs. The subset uses the publisher's `Videos/UserNNN` folders for signer IDs and filenames for labels. The split was fixed before training. The training code selected the model using the two validation signers, then evaluated the saved model on three separate test signers. [Pinned ISL500 source](https://huggingface.co/datasets/ISL500/ISL-DATA/tree/bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32)

| Split | Signers | Clips | Result |
| --- | --- | ---: | --- |
| Train | User001–User010 | 80 | All 80 usable |
| Validation | User011–User012 | 16 | 14/16 correct (87.5%) |
| Test | User013–User015 | 24 | 20/24 correct (83.3%), macro F1 0.838 |

Held-out signer results were 6/8, 7/8 and 7/8. `GO`, `HELLO`, `SCHOOL`, `WHERE` and `YOU` each scored 3/3. `I` and `THANK_YOU` each scored 2/3, and `TOMORROW` scored 1/3. Both missed `TOMORROW` clips were classified as `WHERE`. One `I` clip yielded too few tracked hand frames and counts as an error. With only three clips per class, these scores are sensitive to individual clips. The [metrics file](phase2/metrics.json) lists every prediction, tracking failure and confusion count.

The pilot uses the app's two-hand and upper-body tracker. It represents each recording with 16 ordered time steps, hand shape, wrist position relative to the shoulders, and summary statistics. Validation selected a ridge classifier from six candidates. Reflection and time-crop augmentation use training clips only. At inference, the model averages the scores from the recording and its reflection.

## Reproduce

Run from `Application` in PowerShell. The original videos require about 1.93 GB. The ZIP includes the exact [clip manifest](phase2/manifest.json), [trained weights](phase2/pilot_model.npz), and the scripts. Videos and extracted landmark caches are kept outside the package. The run used Python 3.11.9, MediaPipe 1.0.1, OpenCV 4.10.0, NumPy 2.4.6 and scikit-learn 1.9.1. The metrics include the two MediaPipe task hashes.

```powershell
$project = 'C:\Users\asus\Downloads\ISL_Project'
$islPython = Join-Path $project '.venv311\Scripts\python.exe'
& $islPython -m phase2.fetch --data ..\isl500-data
& $islPython -m phase2.extract --data ..\isl500-data --cache ..\isl500-landmarks --project-dir $project
& $islPython -m phase2.train --manifest ..\isl500-data\manifest.json --cache ..\isl500-landmarks --output ..\pilot-run
& $islPython -m unittest discover -s tests_dual_v1 -v
& $islPython -m unittest discover -s tests -v
& $islPython -m phase2.replay --data ..\isl500-data --project-dir $project
```

`fetch` checks each video against the pinned SHA-256. `train` verifies that all expected signer/class pairs are present and that no video hash repeats. The replay uses four selected test clips for an end-to-end smoke test. Its result is separate from the 24-clip evaluation.

## Application verification

- The four replayed clips yielded `I TOMORROW SCHOOL GO` through the recording and confirmation controls. The app finished “I will go to school tomorrow.” and delivered it through the existing SIGNA HTTP interface to a local receiver. The same run exercised the MiVOLO age lock and both alphabet models.
- The physical camera at `http://192.168.18.133:81/stream` delivered 599 decoded frames with zero decode errors during the connectivity check. The scene contained no tracked hands or poses, so the run verifies the stream and decode path. The physical TFT was outside the loopback test.
- A repeat training run from the landmark cache reproduced both the model and metrics file byte for byte. [Replay and camera evidence](phase2/verification.json)
