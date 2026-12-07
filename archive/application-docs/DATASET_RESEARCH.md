# SIGNA 100-label dataset search — 2026-11-16

## Current candidate coverage

The separate experimental candidate now covers 53 of the requested 100 labels: the 19 existing labels plus 23 ISL500, five INCLUDE, five Amrita SLR, and five emergency classes, with one provisional LOSE-to-LOST mapping. The existing browser app remains configured to the original 19-label model; no candidate has been deployed. The native desktop app is not the app being launched for this request.

The reconciled 100-row coverage table is `coverage_100_report.md` (CSV: `coverage_100_report.csv`); its reproducible builder is `build_coverage_100_report.py`.

## Sources checked

### Amrita SLR Real Time ISL Dataset

- Publisher record: https://data.mendeley.com/datasets/dtg9s785v8/1
- License shown by publisher: CC BY 4.0.
- Publisher describes 50 signs, around 16 samples per sign, and seven signers.
- Downloaded archive: `source_data/amrita_slr_v1/Amrita SLR Dataset.zip`.
- SHA-256: `663997e687fd0beccfe3102fa93864df1e18ac4109c74b4ee71de601eb135f53`.
- The archive does not include per-video signer metadata. The five target classes used in the current candidate are grouped from filename patterns; the resulting signer split is provisional and not publisher-provided.
- Candidate metrics and limitations: `training_runs/amrita_52label_candidate_20261116/TRAINING_RESULTS.md`.
- Archive-wide inventory found 18 exact overlaps with the requested 100 words. Five of those add new target labels; 13 overlap labels already in the 52-label candidate and are not yet used as additional training examples.

### Emergency ISL hand-gesture dataset

- Publisher record: https://data.mendeley.com/datasets/2vfdm42337/1
- Paper: https://pmc.ncbi.nlm.nih.gov/articles/PMC7378574/
- License shown by publisher: CC BY 4.0.
- Publisher description lists eight classes: accident, call, doctor, help, hot, lose, pain, thief. It reports 26 participants (12 male, 14 female; ages 22–26), two samples per participant, and both raw and cropped/downsampled sequences.
- Exact useful classes for the requested vocabulary: DOCTOR, HELP, HOT, and PAIN, which can augment existing candidate coverage. The source label `lose` might relate to target LOST but must not be treated as equivalent without fluent ISL review.
- The public archive is 3,372,408,794 bytes (about 3.14 GiB), downloaded to `source_data/emergency_isl_v1/Emergency ISL Dataset.zip`. Its local SHA-256 is `e184cf331b624ae28f6b891e5230e84cbf7a5a3f4445e585960089aa4f2ba4f9`.
- Resume-capable downloader: `source_data/emergency_isl_v1/download_emergency_dataset.ps1`. It uses the publisher's public download route, verifies the expected byte count, and prints the resulting SHA-256.
- A first attempt using cropped hand-only clips failed the existing body/shoulder landmark feature contract, so it is excluded. The separate raw-video candidate uses the full-frame clips for DOCTOR, HELP, HOT, PAIN, and LOSE: 52 each for the first four, 50 for LOSE (participant P019 is absent for that class). The split assigns participants P001–P016 to training, P017–P021 to validation, and P022–P026 to test.
- The LOSE source gloss is mapped to target LOST only for this experimental candidate; a fluent Deaf ISL signer must confirm that the sign meaning matches before deployment.

### INCLUDE/OpenHands target inventory

- An archive-wide inventory checked all 100 target labels against the source's official train/test lists.
- The five already selected additions (AFTERNOON, CARD, HOSPITAL, MONEY, TRAIN) are the only exact target labels absent from the old 19 that this source provides with both train and test examples. It adds zero exact examples for the other 48 missing target words.
- Inventory output: `include_target_inventory.json`.
- No firmware, app settings, active model, or source recordings are modified by this research download.

### FDMSE-ISL

- Official information: https://cs.rkmvu.ac.in/~isl/dataset.html
- The dataset reports 2,002 signs, 40,033 clips, and 20 Deaf native signers with signer-independent splits. The camera videos are available for research on request/approval, so no access request was sent and none of its data was downloaded.
- A request draft is prepared in `FDMSE-ISL_ACCESS_REQUEST_DRAFT.md`. It is not sent and contains placeholders for researcher/institution/contact details.

## Next data handling

The emergency subset has been processed through the exact SIGNA `phase2.extract` pipeline into a fresh cache and a 53-label experimental candidate. Keep the `lose`→`LOST` mapping provisional pending fluent signer review. For the remaining labels, prioritize the FDMSE-ISL request path because it has many signs and multiple Deaf signers; do not claim 100-label training from one example per word or from an unreviewed synonym.

### ISL-CSLTR continuous corpus

- Publisher record: https://data.mendeley.com/datasets/kcmpdxky7p/1 (CC BY 4.0).
- Publisher describes 700 annotated videos, 18,863 sentence-level frames, 1,036 word-level images, 100 spoken-language sentences, and seven signers. Its collection description separately names two native Deaf signers and four student volunteers (six people), so the signer roster/count must be reconciled from the downloaded metadata before claiming a seven-signer split.
- The public archive is 8,905,445,444 bytes (about 8.3 GiB). Its resumable download is in progress at `source_data/isl_csltr_v1/ISL-CSLTR Dataset.zip`; use `source_data/isl_csltr_v1/download_isl_csltr.ps1` to resume. Do not train from this corpus until its annotations, label vocabulary, per-signer IDs, and true word boundaries are inspected. Sentence translations alone are not verified isolated-sign labels.
- Last sampled download progress on 2026-11-16: 6,810,607,616 / 8,905,445,444 bytes (76.5%); the downloader process was still active. Recheck actual file size before extraction.

### CISLR word-level dataset access check

- The original EMNLP paper reports 4,765 glosses, 7,050 videos, and 71 signers, with an average of about 1.5 videos per word. Its benchmark is explicitly one-shot because there are few clips per gloss.
- The official Hugging Face repository lists a 1.17 GB video ZIP, AFL-3.0, and requires signing in and agreeing to share account information before files can be accessed. It was not downloaded because that would require account/identity disclosure, and one-shot examples cannot support a high-accuracy supervised model without more clips per sign.
- Sources: https://aclanthology.org/2022.emnlp-main.707/ and https://huggingface.co/datasets/Exploration-Lab/CISLR/tree/main/CISLR_v1.5-a_videos.

### Other screened sources

- ISLVT (Mendeley, CC BY 4.0) has 76 English-Marathi-ISL sentence pairs and 152 videos, not isolated word clips for each gloss; excluded from word-class training: https://data.mendeley.com/datasets/98mzk82wbb/1.
- The everyday phrases dataset (Mendeley, CC BY 4.0) has 44 phrase classes represented by static PNG images, mixes ISL and ASL, and does not supply dynamic signer-separated videos. It is not compatible with the current sequence model: https://data.mendeley.com/datasets/w7fgy7jvs8/3.
- iSign provides large continuous sentence/phrase resources; its isolated word/gloss recognition task points to CISLR, so its sentence pairs do not supply 100 verified isolated word classes for this model: https://exploration-lab.github.io/iSign/.

### 53-label cross-source candidate results

The reproducible class-balanced 32-unit MLP reached 70.1% validation accuracy and 66.0% held-out test accuracy across 53 labels. Test accuracy on the original active-19 source subset dropped to 70.2% (40/57), versus the existing model's historical 82.5% (47/57). The emergency raw subset scored 44.0% (22/50), with 24 no-prediction clips. This negative transfer means the experimental model must stay separate. Full per-source/per-label metrics: `training_runs/emergency_53label_raw_candidate_20261116/metrics.json`; narrative: `TRAINING_RESULTS.md`.
