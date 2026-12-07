# Backup Manifest

- **Created:** 2026-12-04 (Asia/Kolkata)
- **Folder:** `SIGNA_COMPLETE_BACKUP/`
- **ZIP size / SHA-256:** See the sidecar manifest next to the ZIP. An archive cannot contain its own final checksum without a self-referential hash.
- **Source:** Existing SIGNA `Application` project; it was copied without source edits.

## Included

- `Application/`: selected web/native app, backend, current firmware variants, model/training/evaluation scripts, vocabulary, tests, reports and documentation.
- Active 19-label model: `Application/phase2_daily_life/artifacts/expanded_pilot_model.npz`.
- Original 19-label pilot: `Application/phase2/pilot_model.npz`.
- Separate non-production 42-label candidate and metrics/configuration: `Application/models/candidate_expanded/`.
- Historical candidate weights/reports from dated training runs (their raw videos and caches are omitted).
- `Runtime_Assets/`: MediaPipe hand/pose task files and MiVOLO age detector/model weights, code and configs.
- Offline Vosk model, DFR1154 speaker test WAV, launch scripts, test files and sign UI assets.

## Excluded

- Dataset archives, raw datasets, signer videos, OOV clips, frames and extracted data under `data/`, `source_data/`, `Videos/`, `frames/` or equivalent: omitted to avoid redistributing private/restricted/research data before license/access review.
- Landmark caches, generated audio caches, Python/pytest caches and bytecode: reproducible intermediates.
- Logs, temporary files, virtual environments, IDE data and `.lnk` shortcuts: machine-specific or private.
- Dated duplicate backup snapshots and firmware backup copies: redundant; current firmware variants are included.
- Laptop's old camera address: copied setting is an example `192.168.1.100`; source settings are untouched.
- Firmware Wi-Fi values: replaced in copied sketches with `YOUR_WIFI_SSID` and `YOUR_WIFI_PASSWORD` placeholders.

## Reproduction impact

Included trained weights and historical reports remain available. Training and data-dependent evaluation are not reproducible from the ZIP alone because the underlying clips and caches are excluded. Obtain datasets separately under their terms. Metrics in prior reports were not recalculated for this archive.

## Verification status

The archive will be checked for integrity, one top-level folder, required model/task/launch/documentation files, and a file listing. No clean-machine app run or physical hardware playback/camera test is claimed. GitHub upload is pending identification of the existing repository; no remote was found and no GitHub changes were made.
