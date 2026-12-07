# SIGNA Milestone 1 — Vocabulary Management

## Result

Implemented a separate vocabulary registry and dataset coverage audit under `vocabulary/`. The existing browser app, production model, 8-label model, and 53-label research candidate were not edited by this milestone. No training was run.

The original target list was found in `phase3_candidates/20261116/coverage_100_report.csv`. It contains exactly 100 distinct labels. The registry preserves that source order and assigns stable IDs `SIGNA_001` through `SIGNA_100`; categories remain `Uncategorized` because the source list did not provide categories.

## Existing model mapping protection

- Production model: 19 labels, mapping read directly from `phase2_daily_life/artifacts/expanded_pilot_model.npz`; SHA-256 `e9218dec67a4338908ec0fa74e2a16c32cc0ac250c2ee31093fda0672411bc4f`.
- Research candidate: 53 labels, mapping read directly from `phase3_candidates/20261116/training_runs/emergency_53label_raw_candidate_20261116/candidate_model.npz`; SHA-256 `d102e4c5c29ba9815b707b6856baefaf8759c4b184f4a1291cc3fe47c54da433`.
- Each registry word stores its actual class index for either model when present. No indices were inferred from alphabetic order. The mapping snapshot and model-file hashes are regression-tested.
- The 100-word registry is metadata only. Registering a word does not add a class to either model or change live inference.

## Dataset coverage

The common manifest contains 932 source-backed records: 647 locally readable word-video records from source datasets whose native identifiers are outside the four-source enum, plus 285 readable ISL-CSLTR archive images. Unsupported sources retain their real names; they are not mislabeled as an approved source.

| Inventory | Evidence found | Coverage treatment |
| --- | ---: | --- |
| ISL500 | 285 local word videos; 19 labels; 15 known signers | Source identifier is outside the allowed source enum; annotation, consent, and temporal review remain pending |
| Amrita SLR | 96 local word videos; 5 labels; 8 known signer IDs | Source identifier is outside the allowed source enum; review remains pending |
| Emergency ISL | 258 local word videos; 5 labels; 26 known signers | Source identifier is outside the allowed source enum; review remains pending |
| ISLRTC dictionary clips | 8 local word videos; signer IDs absent | Source identifier is outside the allowed source enum; review remains pending |
| ISL-CSLTR | 285 images across 21 target labels in the source archive | Counted as images; excluded from sequence training |
| INCLUDE | 5,250 metadata rows | No media files were found at the inventory-relative paths under this project; rows were not fabricated into sample records |
| FDMSE-ISL | No samples imported | Existing audit says access approval and license checks are required |

Of the 100 registered words, 43 have at least one source-backed video or image record and 57 have no sample records. All 932 records have one or more training blockers. There are 0 missing or unreadable referenced files, 0 valid sequence-training samples, and 0 labels ready for training. The 285 still images cannot satisfy the sequence model’s training requirements. The remaining records cannot pass source, consent, annotation, and verified-timing checks yet. `READY_FOR_HUMAN_REVIEW` is only emitted for a metadata-complete sequence candidate; it never means ready for training.

## Files created

- `vocabulary/__init__.py`
- `vocabulary/vocabulary_manager.py`
- `vocabulary/coverage_report.py`
- `vocabulary/bootstrap.py`
- `vocabulary/README.md`
- `vocabulary/config/vocabulary.json`
- `vocabulary/config/model_mapping_snapshot.json`
- `vocabulary/config/source_provenance.json`
- `vocabulary/manifests/target_words.csv`
- `vocabulary/manifests/samples.csv`
- `vocabulary/reports/vocabulary_coverage.csv`
- `vocabulary/reports/vocabulary_summary.json`
- `vocabulary/reports/sample_audit_issues.csv`
- `vocabulary/reports/dataset_inventory.json`
- `vocabulary/tests/test_vocabulary_manager.py`
- `vocabulary/tests/test_coverage_report.py`
- `vocabulary/tests/__init__.py`
- `MILESTONE_1_REPORT.md`

No pre-existing files outside the new `vocabulary/` folder were changed.

## Validation

Using `Runtime_Assets\.venv\Scripts\python.exe`:

- Vocabulary manager and coverage tests: **29 passed**.
- Existing web-app regression suite: **76 passed**.
- Regression checks confirmed the production 19-class and candidate 53-class label indices and model hashes match the captured snapshots.
- The generated report has 100 rows, 43 `PENDING_REVIEW`, 57 `NO_TRAINING_SAMPLES`, 285 image records, 0 valid sequence samples, and 0 missing files.

## Commands

Run these from the `Application` directory in PowerShell:

```powershell
$python = 'Runtime_Assets\.venv\Scripts\python.exe'
& $python -m vocabulary.vocabulary_manager import
& $python -m vocabulary.vocabulary_manager list
& $python -m vocabulary.vocabulary_manager add NEW_WORD --category 'Daily Needs'
& $python -m vocabulary.vocabulary_manager search WATER
& $python -m vocabulary.coverage_report
& $python -m unittest discover -s vocabulary\tests -v
```

Replace `NEW_WORD` with a word not already registered. The import command is idempotent and retains established IDs, model indices, counts, and inactive historical words. Deactivation is available with `python -m vocabulary.vocabulary_manager deactivate WORD`.

## Remaining blockers and next milestone

The system has not approved a sequence-training source for the newly registered labels. Obtain dataset access/license approvals, signer and consent records, human-reviewed gloss labels, and verified word-level temporal annotations before treating any records as trainable. The ISL-CSLTR images can support image review but not the existing sequence architecture. INCLUDE currently contributes metadata only, and FDMSE-ISL remains approval-gated.

Recommended next milestone: **SIGNA Data Collection Studio**, with laptop webcam and ESP32 capture, 15 signer profiles, consent tracking, annotation and timing review, and direct export to this manifest.
