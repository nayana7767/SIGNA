# SIGNA Phase 3 / 100-class expansion status

This is a reversible, separate research candidate workspace. The existing active 19-class model and its settings are unchanged.

- `DATASET_INVENTORY.md` is the concise report.
- `vocabulary.json` records all 100 requested glosses and observed availability.
- `video_inventory.json` and `landmark_inventory.json` pin the metadata inventory to the Hugging Face revision.
- `data/landmarks/` contains 630 H5 files for the 42 exact-label classes, each for 15 signers. Every file was verified against its published size and SHA-256.
- `inventory_videos.py`, `inventory_landmarks.py`, and `fetch_landmarks.py` reproduce metadata checks and the selected small landmark download.
- `audit_landmarks.py` records shape, finite-value, frame-rate, and checksum checks.
- `test_inventory.py` validates the target count, evidence-backed availability, dataset integrity, signer splits, and unchanged active baseline.

No 100-class model was trained. The 58 missing exact labels and the verified feature-schema gaps make a 100-class model unsupported. The 19-class model remains active until class coverage, semantic mapping, and compatible preprocessing are established.

Run inventory checks from the `Application` folder with:

```powershell
& '%USERPROFILE%\Documents\Codex\SIGNA_Phase2\training-env\Scripts\python.exe' .\phase3_candidates\20261115\test_inventory.py
```
