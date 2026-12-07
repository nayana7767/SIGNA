# SIGNA Phase 4 — Implementation and Accuracy Review

Date: 2026-11-17  
Project: `Application`

## Decision

**No new model was trained.** The Phase 3 data provides 629 feature-valid target clips, but the source manifests do not provide verifiable individual consent or human-reviewed ISL labels. The Phase 4 requirement says only consented, correctly labeled isolated-word sequences may be used for training. Research/academic use permission does not establish per-signer consent, so all existing clips are `consent_status=unknown` in the Phase 4 manifest and the training runner correctly reports zero eligible training records. This prevents an unsupported accuracy claim and leaves production unchanged.

The Phase 3 42-label candidate and production model are the prior measured models in the comparison below; they are not Phase 4 results. The source dataset card states research/academic use and contains no per-signer consent evidence in the inspected data-card text. [ISL500 dataset card](https://huggingface.co/datasets/ISL500/ISL-DATA/blob/bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32/README.md)

## What was inspected

- The current candidate uses the `PilotModel` runtime: standardized 2,376-value features, one 32-unit ReLU hidden layer, and a linear output layer. The prior search selected an MLP with L2 `alpha=1`; an `alpha=10` L-BFGS trial did not converge.
- Features come from `dual_isl_v1.pilot.describe`: 16 time samples, two hand slots, wrist and palm-normalized hand geometry, and shoulder-relative wrist positions. Training used mirroring and four temporal trims. The same feature function and model schema are used for live prediction.
- The training set is balanced at 10 clips per class, so inverse-frequency class weights would all equal 1.0 and would not address the observed overfit. The planned Phase 4 runner applies inverse-frequency sample weights only when the incoming dataset is imbalanced.
- Production receives frames through the existing `LiveRecognizer`, using either `LaptopWebcam` or `MJPEGCamera` for the ESP32 Wi-Fi MJPEG stream. Both paths feed the same landmark and recognition pipeline.
- Phase 3 had signer-disjoint splits: 10 train signers, 2 validation signers, 3 test signers. There are 420 train clips, 84 validation clips, and 125 valid test clips across 42 classes. One target clip was excluded for too few tracked hand frames.

## Phase 4 changes

All new work is in `phase3_candidates/20261117/phase4_experiments/` and new top-level report files. No existing model, `web_app/settings.json`, or production inference code was edited.

- Added a schema-v2 manifest with sample ID, label, signer, session, source, file path/hash, camera type, modality, consent, annotation, temporal status, quality status, split, and training eligibility. It retains source inventory rows while excluding unreviewed items.
- Added a recording intake template for laptop-webcam, ESP32-camera, and approved public-dataset videos. It requires a stable signer/session, explicit split, verified consent evidence, human-reviewed label, and isolated-word temporal status; it checks video readability and rejects still images/sentence clips as sequence samples.
- Added exact SHA duplicate checks and a landmark-feature near-duplicate screen. The current screen found **0 exact duplicate pairs and 0 near-duplicate candidates** among the 629 valid target clips. Near-duplicate screening is a heuristic; it does not prove clips are independent.
- Added a consent-gated, timestamped experiment runner. When eligible clips exist it searches smaller MLP widths and L2 strengths, uses validation macro F1 for epoch stopping and model selection, applies sample weights only if labels are imbalanced, records full run artifacts, calibrates temperature and rejection thresholds on validation only, and reports test results after choices are frozen.
- The runner's no-consent gate was executed and tested. Its eligible-data training branch was syntax-compiled but could not be exercised because the manifest currently has zero eligible samples; no Phase 4 weights, history, validation/test results, or new candidate model were fabricated.
- **No dropout** is used because the exported `PilotModel` format has a single ReLU hidden layer and no dropout operation. A learning-rate schedule is also omitted; the planned Adam runs use a fixed rate to keep the initial experiment controlled.
- Added model-selection behavior in the runner that keeps production model selection manual. Since no eligible Phase 4 candidate exists, no Phase 4 selector entry was added to the live application.

## Measured results

### Existing models on the common held-out 19-word set

All three models were scored on the same 56 valid clips (one source test clip was excluded identically due to insufficient hand tracking).

| Model | Correct | Accuracy | Macro F1 |
|---|---:|---:|---:|
| Production 19-label model | 47/56 | 83.9% | 83.2% |
| Existing Phase 3 42-label candidate | 41/56 | 73.2% | 76.9% |
| Existing prior 53-label candidate | 40/56 | 71.4% | 28.3% |

### Existing Phase 3 42-label candidate

| Split | Correct | Clips | Accuracy | Macro F1 |
|---|---:|---:|---:|---:|
| Training | 420 | 420 | 100.0% | 100.0% |
| Validation | 69 | 84 | 82.1% | 81.0% |
| Held-out test | 92 | 125 | 73.6% | 73.5% |

The training-to-test gap indicates overfitting. The 42-label candidate underperforms production on the shared 19-word test set and is not ready for production.

### Confidence and unknown-sign rejection

The existing validation-selected top-two raw score-margin threshold was reused unchanged (`2.251869...`); the test set was not used to select it. Phase 4 recomputed confidence and latency only, without fitting or tuning the model.

- Known held-out clips rejected: **36/125 (28.8%)** false rejections.
- Out-of-vocabulary held-out signs accepted as known: **14/30 (46.7%)** false acceptances.
- Out-of-vocabulary held-out signs rejected: **16/30 (53.3%)**.
- Known top-1 softmax score: mean 0.888, median 0.979, p10 0.618, p90 1.000.
- OOV top-1 softmax score: mean 0.783, median 0.795, p10 0.535, p90 0.995.
- These softmax values are normalized model scores, **not calibrated probabilities of correctness**.
- Model scoring latency on cached landmark features: median 0.073 ms, p95 0.132 ms. This excludes video decoding and MediaPipe landmark extraction.
- The OOV probe covers 10 held-out ISL500 signs. Unrelated nonsign movement has no labeled recording set and remains untested.

Per-class test precision, recall, F1, support and confusion matrix remain available in the Phase 3 evaluation artifacts linked below. No new Phase 4 per-class model results exist because no Phase 4 model was trained.

## Data readiness

- 100 target words remain registered; 42 have the prior Phase 3 signer-separated data. The other 58 still lack valid signer-independent isolated-word training and evaluation data.
- Phase 4 manifest contains 1,410 inventory records, including target samples, pending sources, and OOV-only evaluation samples. **0 are eligible for Phase 4 training** until consent and review evidence are recorded.
- The 629 existing target clips have valid Phase 3 feature caches, but unknown consent and pending fluent-signer label review. They are not counted as Phase 4 training samples.
- FDMSE-ISL remains unimported pending research access approval. No new laptop/ESP32 recordings from 15 signers were supplied.
- `camera_type` for the existing public clips is `not_reported`; the intake schema supports laptop webcam and ESP32 camera metadata for future recordings.

## Reproduction and validation

From PowerShell:

```powershell
$app = 'Application'
$python = '%USERPROFILE%\Documents\Codex\SIGNA_Phase2\training-env\Scripts\python.exe'
$project = 'Runtime_Assets'
Set-Location $app

& $python .\phase3_candidates\20261117\phase4_experiments\build_manifest.py
& $python .\phase3_candidates\20261117\phase4_experiments\audit_near_duplicates.py
& $python .\phase3_candidates\20261117\phase4_experiments\analyze_existing.py
& $python .\phase3_candidates\20261117\phase4_experiments\train_experiments.py --project-dir $project
& $python .\phase3_candidates\20261117\phase4_experiments\test_phase4.py
```

The training command currently writes `run_status.json` with `blocked_no_consent_verified_training_samples`; it will not write model weights until eligible recordings are added to `recordings.csv` from the provided template.

Automated checks: **10 Phase 4 tests passed**, **7 Phase 3 candidate tests passed**, **6 candidate-inventory tests passed**, **29 vocabulary tests passed**, and **89 web-app tests passed; 10 web-app tests were skipped**. Python syntax compilation passed. The web-app tests confirm the existing webcam and ESP32/MJPEG functionality remains covered.

## Recommendation

Keep the production 19-label model as default. Do not promote the existing 42-label candidate. The next accuracy experiment requires consent evidence, human-reviewed isolated-word annotations, and additional signer-independent clips; then run the planned early-stopped, regularized models and compare them on the same held-out signers before any explicit model-selection change.

## Artifact links

- Phase 4 experiment code and recording schema: `phase3_candidates/20261117/phase4_experiments/`
- Phase 4 provenance manifest: `phase3_candidates/20261117/phase4_experiments/dataset_manifest.json`
- Near-duplicate audit: `phase3_candidates/20261117/phase4_experiments/near_duplicate_review.json`
- Existing candidate confidence analysis: `phase3_candidates/20261117/phase4_experiments/existing_candidate_test_analysis.json`
- Existing Phase 3 full report: `EXPANDED_MODEL_TRAINING_REPORT.md`
- Existing per-class metrics: `models/candidate_expanded/per_class_metrics.csv`
- Existing confusion matrix: `models/candidate_expanded/confusion_matrix.csv`
