# SIGNA model inventory

This file records the model artifacts found during the Phase 0 audit. Files are moved only with `git mv`; their SHA-256 values must remain identical after every move.

## Active model

`Application/phase2_daily_life/artifacts/expanded_pilot_model.npz` is the active 19-label model selected by `Application/models/model_selection.json` and `Application/web_app/settings.json`.

SHA-256: `E9218DEC67A4338908EC0FA74E2A16C32CC0AC250C2EE31093FDA0672411BC4F`

The model labels are: `DRINK`, `EAT`, `FATHER`, `FOOD`, `GO`, `HELLO`, `HELP`, `I`, `MEDICINE`, `MOTHER`, `NO`, `PAIN`, `SCHOOL`, `THANK_YOU`, `TOMORROW`, `WATER`, `WHERE`, `YES`, and `YOU`.

## Tracked model artifacts

| Current path | Role | SHA-256 |
|---|---|---|
| `Application/phase2_daily_life/artifacts/expanded_pilot_model.npz` | active production model | `E9218DEC67A4338908EC0FA74E2A16C32CC0AC250C2EE31093FDA0672411BC4F` |
| `Application/phase2/pilot_model.npz` | original pilot | `7D50BFCAA25E2061E955F308E49B3AACE790A63F7727D5D801490D53EA46D3E4` |
| `Application/models/candidate_expanded/model.npz` | research candidate; not approved | `71EEFD25F955563AA5FDCDF7FC802844E5CD31606F8E12E59A6A4C34758473B1` |
| `Application/phase3_candidates/20261114/expanded_pilot_model.npz` | dated duplicate of active artifact | `E9218DEC67A4338908EC0FA74E2A16C32CC0AC250C2EE31093FDA0672411BC4F` |
| `Application/phase3_candidates/20261115/training_runs/include_24class_candidate_20261115/candidate_model.npz` | research candidate | `F06244E3368C9A857FD0BC8946F46B211DD0EDAED7843C5507490994F6E179FF` |
| `Application/phase3_candidates/20261115/training_runs/isl500_47label_candidate_20261115/candidate_model.npz` | research candidate | `B16AF3CA651BD2235390C92ABA140E794CE92720E61DC9F237D7AE86B8E23BE4` |
| `Application/phase3_candidates/20261116/training_runs/amrita_52label_candidate_20261116/candidate_model.npz` | research candidate | `07D7F28CE35D1254C014AA8121210A13BD99F2FB2DA87578C98D674D75DFA38D` |
| `Application/phase3_candidates/20261116/training_runs/emergency_53label_candidate_20261116/candidate_model.npz` | research candidate | `3654F76375AF80A22C3B7209CE410077D1DFAB694143A64D2FFA14A91A36C490` |
| `Application/phase3_candidates/20261116/training_runs/emergency_53label_raw_candidate_20261116/candidate_model.npz` | research candidate | `D102E4C5C29BA9815B707B6856BAEFAF8759C4B184F4A1291CC3FE47C54DA433` |

## Runtime assets

The MediaPipe task files and MiVOLO/YOLO weights are runtime assets, not retrained SIGNA classifiers. Their Phase 0 hashes are retained here so relocation can be checked:

| Current path | SHA-256 |
|---|---|
| `Runtime_Assets/hand_landmarker.task` | `FBC2A30080C3C557093B5DDFC334698132EB341044CCEE322CCF8BCF3607CDE1` |
| `Runtime_Assets/pose_landmarker.task` | `5134A3AAD27A58B93DA0088D431F366DA362B44E3CCFBE3462B3827A839011B1` |
| `Runtime_Assets/MiVOLO/models/mivolo_v2/model.safetensors` | `96EFB47051C038EBEEC74B73B4253C5FD000433E5AFCAB7DEEE0BD8F3FA7BF18` |
| `Runtime_Assets/MiVOLO/models/yolov8x_person_face.pt` | `2620F45609A65F909EB876BD7401308B5A8F3843AD5A03CB7416066A3E492989` |

No model file is modified or re-saved by the reorganisation.
