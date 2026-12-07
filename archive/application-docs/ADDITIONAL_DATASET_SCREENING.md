# Additional dataset screening — 2026-11-16 (updated)

This supplement records the downloaded-source audit after the 53-label experiment. No production or candidate model was changed in this pass.

## ISL-CSLTR archive: download and structure

- Resumed the public Mendeley download to completion ([publisher record](https://data.mendeley.com/datasets/kcmpdxky7p/1)). Outer file: `source_data/isl_csltr_v1/ISL-CSLTR Dataset.zip`, 8,905,445,444 bytes, SHA-256 `78A1DAF9D714AF3FE0B9EBFC75F5B4ABDB18214147C6359976CAB8C5261AA298`.
- The outer ZIP contains a nested `ISL_CSLRT_Corpus.zip` (8,905,822,924 bytes; SHA-256 `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`). Reading the nested file through the outer ZIP verified the outer member CRC (`b4ab63ae`).
- Inner inventory: 687 MP4 sentence videos, 18,863 sentence-frame JPEGs, 1,036 word-level JPEGs, 1 gloss CSV, and 3 XLSX tables. The outer file is kept intact; only the nested ZIP and five small annotation files were extracted. No videos were extracted.
- The extracted annotation files are under `source_data/isl_csltr_v1/annotations/`. Machine-readable inventory and audit outputs are `archive_inventory.json`, `corpus_annotation_audit.json`, `annotation_summary.json`, and `inner_structure.json`.

## What its annotations do and do not provide

- The gloss CSV maps 101 unique English sentences to sign-gloss sequences. The sentence/video workbook has 792 data rows but only 493 path entries: one is the invalid placeholder `>>>`, 492 valid referenced paths match archive videos, and 195 of the 687 MP4s are not referenced there. One CSV sentence, “which college school are you from,” has no video reference.
- The frame workbook has 18,863 sentence-frame paths. All match archive images after trimming a leading space from 51 workbook paths; no source image was changed.
- The word workbook has only two fields (`Word`, `Frames path`), with 1,036 populated still-image paths among 18,863 rows. All 1,036 paths match files. It does not connect those images to a video, signer, or start/end time. The sentence/frame workbooks likewise have no signer-ID or temporal word-boundary columns.
- The archive text says two native signers plus five student volunteers (seven total). The Mendeley page says two native signers plus four volunteers in one place, while elsewhere it also says seven signers. The signer roster is not present in the extracted annotation tables.
- This is useful sentence/gloss and static-image inventory data. It is not word-segmented video training data for SIGNA's 30-frame sequence model. Do not crop isolated sign videos by guessing boundaries.

## Target-word image coverage

The 1,036 stills contain exact folder/gloss matches for 21 of the 100 requested labels. Four of the 47 labels missing from the trained 53-label candidate appear in this static-image folder:

| Missing candidate label | Word-level still images |
| --- | ---: |
| COME | 6 |
| FEVER | 7 |
| HUNGRY | 7 |
| UNDERSTAND | 5 |

The other 17 matching target labels already exist in the 53-label candidate. All 1,036 JPEGs decode; 826 are 1920×1080 and 210 are 240×320. This supports image browsing only. These images have no signer IDs and are not temporal clips, so they cannot support a reliable held-out sequence-recognition score. A few sample stills are in `word_image_samples/`; full exact counts are in `word_image_coverage_100.csv` and resolution counts in `word_image_quality.json`.

## Other sources checked

- Full AI4Bharat INCLUDE metadata ([official card](https://huggingface.co/datasets/ai4bharat/INCLUDE), [Zenodo videos](https://zenodo.org/records/4010759)): 5,250 train/validation/test rows (3,816 / 425 / 1,009) and 28 exact target labels. Those labels are already in the current 53-label candidate; it adds none of the 47 missing labels. Metadata has no signer IDs. Raw category archives were not downloaded because the 56.8 GB source adds no missing target classes in this inventory. Detailed rows: `source_data/include_metadata/metadata_inventory.csv`; coverage: `coverage_100_target.csv`.
- [`vidit031/isl-isolated-40words`](https://huggingface.co/datasets/vidit031/isl-isolated-40words) metadata covers 642 clips over 40 labels and mixed upstream sources. Its 8 rows for currently missing labels are COME (4), GOODBYE (3), HOME (1). CISLR entries have no split and no signer identity; no CISLR videos were downloaded. Two accepted ISLRTC-derived clips (COME, GOODBYE) were downloaded separately; the second Goodbye row was marked `Needs Manual Review` and excluded.
- Six single-clip dictionary videos were downloaded from the [ISLRTC re-encoded archive](https://huggingface.co/datasets/silentone0725/Indian_Sign_Language_Data.gov_Rencoded) for ATM, DANGER, DONT_UNDERSTAND, EARLY, SAFE, and UNDERSTAND. Together with the COME and GOODBYE clips, all eight downloaded videos have verified source SHA-256 values and decode in OpenCV; each target has one clip and no verified signer ID. Compound/synonym glosses remain provisional. They were not added to training.
- The [official FDMSE-ISL page](https://cs.rkmvu.ac.in/~isl/dataset.html) describes 2,002 isolated signs and 40,033 videos from 20 Deaf native signers; its camera data requires a research access request. The draft is `FDMSE-ISL_ACCESS_REQUEST_DRAFT.md`; it has not been sent. No gated CISLR data was requested or downloaded.

## Training decision and active model

No new model was trained from these sources: the candidate clips offer one video per class at most, while the CSLTR labels are still images without signer splits or word timing. The existing 53-label candidate remains research-only and underperforms production on the matching original-19 held-out clips (40/57, 70.2%, versus 47/57, 82.5%). Its full test accuracy is 66.0% (macro-F1 0.718). The active model remains the unchanged 19-label `phase2_daily_life/artifacts/expanded_pilot_model.npz`, SHA-256 `E9218DEC67A4338908EC0FA74E2A16C32CC0AC250C2EE31093FDA0672411BC4F`.

For a real 100-label model, the next useful data step is approved access to word-level videos with signer IDs (FDMSE-ISL) or consented multi-signer capture with signer-disjoint evaluation. No accuracy claim should be made for the 100 words until that data exists and is tested.

