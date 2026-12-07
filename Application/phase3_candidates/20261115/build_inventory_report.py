import json
from collections import Counter
from pathlib import Path
here=Path(__file__).parent
videos=json.loads((here/'video_inventory.json').read_text(encoding='utf8'))
land=json.loads((here/'landmark_inventory.json').read_text(encoding='utf8'))
landsummary=json.loads((here/'landmark_inventory_summary.json').read_text(encoding='utf8'))
audit=json.loads((here/'landmark_format_audit.json').read_text(encoding='utf8'))
land_by={r['sign']:r for r in land['rows']}
rows=[]
for ix,row in enumerate(videos['rows']):
 l=land_by[row['sign']]
 rows.append({'index':ix,'gloss':row['sign'],'group':row['group'],'dataset_lexeme':row['dataset_labels'][0] if row['dataset_labels'] else None,'video_clips':row['available_clips'],'video_signers':row['unique_signers'],'matching_mediapipe_h5_clips':l['landmark_clips'],'landmark_signers':l['landmark_signers'],'availability':'available' if l['landmark_clips'] else 'unavailable','label_semantics_verified':False,'movement_type':'unclassified'})
manifest={'schema_version':1,'source':videos['dataset'],'revision':videos['revision'],'target_vocabulary_count':100,'labels':rows,
 'signer_split':{'train':[f'User{i:03d}' for i in range(1,11)],'validation':['User011','User012'],'test':['User013','User014','User015']},
 'license':{'stated_use':'research and academic use only','commercial_use':'contact dataset authors','attribution_requirements':'not specified in dataset card','model_redistribution':'not specified in dataset card; obtain author clarification before distribution'},
 'candidate_status':'inventory_only_no_100_class_model_trained_or_activated'}
(here/'vocabulary.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf8')
exists=[r for r in rows if r['availability']=='available']; missing=[r['gloss'] for r in rows if r['availability']=='unavailable']
md=['# SIGNA Phase 3 candidate inventory — 15 November 2026','',
 '## Result','',
 'The 100-class target cannot be trained from the requested ISL500 labels as written. Repository metadata has exact filename-label matches and one matching MediaPipe `.h5` clip for each of 15 signers for **42** target labels (19 existing plus 23 additions). The other **58** target labels have no exact label match. No substitutions, fabricated samples, training, or active-model replacement were made.','',
 'The 42-class inventory is research-only eligibility evidence, not semantic verification: filename matching cannot prove that an English gloss corresponds to the intended ISL sign. An ISL-fluent reviewer must confirm those mappings before recognition claims.','',
 '## Target inventory','',
 '| Gloss | Group | Videos | Signers | Matching MediaPipe H5 | Status |','|---|---|---:|---:|---:|---|']
for r in rows: md.append(f"| {r['gloss']} | {r['group']} | {r['video_clips']} | {r['video_signers']} | {r['matching_mediapipe_h5_clips']} | {r['availability']} |")
md += ['', '## Dataset and feature findings','',
 f"- Repository revision: `{videos['revision']}`.",
 f"- Public `Videos/` metadata: {videos['videos_seen']} MP4 files across {videos['dataset_labels_seen']} exact filename labels (15 signers × 500 labels). Only metadata was listed; no source videos were downloaded.",
 '- The repository exposes person-dependent train and test mapping CSVs; its card does not list a validation split. This candidate inventory uses the explicit signer-independent 10/2/3 signer split below instead. The large mapping CSVs were not downloaded because they are not needed for this split.',
 f"- Exact target matches: {len(exists)}/100. Matching signer coverage: all 15 signers per available class; 630 precomputed hand-landmark files total ({landsummary['matching_landmark_total_bytes']:,} bytes, about {landsummary['matching_landmark_total_bytes']/1e6:.2f} MB). The downloader in this folder verifies each file’s size and SHA-256.",
 f"- All {audit['files_valid']} downloaded H5 files passed size, SHA-256, finite-value, dtype, and tensor checks. Every tensor is float32 `(frames, 2, 21, 3)` at 30 fps, with 55-328 frames. Tensors contain two hands by 21 XYZ points, but no pose/shoulder data or handedness labels. Slot occupancy: both slots in 268 clips, slot 1 only in 337 clips, and slot 0 only in 25 clips; a single-hand slot is not a dependable left/right field.",
 '- SIGNA’s active Phase 3 `PilotModel` feature schema uses 16 time steps × two masked hands plus shoulder-relative pose anchors (2,376 values). Therefore the dataset H5 is not directly compatible with that active model without a verified conversion or rerunning pose extraction.',
 '- `dual_isl_v1/word_runtime.py` describes a separate optional word model with 30 frames × 128 features (two masked hands), not the 30 × 63 model stated in the brief; the live server settings select the 19-class Phase 3 pilot. No optional word model is configured in the current web settings.',
 '- The 630 canonical source MP4s are about 10.63 GB based on repository metadata; none were downloaded. Only the 16.17 MB selected H5 files were fetched.',
'- Static versus dynamic sign annotations are not provided for the proposed labels in the inventory. Do not infer movement type from English word names.',
 '- A signer-independent split can be formed without signer overlap: User001–010 train (420 available clips), User011–012 validation (84), User013–015 test (126). These are one clip per signer per class; this remains a small evaluation.', '',
 '## Current baselines preserved','',
 '- 19-class pilot candidate (`phase3_candidates/20261114`): 190 usable training clips (10/class), 38 validation, 57 held-out test clips; 47/57 correct = 82.46% accuracy and 0.8218 macro F1. This is a small held-out signer evaluation, not live camera accuracy.',
 '- Separate eight-class Phase 2 model: 20/24 test clips = 83.33% accuracy and 0.8384 macro F1; it is not the 19-class candidate.',
 '- `web_app/settings.json` still points to the existing 19-class model. No model/settings/firmware changes were made.', '',
 '## Training, integration, and validation status','',
 '- No expanded model was trained. No epochs, training duration, per-class scores, confusion matrix, calibrated thresholds, or unknown-rejection metrics exist for the candidate.',
 '- Training 100 output classes is not evidence-supported: 58 exact labels have no examples in this dataset. The available 42 labels would be a separate, explicitly reduced-vocabulary candidate.',
 '- The active model is the 19-class `PilotModel`, whose feature vector is 2,376 values from 16 sampled frames, two masked hands, summary statistics, and shoulder-relative pose anchors. The separate optional `WordModel` contract is `(30, 128)` per sequence; the requested `(63)` / `(30, 63)` pair is not the contract in this checked-out application.',
 '- The selected 630 H5 clips contain two-hand coordinates but omit handedness and pose. Slot ordering cannot be verified as left/right, so direct use with the optional word model is unvalidated. Reproducing active `PilotModel` features requires pose anchors and roughly 10.63 GB of matching canonical videos, or another verified pose conversion.',
 '- The separate Keras word-model runtime is optional and is not selected in web settings. The available training environment has scikit-learn and h5py but no TensorFlow or PyTorch; no LSTM was trained.',
 '- No recognition model, UI, settings, sentence composer, camera pipeline, ESP32 firmware, Wi-Fi settings, microphone/speaker path, or touchscreen behavior was changed. No physical hardware test was run.',
 '- Candidate-specific tests: 6 passed. Existing web-app regression suite: 47 passed. Candidate Python syntax compilation: passed. These checks do not establish new sign-recognition accuracy.', '',
 '## Licensing','',
 '- The dataset card states research and academic use only and says to contact the authors for commercial use. It does not specify model redistribution or attribution requirements; obtain clarification before redistribution or commercial deployment.',
 '- This inventory and downloaded landmark subset are for the project’s research prototype. No commercial clearance is claimed.', '',
 '## Candidate gate','',
 'Before training/integration: (1) obtain data for 58 absent labels or revise the approved target vocabulary, (2) have an ISL-fluent reviewer validate all 42 lexical mappings and whether each is a single sign, (3) verify H5 hand-slot ordering against the live MediaPipe handedness schema and either convert to the exact active feature schema or run the original compatible video extraction, (4) train and tune on the signer split, calibrate rejection on validation only, and report untouched test results. Keep the existing 19-class model active unless the candidate is demonstrably compatible and passes evaluation.', '',
 '## Reproducible artifacts','',
 '- `video_inventory.json`, `landmark_inventory.json`, `vocabulary.json`: metadata and 100-class mapping/status.',
 '- `fetch_landmarks.py`: pinned-revision H5 downloader with hash checks; data is kept under this candidate directory.',
 '- `inventory_videos.py`, `inventory_landmarks.py`: metadata inventory scripts.',
 '- The downloaded H5 files are not an integrated or trained 100-class model.'
]
(here/'DATASET_INVENTORY.md').write_text('\n'.join(md)+'\n',encoding='utf8')
print('created',len(rows),'mapping rows; available',len(exists),'unavailable',len(missing))





