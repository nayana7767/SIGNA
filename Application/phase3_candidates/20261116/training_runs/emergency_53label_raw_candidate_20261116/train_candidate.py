from __future__ import annotations

import hashlib
import json
import pickle
import sys
import warnings
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import RidgeClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.neural_network import MLPClassifier
from threadpoolctl import threadpool_limits

HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent.parent
APP = CANDIDATE.parent.parent
INCLUDE_RUN = APP / 'phase3_candidates' / '20261115' / 'training_runs' / 'include_24class_candidate_20261115'
sys.path.insert(0, str(APP))
from dual_isl_v1.pilot import FEATURES, PilotModel, describe
from phase2 import train as pilot_training

NEW_INCLUDE = ('AFTERNOON', 'CARD', 'HOSPITAL', 'MONEY', 'TRAIN')
AMRITA_LABELS = ('NAME', 'SLEEP', 'SORRY', 'STAND', 'STOP')
EMERGENCY_LABELS = ('DOCTOR', 'HELP', 'HOT', 'LOST', 'PAIN')
ISL47_RUN = APP / 'phase3_candidates' / '20261115' / 'training_runs' / 'isl500_47label_candidate_20261115'
AMRITA_RUN = APP / 'phase3_candidates' / '20261116' / 'training_runs' / 'amrita_52label_candidate_20261116'

class SafeNumpyUnpickler(pickle.Unpickler):
    allowed = {
        ('numpy', 'ndarray'), ('numpy', 'dtype'),
        ('numpy.core.multiarray', '_reconstruct'), ('numpy.core.multiarray', 'scalar'),
        ('numpy._core.multiarray', '_reconstruct'), ('numpy._core.multiarray', 'scalar'),
        ('builtins', 'tuple'), ('builtins', 'slice'),
    }
    def find_class(self, module, name):
        if (module, name) not in self.allowed:
            raise pickle.UnpicklingError(f'Blocked unexpected pickle global: {module}.{name}')
        return super().find_class(module, name)


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            value.update(block)
    return value.hexdigest()


def include_video(path: Path):
    with path.open('rb') as stream:
        payload = SafeNumpyUnpickler(stream).load()
    points = np.asarray(payload['keypoints'], dtype=np.float32)
    confidence = np.asarray(payload['confidences'], dtype=np.float32)
    height, width = map(float, payload['vid_shape'][:2])
    if (points.ndim != 3 or points.shape[1:] != (75, 3)
            or confidence.shape != points.shape[:2] or min(height, width) <= 0
            or not np.isfinite(points).all() or not np.isfinite(confidence).all()):
        raise ValueError(f'Invalid OpenHands point sequence: {path}')
    # OpenHands stored X/Y in pixels. Normalize them to match the live MediaPipe input.
    points[:, :, 0] /= width
    points[:, :, 1] /= height
    aspect = height / width
    frame_count = len(points)
    hands = np.zeros((frame_count, 2, 64), dtype=np.float32)
    for slot, source_slice in enumerate((slice(33, 54), slice(54, 75))):
        sample = points[:, source_slice, :]
        seen = confidence[:, source_slice]
        hands[:, slot, 0] = (seen.max(axis=1) > 0).astype(np.float32)
        hands[:, slot, 1:] = sample.reshape(frame_count, 63)
    shoulders = points[:, (11, 12), :2].copy()
    shoulders[:, :, 1] *= aspect
    shoulder_conf = confidence[:, (11, 12)]
    shoulder_width = np.linalg.norm(shoulders[:, 0] - shoulders[:, 1], axis=1)
    valid = ((shoulder_conf.min(axis=1) >= .45)
             & np.isfinite(shoulders).all(axis=(1, 2)) & (shoulder_width >= .04))
    poses = np.zeros((frame_count, 3), dtype=np.float32)
    poses[valid, :2] = shoulders[valid].mean(axis=1)
    poses[valid, 2] = shoulder_width[valid]
    video = [np.linspace(0, 1, frame_count, dtype=np.float32), hands, poses, aspect]
    features = np.stack([describe(*video, mirrored=mirror) for mirror in (False, True)])
    if features.shape != (2, FEATURES) or not np.isfinite(features).all():
        raise ValueError(f'Invalid SIGNA feature conversion: {path}')
    return video, features


def include_rows():
    manifest = json.loads((INCLUDE_RUN / 'source_manifest.json').read_text(encoding='utf-8'))
    if set(manifest['target_labels']) != set(NEW_INCLUDE):
        raise ValueError('The INCLUDE data subset is not the expected five-label set')
    by_label = {label: [] for label in NEW_INCLUDE}
    for item in manifest['files']:
        path = INCLUDE_RUN / item['file']
        if path.stat().st_size != item['bytes'] or digest(path) != item['sha256']:
            raise ValueError(f'INCLUDE pose file integrity check failed: {path}')
        video, features = include_video(path)
        by_label[item['label']].append({
            'gloss': item['label'], 'split': item['split'], 'path': item['source_member'],
            'signer': 'INCLUDE-' + Path(item['source_member']).stem,
            'video': video, 'features': features,
        })
    train_rows, validation_rows, test_rows = [], [], []
    for label, rows in by_label.items():
        official_train = sorted((r for r in rows if r['split'] == 'train'), key=lambda r: r['path'])
        official_test = [r for r in rows if r['split'] == 'test']
        if len(official_train) < 3 or not official_test:
            raise ValueError(f'Insufficient INCLUDE samples for {label}')
        validation_rows.extend(official_train[:2])
        train_rows.extend(official_train[2:])
        test_rows.extend(official_test)
    return train_rows, validation_rows, test_rows


def ridge_candidates(rows, labels, mean, scale):
    usable = [row for row in rows if row['features'] is not None]
    features = np.stack([describe(*row['video'], mirrored=mirror, trim=trim)
                         for row in usable for trim in (-.06, 0., .06, .12)
                         for mirror in (False, True)])
    clip_labels = [row['gloss'] for row in usable]
    classes = np.repeat(clip_labels, 8)
    if set(classes) != set(labels):
        raise ValueError('A training label has no usable examples')
    values = (features - mean) / scale
    counts = Counter(clip_labels)
    balanced = np.repeat([len(usable) / (len(labels) * counts[label]) for label in clip_labels], 8)
    for weighting, sample_weight in (('unweighted', None), ('class-balanced', balanced)):
        for alpha in (10, 100, 1000):
            estimator = RidgeClassifier(alpha=alpha).fit(values, classes, sample_weight=sample_weight)
            yield f'Ridge alpha={alpha} {weighting}', {
                'first': np.zeros((FEATURES, 0)), 'bias': np.zeros(0),
                'final': estimator.coef_.T, 'intercept': estimator.intercept_,
            }
        for alpha in (.1, 1., 10.):
            estimator = MLPClassifier(hidden_layer_sizes=(32,), alpha=alpha, max_iter=500,
                                      random_state=11, solver='lbfgs')
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', ConvergenceWarning)
                estimator.fit(values, classes, sample_weight=sample_weight)
            first, final = estimator.coefs_
            bias, intercept = estimator.intercepts_
            yield f'MLP width=32 alpha={alpha} {weighting}', {
                'first': first, 'bias': bias, 'final': final, 'intercept': intercept,
            }


def evaluate(model, rows, labels):
    for row in rows:
        row['prediction'] = pilot_training.predict(model, row)
    truth = [row['gloss'] for row in rows]
    guesses = [row['prediction'] if row['prediction'] is not None else '<no prediction>' for row in rows]
    return {
        'clips': len(rows), 'correct': sum(a == b for a, b in zip(truth, guesses)),
        'accuracy': float(accuracy_score(truth, guesses)) if rows else 0.0,
        'macro_f1': float(f1_score(truth, guesses, labels=labels, average='macro', zero_division=0)) if rows else 0.0,
        'no_prediction': guesses.count('<no prediction>'),
        'predictions': [{'source': r.get('path'), 'gloss': r['gloss'], 'prediction': r['prediction']}
                        for r in rows],
    }


def main():
    base_manifest_path = APP / 'phase2_daily_life' / 'data' / 'manifest.json'
    base_manifest = json.loads(base_manifest_path.read_text(encoding='utf-8'))
    old_labels = list(base_manifest['labels'])
    video_manifest_path = ISL47_RUN / 'data' / 'manifest.json'
    video_manifest = json.loads(video_manifest_path.read_text(encoding='utf-8'))
    added_labels = list(video_manifest['target_labels'])
    amrita_manifest_path = AMRITA_RUN / 'data' / 'manifest.json'
    amrita_manifest = json.loads(amrita_manifest_path.read_text(encoding='utf-8'))
    if set(amrita_manifest['target_labels']) != set(AMRITA_LABELS):
        raise ValueError('Amrita target vocabulary mismatch')
    emergency_manifest_path = HERE / 'data' / 'manifest.json'
    emergency_manifest = json.loads(emergency_manifest_path.read_text(encoding='utf-8'))
    if set(emergency_manifest['target_labels']) != set(EMERGENCY_LABELS):
        raise ValueError('Emergency target vocabulary mismatch')
    emergency_quality_path = HERE / 'landmark_quality.json'
    emergency_quality = json.loads(emergency_quality_path.read_text(encoding='utf-8'))
    if emergency_quality['missing_cache_rows'] or emergency_quality['cache_rows_found'] != len(emergency_manifest['clips']):
        raise ValueError('Emergency SIGNA landmark extraction is incomplete')
    emergency_with_hands = {
        row['path']
        for rows in emergency_quality['per_label_rows'].values()
        for row in rows if row['hand_frames'] > 0
    }
    labels = sorted(set(old_labels) | set(added_labels) | set(NEW_INCLUDE) | set(AMRITA_LABELS) | set(EMERGENCY_LABELS))
    if len(old_labels) != 19 or len(added_labels) != 23 or len(NEW_INCLUDE) != 5 or len(AMRITA_LABELS) != 5 or len(EMERGENCY_LABELS) != 5 or len(labels) != 53:
        raise ValueError(f'Expected 53 unique labels; found {len(labels)}')
    baseline_path = APP / 'phase3_candidates' / '20261114' / 'expanded_pilot_model.npz'
    baseline_hash = digest(baseline_path)
    pilot_training.CLASSES = labels
    old = {split: pilot_training.load_split(base_manifest['clips'], APP / 'phase2_daily_life' / 'cache', split)
           for split in ('train', 'validation', 'test')}
    added = {split: pilot_training.load_split(video_manifest['clips'], ISL47_RUN / 'cache', split)
             for split in ('train', 'validation', 'test')}
    amrita = {split: pilot_training.load_split(amrita_manifest['clips'], AMRITA_RUN / 'cache', split)
              for split in ('train', 'validation', 'test')}
    emergency = {split: [row for row in pilot_training.load_split(emergency_manifest['clips'], HERE / 'cache', split)
                         if row['path'] in emergency_with_hands]
                 for split in ('train', 'validation', 'test')}
    emergency_without_hands = sorted(set(row['path'] for row in emergency_manifest['clips']) - emergency_with_hands)
    include_train, include_validation, include_test = include_rows()
    train_rows = old['train'] + added['train'] + include_train + amrita['train'] + emergency['train']
    validation_rows = old['validation'] + added['validation'] + include_validation + amrita['validation'] + emergency['validation']
    test_rows = old['test'] + added['test'] + include_test + amrita['test'] + emergency['test']
    usable = [row for row in train_rows if row['features'] is not None]
    if set(row['gloss'] for row in usable) != set(labels):
        raise ValueError('At least one target class has no usable training features')
    base = np.concatenate([row['features'] for row in usable])
    mean, scale = base.mean(axis=0), np.maximum(base.std(axis=0), .15)
    candidate_path = HERE / 'candidate_tmp.npz'
    model_path = HERE / 'candidate_model.npz'
    best, best_name, leaderboard = (-1.0, -1.0), None, []
    for name, weights in ridge_candidates(train_rows, labels, mean, scale):
        np.savez_compressed(candidate_path, schema=np.asarray(1), labels=np.asarray(labels),
                            mean=mean, scale=scale,
                            **{key: value.astype(np.float32) for key, value in weights.items()})
        model = PilotModel(candidate_path)
        stats = evaluate(model, validation_rows, labels)
        leaderboard.append({'model': name, 'accuracy': stats['accuracy'], 'macro_f1': stats['macro_f1']})
        print(f'{name}: validation={stats["accuracy"]:.4f} macro-F1={stats["macro_f1"]:.4f}', flush=True)
        score = (stats['accuracy'], stats['macro_f1'])
        if score > best:
            best, best_name = score, name
            model_path.write_bytes(candidate_path.read_bytes())
    candidate_path.unlink(missing_ok=True)
    model = PilotModel(model_path)
    validation = evaluate(model, validation_rows, labels)
    test = evaluate(model, test_rows, labels)
    subsets = (
        ('active_19_original_holdout', [r for r in test_rows if r['path'] in {x['path'] for x in old['test']}], old_labels),
        ('isl500_additional_23', [r for r in test_rows if r['path'] in {x['path'] for x in added['test']}], added_labels),
        ('include_new_5', [r for r in test_rows if r['path'] in {x['path'] for x in include_test}], list(NEW_INCLUDE)),
        ('amrita_additional_5', [r for r in test_rows if r.get('dataset') == 'https://data.mendeley.com/datasets/dtg9s785v8/1'], list(AMRITA_LABELS)),
        ('emergency_raw_5', [r for r in test_rows if r.get('doi') == '10.17632/2vfdm42337.1'], list(EMERGENCY_LABELS)),
    )
    subset_metrics = {name: evaluate(model, rows, subset_labels)
                      for name, rows, subset_labels in subsets}
    per_label = {}
    for label in labels:
        items = [r for r in test_rows if r['gloss'] == label]
        correct = sum(r.get('prediction') == label for r in items)
        per_label[label] = {'correct': correct, 'clips': len(items),
                            'accuracy': correct / len(items) if items else None,
                            'predictions': [{'source': r.get('path'), 'expected': label,
                                             'predicted': r.get('prediction')} for r in items]}
    vocabulary_path = APP / 'phase3_candidates' / '20261115' / 'vocabulary.json'
    target_labels = [row['gloss'] for row in json.loads(vocabulary_path.read_text(encoding='utf-8'))['labels']]
    remaining = sorted(set(target_labels) - set(labels))
    report = {
        'candidate': '53-class SIGNA PilotModel candidate with emergency signs',
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'model': best_name, 'model_sha256': digest(model_path), 'sklearn': __import__('sklearn').__version__,
        'baseline_19_model_sha256_before_training': baseline_hash,
        'feature_schema': 1, 'feature_count': FEATURES,
        'labels': labels, 'new_labels_beyond_active_19': sorted(set(labels) - set(old_labels)),
        'target_vocabulary_count': len(target_labels), 'remaining_target_labels_without_training_data': remaining,
        'source_split_counts': {
            'active_19_isl500': {'train': len(old['train']), 'validation': len(old['validation']), 'test': len(old['test'])},
            'isl500_additional_23': {'train': len(added['train']), 'validation': len(added['validation']), 'test': len(added['test'])},
            'include_new_5': {'train': len(include_train), 'validation': len(include_validation), 'test': len(include_test)},
            'amrita_new_5': {'train': len(amrita['train']), 'validation': len(amrita['validation']), 'test': len(amrita['test'])},
            'emergency_isl_five': {split: len(emergency[split]) for split in ('train', 'validation', 'test')},
        },
        'clips': {'train': len(train_rows), 'validation': len(validation_rows), 'test': len(test_rows),
                  'usable_train': len(usable)},
        'validation': validation, 'test': test, 'test_by_source': subset_metrics,
        'test_per_label': per_label, 'model_selection': leaderboard,
        'amrita_signer_split_note': amrita_manifest['signer_metadata_note'],
        'emergency_signer_split_note': emergency_manifest['signer_metadata_note'],
        'emergency_excluded_no_hand_detection': emergency_without_hands,
        'source_manifests': {
            'active_19': digest(base_manifest_path),
            'isl500_additional_23': digest(video_manifest_path),
            'include_five': digest(INCLUDE_RUN / 'source_manifest.json'),
            'amrita_five': digest(amrita_manifest_path),
            'emergency_isl_five': digest(emergency_manifest_path),
            'emergency_landmark_quality': digest(emergency_quality_path),
            'active_19_extraction': json.loads((APP / 'phase2_daily_life' / 'cache' / 'extraction.json').read_text(encoding='utf-8')),
            'isl500_extraction': json.loads((ISL47_RUN / 'cache' / 'extraction.json').read_text(encoding='utf-8')),
            'amrita_extraction': json.loads((AMRITA_RUN / 'cache' / 'extraction.json').read_text(encoding='utf-8')),
            'emergency_extraction': json.loads((HERE / 'cache' / 'extraction.json').read_text(encoding='utf-8')),
        },
        'limitations': [
            'Offline evaluation only; the candidate is not active in SIGNA and no live-camera validation has been run.',
            'The ISL500 split is by signer: User001-010 train, User011-012 validation, User013-015 test.',
            'INCLUDE has no signer IDs; it uses the official train/test split and two training examples per new label as validation.',
            'The five INCLUDE test labels have only 1 to 4 official test clips each.',
            'The Amrita archive reports seven signers but has no per-clip signer metadata; groups and splits are inferred from filename patterns and require source-owner confirmation before claiming verified signer-independent evaluation.',
            'Each Amrita-added label has only three held-out test clips; results are preliminary.',
            'Emergency dataset participants are separated by filename ID: P001-P016 train, P017-P021 validation, P022-P026 test; participant P019 has no LOSE videos.',
            'Emergency dataset label LOSE is provisionally mapped to target LOST; fluent Deaf ISL signer review is required before deployment.',
            'The emergency test split has five held-out participants with two examples per label; results are preliminary.',
            'Exact English labels are not an ISL-fluent semantic review; fluent Deaf signers should confirm each target sign.',
            f'The candidate has 53 of 100 target labels, including one provisional LOSE-to-LOST mapping; {len(remaining)} labels still lack candidate training examples.',
            'ISL500 is research/academic use only; INCLUDE, Amrita, and Emergency ISL require CC BY 4.0 attribution.'
        ],
    }
    (HERE / 'metrics.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    if digest(baseline_path) != baseline_hash:
        raise RuntimeError('The active 19-class model changed during training')
    print(json.dumps({'model': best_name, 'clips': report['clips'],
                      'validation': {k: validation[k] for k in ('correct','clips','accuracy','macro_f1','no_prediction')},
                      'test': {k: test[k] for k in ('correct','clips','accuracy','macro_f1','no_prediction')},
                      'test_by_source': {name:{k:v[k] for k in ('correct','clips','accuracy','macro_f1','no_prediction')} for name,v in subset_metrics.items()}}, indent=2), flush=True)

if __name__ == '__main__':
    with threadpool_limits(limits=2):
        main()

