# SIGNA daily-life model expansion

This is a separate expansion pipeline and artifact set. It does not replace `phase2/pilot_model.npz` or modify the original Phase 2 manifest, cache, or metrics.

The expanded classifier has 19 labels: the original eight (`GO`, `HELLO`, `I`, `SCHOOL`, `THANK_YOU`, `TOMORROW`, `WHERE`, `YOU`) plus eleven daily-life signs (`DRINK`, `EAT`, `FOOD`, `WATER`, `HELP`, `MOTHER`, `FATHER`, `YES`, `NO`, `MEDICINE`, `PAIN`).

Every label has one clip from each of 15 ISL500 signers. Signers 001–010 are training, 011–012 are validation, and 013–015 are held out for final testing. The added signs use only research/academic ISL500 source clips. Nine added signs and six existing signs use the normalized 40-word ISL500 subset pinned at revision `255ce7fd10da5d05bc30d59668ba256e5f02531c`; `I`, `TOMORROW`, `MEDICINE`, and `PAIN` use raw clips from the pinned ISL500 revision `bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32`. The mixed-source rows in the 40-word collection are excluded.

## Reproduce

Run from the extracted Application folder in PowerShell:

```powershell
$app = 'Application'
$project = 'assets/runtime'
$runtimePython = Join-Path $project '.venv\Scripts\python.exe'
$phaseRoot = Split-Path (Split-Path $app -Parent) -Parent
$trainPython = Join-Path $phaseRoot 'training-env\Scripts\python.exe'
Set-Location $app

& $runtimePython -m phase2_daily_life.fetch --output phase2_daily_life\data --workers 4
& $runtimePython -m phase2.extract --data phase2_daily_life\data --cache phase2_daily_life\cache --project-dir $project --workers 2
& $trainPython -m phase2_daily_life.train --manifest phase2_daily_life\data\manifest.json --cache phase2_daily_life\cache --output phase2_daily_life\artifacts
```

Downloads are resumed only when files match their recorded hashes. The extractor uses the same MediaPipe tasks, sampling, feature schema, and preprocessing as the original pilot. The trainer uses the same Ridge/MLP candidate selection and writes `expanded_pilot_model.npz` plus `metrics.json` here.

The ISL500 dataset is designated for research and academic use; consult the [ISL500 dataset card](https://huggingface.co/datasets/ISL500/ISL-DATA) and [40-word release provenance](https://huggingface.co/datasets/vidit031/isl-isolated-40words) before sharing raw clips or redistributing derived artifacts. This is an isolated-sign research prototype, not a clinical or accessibility certification.

`HUNGRY`, `SICK`, `NEED`, and `WANT` are still sentence-composer words only: no suitable matching video classes were included in this training set. `DOCTOR` is also deferred; this expansion prioritizes signer-balanced classes and avoids mixing a separately sourced class into its held-out evaluation.
