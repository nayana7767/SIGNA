# SIGNA Phase 3 training results — 2026-11-15

## Result

A separate 47-class candidate was trained and evaluated using SIGNA's 2,376-feature `PilotModel` input contract. It contains the existing 19 labels plus 28 additional labels. The candidate is an offline artifact only; the running application was not changed.

The selected model is a Ridge classifier with alpha 100.

| Evaluation set | Correct | Clips | Accuracy | Macro F1 |
|---|---:|---:|---:|---:|
| Validation | 78 | 94 | 82.98% | 81.70% |
| Held-out test, all 47 labels | 113 | 141 | 80.14% | 80.12% |
| Existing 19 labels within 47-class test | 41 | 57 | 71.93% | 77.27% |
| 23 additional ISL500 labels | 60 | 69 | 86.96% | 88.25% |
| Five new INCLUDE labels | 12 | 15 | 80.00% | 84.25% |

The lower score on the original 19 labels means this candidate should not replace the active model. Its test split is small, especially for the five INCLUDE labels, and the exact label-to-sign meanings still need review by fluent ISL signers.

## The 28 additional labels and test results

| Label | Correct / test clips |
|---|---:|
| AFTERNOON | 1 / 1 |
| BANK | 2 / 3 |
| BATHROOM | 3 / 3 |
| BUS | 2 / 3 |
| CARD | 3 / 3 |
| CLOSE | 3 / 3 |
| COLD | 3 / 3 |
| DOCTOR | 2 / 3 |
| FAMILY | 3 / 3 |
| FIRE | 3 / 3 |
| FRIEND | 3 / 3 |
| HOSPITAL | 4 / 4 |
| HOT | 1 / 3 |
| MONEY | 2 / 3 |
| MORNING | 3 / 3 |
| NIGHT | 3 / 3 |
| OPEN | 3 / 3 |
| PLEASE | 2 / 3 |
| POLICE | 3 / 3 |
| PRICE | 3 / 3 |
| ROAD | 2 / 3 |
| SIT | 2 / 3 |
| THIRSTY | 3 / 3 |
| TODAY | 3 / 3 |
| TRAIN | 2 / 4 |
| WAIT | 2 / 3 |
| WORK | 3 / 3 |
| YESTERDAY | 3 / 3 |

These per-label percentages are unstable because each label has only one to four held-out clips. A perfect result on one clip does not establish reliable recognition.

## Training data and reproducibility

- The original 19-class training split was reused unchanged.
- ISL500 supplied 345 additional video clips across 23 labels (15 signers per label). They were downloaded with size and source-hash checks, then processed using SIGNA's existing `phase2.extract` pipeline.
- The five additional INCLUDE labels are AFTERNOON, CARD, HOSPITAL, MONEY, and TRAIN. OpenHands pose sequences were converted to the SIGNA feature schema. Their official test examples were kept out of training and validation.
- Split totals: 478 training clips, 94 validation clips, and 141 held-out test clips. All 478 training rows had usable features.
- Detailed predictions, split definitions, feature schema, per-label measurements, and source hashes are in [metrics.json](metrics.json). Source manifests and extraction files are in the adjacent `data`, `cache`, and `isl40_metadata_audit` folders.

Dataset references: [ISL500/ISL-DATA](https://huggingface.co/datasets/ISL500/ISL-DATA); [AI4Bharat INCLUDE/OpenHands pose subset](https://zenodo.org/records/6674324), licensed CC BY 4.0. Source video labels are not a substitute for expert review of ISL meaning.

## Active app status and preservation check

The web app still points to `phase2_daily_life/artifacts/expanded_pilot_model.npz` and lists the original 19 labels. That model's SHA-256 after training is `E9218DEC67A4338908EC0FA74E2A16C32CC0AC250C2EE31093FDA0672411BC4F`, unchanged from before the run. The separate 47-class candidate SHA-256 is `B16AF3CA651BD2235390C92ABA140E794CE92720E61DC9F237D7AE86B8E23BE4`.

## Remaining vocabulary gap

The requested 100-label list has 53 labels with no exact, sufficiently usable examples in the two sources used for this run:

SORRY, STOP, COME, STAND, UNDERSTAND, DONT_UNDERSTAND, NAME, GOODBYE, HUNGRY, SLEEP, REST, WASH, TOILET, MORE, FINISHED, AGAIN, NURSE, EMERGENCY, FEVER, COUGH, HEADACHE, STOMACHACHE, INJURY, BLOOD, ALLERGY, APPOINTMENT, AMBULANCE, SAFE, DANGER, STATION, TAXI, AUTO, TICKET, PLATFORM, ARRIVE, DEPART, LEFT, RIGHT, PAY, CASH, ACCOUNT, ATM, DEPOSIT, WITHDRAW, LOST, ADDRESS, NEAR, FAR, NOW, LATER, EARLY, LATE, HOME.

A metadata-only review of a separate 40-word aggregate showed possible normalized matches for GOODBYE, SORRY, STOP, COME, STAND, and HOME, but only one to six clips per word, source-license/access differences, and no useful signer-independent split. Those examples were not used for this model. The [CISLR repository](https://github.com/Exploration-Lab/CISLR) describes its source dataset as CC BY-NC, while the aggregate's metadata reports differing terms and gated access; verify access and terms from the original dataset before use.

A stronger next source is the official [FDMSE-ISL dataset](https://cs.rkmvu.ac.in/~isl/dataset.html): it reports 2,002 signs, 40,033 clips, 20 deaf native signers, and signer-independent splits, but its camera data is supplied for research on request and requires approval. Its actual vocabulary must be checked against the 53 gaps before planning further training.

## Artifacts

- [47-class candidate model](candidate_model.npz)
- [Detailed metrics and predictions](metrics.json)
- [Candidate training script](train_candidate.py)
- [Downloaded source clips and manifest](data/manifest.json)
- [SIGNA-compatible extracted features](cache/extraction.json)
