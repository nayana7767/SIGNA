# SIGNA Phase 3 Expanded Model Training Report

Generated from the versioned dataset manifest and saved model artifacts. Production inference remains on the existing 19-label model.

## Summary

- Registered target labels: 100.
- Labels with valid training, validation and test data: 42.
- Labels trained: 42.
- Missing labels: 58 — ACCOUNT, ADDRESS, AFTERNOON, AGAIN, ALLERGY, AMBULANCE, APPOINTMENT, ARRIVE, ATM, AUTO, BLOOD, CARD, CASH, COME, COUGH, DANGER, DEPART, DEPOSIT, DONT_UNDERSTAND, EARLY, EMERGENCY, FAR, FEVER, FINISHED, GOODBYE, HEADACHE, HOME, HOSPITAL, HUNGRY, INJURY, LATE, LATER, LEFT, LOST, MONEY, MORE, NAME, NEAR, NOW, NURSE, PAY, PLATFORM, REST, RIGHT, SAFE, SLEEP, SORRY, STAND, STATION, STOMACHACHE, STOP, TAXI, TICKET, TOILET, TRAIN, UNDERSTAND, WASH, WITHDRAW.
- Selected architecture: MLP hidden=32 alpha=1 (seed 11).
- Manifest SHA-256: `67a0a4a377fb6167c9297740cb6ed1bd4cb2193df45b6318d54d9b34093b1455`.
- Extraction records: 680; valid 679; invalid 1.
- The 42-word model is a separate research candidate. It is not automatically selected by the application.

## Evaluation

All target classes use signer-disjoint splits. Training metrics are not test metrics.

| Split | Clips | Correct | Accuracy | Macro F1 | Weighted F1 |
|---|---:|---:|---:|---:|---:|
| Training (unaugmented clips) | 420 | 420 | 100.0% | 100.0% | 100.0% |
| Validation | 84 | 69 | 82.1% | 81.0% | 81.0% |
| Held-out test | 125 | 92 | 73.6% (95% Wilson CI 65.3%–80.5%) | 73.5% | 73.3% |
- Inference latency on held-out feature arrays: median 0.1259 ms, p95 0.2388 ms; this excludes video decoding and MediaPipe extraction.
- Confusion matrix: `models/candidate_expanded/confusion_matrix.csv`; per-class precision/recall/F1/support: `models/candidate_expanded/per_class_metrics.csv`.

### Common 19-word held-out test set

All models are scored on the same 56 held-out clips from three signers for the original 19 labels; any invalid source clip is excluded identically from every model.

| Model | Accuracy | Macro F1 |
|---|---:|---:|
| candidate_expanded_42 | 73.2% | 76.9% |
| production_19 | 83.9% | 83.2% |
| previous_53_candidate | 71.4% | 28.3% |

## Unknown-sign rejection

Validation-selected top-two score-margin threshold: `2.25187`.
- Known validation acceptance: 83.3% (84 samples).
- Out-of-vocabulary validation rejection: 50.0% (20 samples).
- Known held-out test coverage: 71.2%; selective accuracy among accepted known test clips: 89.9%.
- Held-out OOV sign rejection: 53.3% (30 samples from unseen signer groups).
- Limitation: Finite ISL500 held-out signs outside this vocabulary; does not establish rejection of arbitrary gestures, nonsigns, or other datasets.

## Per-word availability and readiness

The 100 target words are registered exactly as in `vocabulary/manifests/target_words.csv`. Pending entries are inventory records excluded from training until their annotation, signer, video/sequence, consent and split requirements are established.

| Word | Valid videos | Signers | Train / validation / test | Pending | Invalid | Readiness |
|---|---:|---:|---:|---:|---:|---|
| ACCOUNT | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| ADDRESS | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| AFTERNOON | 0 | 0 | 0 / 0 / 0 | 14 | 0 | not ready: no valid isolated signer-split video |
| AGAIN | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| ALLERGY | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| AMBULANCE | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| APPOINTMENT | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| ARRIVE | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| ATM | 0 | 0 | 0 / 0 / 0 | 1 | 0 | not ready: no valid isolated signer-split video |
| AUTO | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| BANK | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| BATHROOM | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| BLOOD | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| BUS | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| CARD | 0 | 0 | 0 / 0 / 0 | 14 | 0 | not ready: no valid isolated signer-split video |
| CASH | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| CLOSE | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| COLD | 15 | 15 | 10 / 2 / 3 | 7 | 0 | ready for research candidate |
| COME | 0 | 0 | 0 / 0 / 0 | 7 | 0 | not ready: no valid isolated signer-split video |
| COUGH | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| DANGER | 0 | 0 | 0 / 0 / 0 | 1 | 0 | not ready: no valid isolated signer-split video |
| DEPART | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| DEPOSIT | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| DOCTOR | 15 | 15 | 10 / 2 / 3 | 52 | 0 | ready for research candidate |
| DONT_UNDERSTAND | 0 | 0 | 0 / 0 / 0 | 1 | 0 | not ready: no valid isolated signer-split video |
| DRINK | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| EARLY | 0 | 0 | 0 / 0 / 0 | 1 | 0 | not ready: no valid isolated signer-split video |
| EAT | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| EMERGENCY | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| FAMILY | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| FAR | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| FATHER | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| FEVER | 0 | 0 | 0 / 0 / 0 | 7 | 0 | not ready: no valid isolated signer-split video |
| FINISHED | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| FIRE | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| FOOD | 15 | 15 | 10 / 2 / 3 | 23 | 0 | ready for research candidate |
| FRIEND | 15 | 15 | 10 / 2 / 3 | 6 | 0 | ready for research candidate |
| GO | 15 | 15 | 10 / 2 / 3 | 9 | 0 | ready for research candidate |
| GOODBYE | 0 | 0 | 0 / 0 / 0 | 1 | 0 | not ready: no valid isolated signer-split video |
| HEADACHE | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| HELLO | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| HELP | 15 | 15 | 10 / 2 / 3 | 78 | 0 | ready for research candidate |
| HOME | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| HOSPITAL | 0 | 0 | 0 / 0 / 0 | 20 | 0 | not ready: no valid isolated signer-split video |
| HOT | 15 | 15 | 10 / 2 / 3 | 52 | 0 | ready for research candidate |
| HUNGRY | 0 | 0 | 0 / 0 / 0 | 7 | 0 | not ready: no valid isolated signer-split video |
| I | 14 | 14 | 10 / 2 / 2 | 0 | 1 | ready for research candidate |
| INJURY | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| LATE | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| LATER | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| LEFT | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| LOST | 0 | 0 | 0 / 0 / 0 | 50 | 0 | not ready: no valid isolated signer-split video |
| MEDICINE | 15 | 15 | 10 / 2 / 3 | 6 | 0 | ready for research candidate |
| MONEY | 0 | 0 | 0 / 0 / 0 | 14 | 0 | not ready: no valid isolated signer-split video |
| MORE | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| MORNING | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| MOTHER | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| NAME | 0 | 0 | 0 / 0 / 0 | 25 | 0 | not ready: no valid isolated signer-split video |
| NEAR | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| NIGHT | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| NO | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| NOW | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| NURSE | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| OPEN | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| PAIN | 15 | 15 | 10 / 2 / 3 | 52 | 0 | ready for research candidate |
| PAY | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| PLATFORM | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| PLEASE | 15 | 15 | 10 / 2 / 3 | 2 | 0 | ready for research candidate |
| POLICE | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| PRICE | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| REST | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| RIGHT | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| ROAD | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| SAFE | 0 | 0 | 0 / 0 / 0 | 1 | 0 | not ready: no valid isolated signer-split video |
| SCHOOL | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| SIT | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| SLEEP | 0 | 0 | 0 / 0 / 0 | 23 | 0 | not ready: no valid isolated signer-split video |
| SORRY | 0 | 0 | 0 / 0 / 0 | 24 | 0 | not ready: no valid isolated signer-split video |
| STAND | 0 | 0 | 0 / 0 / 0 | 21 | 0 | not ready: no valid isolated signer-split video |
| STATION | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| STOMACHACHE | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| STOP | 0 | 0 | 0 / 0 / 0 | 27 | 0 | not ready: no valid isolated signer-split video |
| TAXI | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| THANK_YOU | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| THIRSTY | 15 | 15 | 10 / 2 / 3 | 7 | 0 | ready for research candidate |
| TICKET | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| TODAY | 15 | 15 | 10 / 2 / 3 | 7 | 0 | ready for research candidate |
| TOILET | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| TOMORROW | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| TRAIN | 0 | 0 | 0 / 0 / 0 | 26 | 0 | not ready: no valid isolated signer-split video |
| UNDERSTAND | 0 | 0 | 0 / 0 / 0 | 6 | 0 | not ready: no valid isolated signer-split video |
| WAIT | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| WASH | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| WATER | 15 | 15 | 10 / 2 / 3 | 21 | 0 | ready for research candidate |
| WHERE | 15 | 15 | 10 / 2 / 3 | 7 | 0 | ready for research candidate |
| WITHDRAW | 0 | 0 | 0 / 0 / 0 | 0 | 0 | not ready: no valid isolated signer-split video |
| WORK | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| YES | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| YESTERDAY | 15 | 15 | 10 / 2 / 3 | 0 | 0 | ready for research candidate |
| YOU | 15 | 15 | 10 / 2 / 3 | 110 | 0 | ready for research candidate |

## Dataset and reproducibility

- Core target clips: 630 inventoried from the pinned ISL500 revision `bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32`; each source video SHA-256 is recorded in the unified manifest.
- OOV probes: 50 videos across validation and held-out signer groups, separately listed and never used to fit class weights.
- Additional inventories: 932 vocabulary registry rows; 730 pending local-source records; 83 INCLUDE pose-sequence records and 5250 INCLUDE metadata inventory rows remain non-training evidence.
- Pending-source records: AMRITA_SLR 96; EMERGENCY_ISL 258; INCLUDE_OPENHANDS 83; ISLRTC_DICTIONARY 8; ISL_CSLTR 285.
- Exclusion reasons include ISL-CSLTR still images without sequence timing/signer IDs; Amrita signer IDs inferred from filenames; Emergency ISL gloss/participant mapping awaiting review; ISLRTC clips without verified signer splits; and INCLUDE sequences/metadata without the required validated isolated-word signer split.
- FDMSE-ISL: 0 samples imported; research access approval required; none imported. New recordings: 0; no new 15-signer recordings supplied.
- Existing verified landmark caches were reused for 19 + 23 words. Their extraction metadata is retained per sample; sampling, MediaPipe feature contract, normalization, augmentation and model architecture match the existing Phase 2 pipeline.
- Still images, unsegmented sentence videos, unverified signer IDs and unapproved sources are not treated as isolated-word training clips. FDMSE-ISL remains unavailable pending research access approval; no new 15-signer recordings were provided.
- License note: the ISL500 dataset card limits use to research/academic work; the local manifests do not contain signer-consent provenance or fluent-signer semantic review.
- Unrelated nonsign hand movements: not tested because no labeled nonsign recording set was supplied. The OOV evaluation covers only the 10 held-out ISL500 signs listed in the unified manifest.
- Dataset manifest: `models/candidate_expanded/unified_dataset_manifest.json`; extraction details: `models/candidate_expanded/extraction_summary.json`; training/evaluation settings: `models/candidate_expanded/training_config.json`.

## Selection and deployment

`models/model_selection.json` keeps `production_19` as production default. The candidate is marked `research_candidate_not_approved`; no web app settings or production inference code were changed.
If reviewers approve it after reviewing the complete test report, the existing app model setting can be deliberately changed to `models/candidate_expanded/model.npz`, and `model_labels` must be updated from `models/candidate_expanded/label_mapping.json`. Do not switch automatically.

## Limitations and next steps

- 58 target labels have no valid signer-disjoint isolated video samples in the approved current dataset inventory; training them is not supported by current evidence.
- The held-out test split contains only three target-data signers; accuracy confidence intervals are clip-level Wilson intervals and do not capture signer-to-signer variability.
- Candidate recognition accuracy does not establish production robustness, continuous sentence segmentation, clinical reliability, or universal rejection of unknown motion.
- Obtain approved, consented, signer-labeled isolated recordings for missing words; seek fluent ISL reviewer annotation; collect more independent signers; repeat signer-disjoint evaluation before deployment.
