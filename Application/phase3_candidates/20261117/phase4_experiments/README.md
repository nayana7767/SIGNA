# Phase 4 experiment area

This versioned area contains the consent-aware manifest builder, duplicate auditing, repeatable experiment plan, training/evaluation runner, and regression tests. It does not edit production inference or any existing model.

## Current data gate

The Phase 3 42-class source contains 629 feature-valid target clips, but its source manifests do not provide per-signer consent evidence or fluent-signer label review. Research/academic permission in a dataset card is not recorded as individual consent. The Phase 4 manifest therefore marks these clips as consent-unknown and excludes them from new training. The runner records a blocked status and does not create weights while no eligible records exist.

## Prepare and inspect

```powershell
$app = 'Application'
$python = '%USERPROFILE%\Documents\Codex\SIGNA_Phase2\training-env\Scripts\python.exe'
$project = 'assets/runtime'
Set-Location $app

& $python .\phase3_candidates\20261117\phase4_experiments\build_manifest.py
& $python .\phase3_candidates\20261117\phase4_experiments\audit_near_duplicates.py
& $python .\phase3_candidates\20261117\phase4_experiments\analyze_existing.py
& $python .\phase3_candidates\20261117\phase4_experiments\train_experiments.py --project-dir $project
```

The last command only trains after a row has valid video quality, verified consent evidence, human-reviewed label, confirmed isolated-word timing, and a signer-disjoint split. It saves each run under a timestamped subfolder and chooses configurations/epochs using validation macro F1. Test results are written only after choices are frozen.

## Add consented laptop or ESP32 recordings

Copy `recordings_template.csv` to `recordings.csv` and add one isolated-word video per row. Use `camera_type=laptop_webcam` or `camera_type=esp32_camera`, set a stable signer and recording-session ID, and provide a consent evidence file. Set `consent_status=verified`, `annotation_status=human_reviewed`, `temporal_status=isolated_word_sequence`, and a train/validation/test split that is consistent for that signer. `build_manifest.py` checks file readability, hashes, modality, vocabulary, evidence-file existence, and signer split consistency. Sentence clips and still images are rejected as training sequences.

An evidence file's existence is only an intake check; a responsible reviewer must verify that the consent covers this use, retention, and model training before marking the row verified.

## Re-run automated tests

```powershell
& $python .\phase3_candidates\20261117\phase4_experiments\test_phase4.py
& $python .\phase3_candidates\20261117\test_expanded_pipeline.py
& $python .\phase3_candidates\20261115\test_inventory.py
& $python -m unittest discover -s .\vocabulary\tests
& $python -m unittest discover -s .\web_app\tests
```

The existing web app supports both the laptop webcam and ESP32 MJPEG stream through the same live landmark/model path. `web_app/settings.json` and `models/model_selection.json` retain the production 19-label default. A research model must pass held-out signer testing and human review before any explicit selection change.
