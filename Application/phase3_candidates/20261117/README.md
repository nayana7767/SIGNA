# SIGNA Phase 3 expanded candidate

This directory contains the repeatable dataset preparation, landmark validation, training and evaluation entry points for the 100-word vocabulary. Current evidence supports a 42-label research model. The production model and the earlier 53-label candidate are preserved.

## PowerShell reproduction

```powershell
$app = 'Application'
$python = '%USERPROFILE%\Documents\Codex\SIGNA_Phase2\training-env\Scripts\python.exe'
$project = 'Runtime_Assets'

Set-Location $app
& $python .\phase3_candidates\20261117\prepare_dataset.py
& $python .\phase3_candidates\20261117\extract_expanded.py --project-dir $project --workers 4
& $python .\phase3_candidates\20261117\train_expanded.py
& $python .\phase3_candidates\20261117\test_expanded_pipeline.py
& $python .\phase3_candidates\20261115\test_inventory.py
& $python -m unittest discover -s .\vocabulary\tests
& $python -m unittest discover -s .\web_app\tests
```

The extractor requires `hand_landmarker.task` and `pose_landmarker.task` in `$project`. Existing target landmark caches are reused only when present at their original manifest-derived locations; OOV clips remain separate. The OOV source is the pinned ISL500 revision named in the unified manifest. Preparation verifies each downloaded clip by byte count and SHA-256.

## Outputs

- `models/candidate_expanded/unified_dataset_manifest.json`: 100 target labels, source/sample records, signer splits, hashes and validation status.
- `models/candidate_expanded/landmark_cache/`: candidate-only, hash-addressed landmark caches.
- `models/candidate_expanded/model.npz`: selected 42-label candidate.
- `models/candidate_expanded/metrics.json`, `confusion_matrix.csv`, `per_class_metrics.csv`, `label_readiness.json`, `training_config.json`, `preprocessing.json`, `rejection_config.json`.
- `EXPANDED_MODEL_TRAINING_REPORT.md`: generated evaluation and readiness report.
- `models/model_selection.json`: explicit production default plus candidate status. Candidate remains `research_candidate_not_approved`.

The app still selects its model using `web_app/settings.json`; that file is intentionally unchanged. Review the held-out results before changing `model_path` and `model_labels` manually.
