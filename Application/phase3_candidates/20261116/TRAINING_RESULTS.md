# SIGNA 100-label training status — 2026-11-16

## Existing browser app

The old browser app is running at `http://127.0.0.1:8765/` from `Application/web_app/run_webapp.py`. It returned HTTP 200 and the SIGNA page title. Its settings still select `phase2_daily_life/artifacts/expanded_pilot_model.npz` with 19 labels. The active model SHA-256 is `E9218DEC67A4338908EC0FA74E2A16C32CC0AC250C2EE31093FDA0672411BC4F`, unchanged before and after this candidate run. No native desktop app is being used here.

## Separate 53-label experiment

Candidate model: `training_runs/emergency_53label_raw_candidate_20261116/candidate_model.npz`

Training script: `training_runs/emergency_53label_raw_candidate_20261116/train_candidate.py`

- 53 of the 100 requested labels have examples in this combined candidate; 47 have no candidate examples yet.
- Training/validation/test clips: 704 / 157 / 206. Usable training clips: 629.
- Validation-picked classifier: balanced MLP, 32 hidden units, alpha 10.
- Validation: 110/157 (70.1%) accuracy; macro-F1 79.0%; 25 no-prediction clips.
- Held-out test: 136/206 (66.0%) accuracy; macro-F1 71.8%; 25 no-prediction clips.
- Held-out source slices: original 19-label data 40/57 (70.2%); ISL500 additions 48/69 (69.6%); INCLUDE new five 13/15 (86.7%); Amrita new five 13/15 (86.7%); emergency raw five 22/50 (44.0%, with 24 no predictions).
- The original active 19-label model's separate historical test result is 47/57 (82.5%). The 53-label model underperforms it on the matching original-source slice, so this experiment is not suitable for deployment. Do not replace the active model with this candidate.
- The five INCLUDE and five Amrita additions have only three test examples per label; their percentages are preliminary. Amrita signer grouping is inferred from filenames, not verified publisher metadata. The emergency dataset's LOSE-to-LOST mapping needs review from a fluent Deaf ISL signer.
- The existing 19-label vocabulary plus this candidate covers 53 distinct requested labels. The 47 still lacking candidate examples are: ACCOUNT, ADDRESS, AGAIN, ALLERGY, AMBULANCE, APPOINTMENT, ARRIVE, ATM, AUTO, BLOOD, CASH, COME, COUGH, DANGER, DEPART, DEPOSIT, DONT_UNDERSTAND, EARLY, EMERGENCY, FAR, FEVER, FINISHED, GOODBYE, HEADACHE, HOME, HUNGRY, INJURY, LATE, LATER, LEFT, MORE, NEAR, NOW, NURSE, PAY, PLATFORM, REST, RIGHT, SAFE, STATION, STOMACHACHE, TAXI, TICKET, TOILET, UNDERSTAND, WASH, WITHDRAW.

Full per-label predictions, source split counts, hashes, and limitations: `training_runs/emergency_53label_raw_candidate_20261116/metrics.json`.

## Current status of the 100-word request

The candidate is research-only and remains separate from the browser app. More data alone will not ensure high accuracy: examples need compatible full-body video, verified glosses, several consenting signers per target label, and signer-disjoint validation/test splits. FDMSE-ISL is the strongest identified route (2,002 words, 40,033 videos, 20 Deaf native signers), but its official camera data requires a research access request and approval: https://cs.rkmvu.ac.in/~isl/dataset.html. No request was sent.

The public ISL-CSLTR archive (CC BY 4.0) is downloading to `source_data/isl_csltr_v1/ISL-CSLTR Dataset.zip` (expected 8,905,445,444 bytes); it has not completed yet. The resumable downloader is `source_data/isl_csltr_v1/download_isl_csltr.ps1`. Its 700 videos are sentence-level; inspect annotations for true word boundaries and signer IDs before training. Its publisher page says seven signers but describes two native Deaf signers plus four student volunteers, so reconcile the roster before making a signer-count claim: https://data.mendeley.com/datasets/kcmpdxky7p/1.

CISLR is a more directly word-level source (the paper reports 4,765 glosses, 7,050 videos and 71 signers), but averages only about 1.5 videos per word. Its 1.17 GB Hugging Face archive is gated and asks users to agree to share account information; files were not downloaded. Such one-shot coverage is not enough to promise high recognition accuracy: https://aclanthology.org/2022.emnlp-main.707/ and https://huggingface.co/datasets/Exploration-Lab/CISLR/tree/main/CISLR_v1.5-a_videos.

## Reproduce the isolated candidate

From PowerShell, set `$app` to the extracted Application folder and `$python` to `%USERPROFILE%\Documents\Codex\SIGNA_Phase2\training-env\Scripts\python.exe`, then run:

```powershell
& $python (Join-Path $app 'phase3_candidates\20261116\training_runs\emergency_53label_raw_candidate_20261116\train_candidate.py')
```

The script writes only inside that candidate run folder and checks the original active model hash before completion.

## Per-label and 100-label coverage reports — 2026-11-16

- Rebuild the 100-label counts and per-label source/signer/suitability table with `build_coverage_100_report.py`. Outputs: `coverage_100_report.md` and `coverage_100_report.csv`. It reconciles to 704/157/206 total candidate train/validation/test clips and the saved 53-label/47-missing inventory. INCLUDE official inventory rows are shown separately because its pose bundle is not staged in the candidate.
- Rebuild per-class precision, recall, F1, and confusion matrices from saved predictions with `evaluate_candidate_classes.py`. Outputs are under `evaluation_reports/20261116/`. The script verifies that the production model and 53-label candidate are evaluated on the same 57 held-out original-19 source clips before comparing them.
- Matched original-19 test: production 47/57 (82.5%, macro-F1 0.8218); 53-label candidate 40/57 (70.2%, macro-F1 0.7784). Full candidate test: 136/206 (66.0%, macro-F1 0.7180; 25 no-predictions). The candidate remains separate and is not a replacement.
- The ISL-CSLTR archive was still downloading at the last sample: 6,810,607,616 of 8,905,445,444 bytes (76.5%). Keep using `source_data/isl_csltr_v1/download_isl_csltr.ps1` to resume if the current download stops. Do not extract/train until annotations, signer IDs, word boundaries, and archive integrity are inspected.
- The FDMSE-ISL access request is prepared in `FDMSE-ISL_ACCESS_REQUEST_DRAFT.md` and has not been sent. Fill in researcher/institution/contact fields and review data-use terms before sending.


## Additional source screening — 2026-11-16

See [ADDITIONAL_DATASET_SCREENING.md](ADDITIONAL_DATASET_SCREENING.md) for the official INCLUDE metadata inventory (5,250 rows, 28/100 target labels, no new classes among the 47 missing), eight checksummed dictionary clips staged for review only, media decode checks, and the ISL-CSLTR archive status. No newly screened clip was used for training because signer metadata and independent held-out examples are absent. The 19-label production model and 53-label candidate were not modified.



## ISL-CSLTR and additional source audit — 2026-11-16

The ISL-CSLTR archive is now complete and checksum-verified. The detailed audit in [ADDITIONAL_DATASET_SCREENING.md](ADDITIONAL_DATASET_SCREENING.md) finds 687 sentence MP4s, 1,036 word-level stills, but no word timestamps or signer IDs. Its still-image folder has 21 target labels, including four of the 47 labels missing from the 53-class candidate (COME, FEVER, HUNGRY, UNDERSTAND); none is sequence-training-ready. Additional single-clip dictionary examples for eight labels are separately staged and hash-verified but were not used for training. Production remains the unchanged 19-label model; no retraining or deployment occurred.

