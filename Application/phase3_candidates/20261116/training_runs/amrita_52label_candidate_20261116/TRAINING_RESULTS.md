# SIGNA Phase 3 candidate — Amrita addition (2026-11-16)

## What was trained

This is a separate, offline 52-label candidate using SIGNA's existing 2,376-feature `PilotModel` input contract. It adds five exact target labels from the Amrita SLR Real Time dataset to the previous 47-label candidate: `NAME`, `SLEEP`, `SORRY`, `STAND`, and `STOP`. The existing desktop application and its 19-label active model were not changed.

The Amrita publisher reports 50 signs, approximately 16 samples per sign, and seven signers. Its record provides a CC BY 4.0 license. The downloaded archive is preserved under `phase3_candidates/20261116/source_data/amrita_slr_v1/`; its SHA-256 is `663997e687fd0beccfe3102fa93864df1e18ac4109c74b4ee71de601eb135f53`.

The five added labels contain 96 source clips: NAME 18, SLEEP 18, SORRY 18, STAND 21, STOP 21. They yielded 66 training, 15 validation, and 15 test rows. Six duplicate source files shared identical content, leaving 90 unique feature-cache files. The same SIGNA extraction pipeline and feature schema were used.

## Results

Selected classifier: Ridge, alpha 100.

| Evaluation subset | Correct | Clips | Accuracy | Macro F1 |
|---|---:|---:|---:|---:|
| Validation, all labels | 87 | 109 | 79.82% | 77.76% |
| Held-out test, all 52 labels | 126 | 156 | 80.77% | 80.09% |
| Original 19-label source subset | 43 | 57 | 75.44% | 79.77% |
| Additional 23 ISL500 labels | 57 | 69 | 82.61% | 85.10% |
| Five INCLUDE labels | 12 | 15 | 80.00% | 84.25% |
| Five Amrita labels | 14 | 15 | 93.33% | 93.14% |

The Amrita subset has only three test clips per label. These results are preliminary and do not establish dependable live-camera accuracy. In particular, the archive has no per-video signer metadata. Signer groups were inferred from repeated filename patterns; the split is not a publisher-provided split and cannot be claimed as verified signer-independent evaluation.

## Scope and limitations

- Coverage is 52 of the requested 100 labels; 48 still have no candidate training examples. The exact remaining list is in `metrics.json`.
- Accuracy is offline replay evaluation. Live camera trials and a fluent Deaf ISL signer's review of the label meanings have not been completed.
- The Amrita split is provisional because signer identities are not recorded per clip in the downloaded archive.
- The candidate is not activated in SIGNA. Its accuracy on the existing 19-label test subset is 75.44%, so it must be compared against the active 19-label model on identical held-out examples before any deployment decision.
- The previous 47-label report and this report preserve the original training runs and artifacts; neither overwrites the active model.

## Reproduction and artifacts

- `train_candidate.py` reproduces model selection and evaluation from the saved source manifests and SIGNA-compatible feature caches.
- `extract_target_subset.py` builds the five-label Amrita manifest and inferred groups.
- `target_inventory.json` records per-label clip and split totals, signer-group inference, and caveats.
- `metrics.json` contains the selected model SHA-256, full predictions, per-label results, source split counts, and preprocessing provenance.
- `candidate_model.npz` is the separate 52-label model artifact.

Dataset source: [Amrita SLR Real Time dataset record](https://data.mendeley.com/datasets/dtg9s785v8/1), CC BY 4.0. Appropriate attribution is required, and the license does not mean the labels have been semantically validated for this application.
