from __future__ import annotations

import hashlib
import io
import json
import pickle
import sys
from sklearn.linear_model import RidgeClassifier
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, f1_score
from threadpoolctl import threadpool_limits

HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent.parent
APP = CANDIDATE.parent.parent
sys.path.insert(0, str(APP))
from dual_isl_v1.pilot import FEATURES, PilotModel, describe
from phase2 import train as pilot_training

NEW_LABELS = ('AFTERNOON', 'CARD', 'HOSPITAL', 'MONEY', 'TRAIN')
SEED = 20261115

class SafeNumpyUnpickler(pickle.Unpickler):
    """Allow only NumPy array reconstruction and harmless built-in containers."""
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


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def include_video(path: Path):
    with path.open('rb') as stream:
        payload = SafeNumpyUnpickler(stream).load()
    points = np.asarray(payload['keypoints'], dtype=np.float32)
    confidence = np.asarray(payload['confidences'], dtype=np.float32)
    height, width = map(float, payload['vid_shape'][:2])
    if (points.ndim != 3 or points.shape[1:] != (75, 3)
            or confidence.shape != points.shape[:2] or min(height, width) <= 0
            or not np.isfinite(points).all() or not np.isfinite(confidence).all()):
        raise ValueError(f'Unexpected or invalid OpenHands sample: {path}')

    # OpenHands saved image X/Y in pixels, while SIGNA's live pipeline stores
    # MediaPipe X/Y normalized to image width/height. Z is already normalized.
    points[:, :, 0] /= width
    points[:, :, 1] /= height
    aspect = height / width
    frame_count = len(points)
    hands = np.zeros((frame_count, 2, 64), dtype=np.float32)
    for slot, source_slice in enumerate((slice(33, 54), slice(54, 75))):
        hand_points = points[:, source_slice, :]
        hand_conf = confidence[:, source_slice]
        hands[:, slot, 0] = (hand_conf.max(axis=1) > 0).astype(np.float32)
        hands[:, slot, 1:] = hand_points.reshape(frame_count, 63)

    shoulders = points[:, (11, 12), :2].copy()
    shoulders[:, :, 1] *= aspect
    shoulder_confidence = confidence[:, (11, 12)]
    widths = np.linalg.norm(shoulders[:, 0] - shoulders[:, 1], axis=1)
    valid = ((shoulder_confidence.min(axis=1) >= .45)
             & np.isfinite(shoulders).all(axis=(1, 2)) & (widths >= .04))
    poses = np.zeros((frame_count, 3), dtype=np.float32)
    poses[valid, :2] = shoulders[valid].mean(axis=1)
    poses[valid, 2] = widths[valid]
    times = np.linspace(0, 1, frame_count, dtype=np.float32)
    video = [times, hands, poses, aspect]
    features = np.stack([describe(*video, mirrored=mirror) for mirror in (False, True)])
    if features.shape != (2, FEATURES) or not np.isfinite(features).all():
        raise ValueError(f'Invalid SIGNA feature conversion: {path}')
    return video, features


def make_new_rows():
    manifest = json.loads((HERE / 'source_manifest.json').read_text(encoding='utf-8'))
    if set(manifest['target_labels']) != set(NEW_LABELS):
        raise ValueError('Downloaded INCLUDE labels do not match the requested five-label subset')
    train_by_label, test_rows = {}, []
    rows_by_label = {label: [] for label in NEW_LABELS}
    for item in manifest['files']:
        path = HERE / item['file']
        if path.stat().st_size != item['bytes'] or file_hash(path) != item['sha256']:
            raise ValueError(f'Downloaded landmark file failed integrity check: {path}')
        video, features = include_video(path)
        rows_by_label[item['label']].append({
            'gloss': item['label'], 'path': item['source_member'],
            'signer': 'INCLUDE-' + Path(item['source_member']).stem,
            'video': video, 'features': features, 'split': item['split'],
        })
    train_rows, validation_rows = [], []
    for label, items in rows_by_label.items():
        official_train = sorted((row for row in items if row['split'] == 'train'), key=lambda row: row['path'])
        official_test = [row for row in items if row['split'] == 'test']
        if len(official_train) < 3 or not official_test:
            raise ValueError(f'Insufficient official train/test examples for {label}')
        # Hold out two source training samples per new gloss for validation.
        validation_rows.extend(official_train[:2])
        train_rows.extend(official_train[2:])
        test_rows.extend(official_test)
    return train_rows, validation_rows, test_rows


def summarize(rows, labels):
    true = [row['gloss'] for row in rows]
    guesses = [pilot_training.predict if False else None for _ in ()]
    predictions = [row.get('prediction') for row in rows]
    clean = [guess if guess is not None else '<no prediction>' for guess in predictions]
    return {
        'clips': len(rows),
        'correct': sum(guess == expected for guess, expected in zip(predictions, true)),
        'accuracy': float(accuracy_score(true, clean)) if rows else 0.0,
        'macro_f1': float(f1_score(true, clean, labels=labels, average='macro', zero_division=0)) if rows else 0.0,
        'no_prediction': sum(guess is None for guess in predictions),
        'predictions': [{'source': row['path'], 'expected': row['gloss'],
                         'predicted': row.get('prediction')} for row in rows],
    }


def ridge_candidates(rows, mean, scale, labels):
    usable = [row for row in rows if row['features'] is not None]
    features = np.stack([describe(*row['video'], mirrored=mirror, trim=trim)
                         for row in usable for trim in (-.06, 0., .06, .12)
                         for mirror in (False, True)])
    classes = np.repeat([row['gloss'] for row in usable], 8)
    if set(classes) != set(labels):
        raise ValueError('Training extraction lost all usable clips for at least one class')
    values = (features - mean) / scale
    for alpha in (10, 100, 1000):
        estimator = RidgeClassifier(alpha=alpha).fit(values, classes)
        yield f'Ridge alpha={alpha}', dict(first=np.zeros((FEATURES, 0)), bias=np.zeros(0),
                                            final=estimator.coef_.T, intercept=estimator.intercept_)
def main():
    old_manifest_path = APP / 'phase2_daily_life' / 'data' / 'manifest.json'
    old_manifest = json.loads(old_manifest_path.read_text(encoding='utf-8'))
    old_cache = APP / 'phase2_daily_life' / 'cache'
    old_labels = list(old_manifest['labels'])
    labels = sorted(set(old_labels) | set(NEW_LABELS))
    if len(old_labels) != 19 or len(labels) != 24:
        raise ValueError(f'Expected 19 existing and 5 new labels, got {len(old_labels)} and {len(labels)}')
    baseline_path = APP / 'phase3_candidates' / '20261114' / 'expanded_pilot_model.npz'
    baseline_hash = file_hash(baseline_path)

    pilot_training.CLASSES = labels
    old = {split: pilot_training.load_split(old_manifest['clips'], old_cache, split)
           for split in ('train', 'validation', 'test')}
    new_train, new_validation, new_test = make_new_rows()
    train_rows = old['train'] + new_train
    validation_rows = old['validation'] + new_validation
    test_rows = old['test'] + new_test
    usable = [row for row in train_rows if row['features'] is not None]
    if set(row['gloss'] for row in usable) != set(labels):
        raise ValueError('At least one class has no usable training features')
    base = np.concatenate([row['features'] for row in usable])
    mean, scale = base.mean(axis=0), np.maximum(base.std(axis=0), .15)

    temp_model = HERE / 'candidate_tmp.npz'
    model_path = HERE / 'candidate_model.npz'
    leaderboard, best, winner_name = [], (-1.0, -1.0), None
    for name, weights in ridge_candidates(train_rows, mean, scale, labels):
        np.savez_compressed(temp_model, schema=np.asarray(1), labels=np.asarray(labels),
                            mean=mean, scale=scale,
                            **{key: value.astype(np.float32) for key, value in weights.items()})
        candidate = PilotModel(temp_model)
        stats = pilot_training.evaluate(candidate, validation_rows)
        leaderboard.append({'model': name, 'accuracy': stats['accuracy'],
                            'macro_f1': stats['macro_f1']})
        print(f"{name}: validation accuracy={stats['accuracy']:.4f}, macro-F1={stats['macro_f1']:.4f}", flush=True)
        score = (stats['accuracy'], stats['macro_f1'])
        if score > best:
            best, winner_name = score, name
            model_path.write_bytes(temp_model.read_bytes())
    temp_model.unlink(missing_ok=True)
    if winner_name is None:
        raise RuntimeError('No candidate classifier was produced')

    model = PilotModel(model_path)
    for row in test_rows:
        row['prediction'] = pilot_training.predict(model, row)
    for row in validation_rows:
        row['prediction'] = pilot_training.predict(model, row)
    validation_summary = summarize(validation_rows, labels)
    test_summary = summarize(test_rows, labels)
    test_new = summarize([row for row in test_rows if row['gloss'] in NEW_LABELS], NEW_LABELS)
    test_existing = summarize([row for row in test_rows if row['gloss'] in old_labels], old_labels)
    per_label = {}
    for label in labels:
        items = [row for row in test_rows if row['gloss'] == label]
        per_label[label] = {'clips': len(items),
                            'correct': sum(row.get('prediction') == label for row in items),
                            'accuracy': (sum(row.get('prediction') == label for row in items) / len(items)) if items else None,
                            'predictions': [{'source': row['path'], 'expected': row['gloss'],
                                             'predicted': row.get('prediction')} for row in items]}
    report = {
        'candidate': '24-class SIGNA PilotModel candidate (19 existing + five new labels)',
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'model': winner_name, 'model_sha256': file_hash(model_path),
        'baseline_19_model_sha256_before_training': baseline_hash,
        'feature_schema': 1, 'feature_count': FEATURES,
        'labels': labels, 'new_labels': list(NEW_LABELS),
        'old_dataset': 'ISL500/ISL-DATA 19-class train/validation/test cache, unchanged',
        'new_dataset': 'INCLUDE / AI4Bharat OpenHands pose subset, CC-BY-4.0',
        'new_source_official_split': json.loads((HERE / 'source_manifest.json').read_text(encoding='utf-8'))['official_split_counts'],
        'new_validation_policy': 'Two deterministic samples per new label were held out from the official training list; official test list remained untouched.',
        'clips': {'train': len(train_rows), 'validation': len(validation_rows), 'test': len(test_rows),
                  'usable_train': len(usable), 'new_train': len(new_train),
                  'new_validation': len(new_validation), 'new_test': len(new_test)},
        'validation': validation_summary, 'test': test_summary,
        'test_existing_19': test_existing, 'test_new_5': test_new,
        'test_per_label': per_label, 'model_selection': leaderboard,
        'warnings': [],
        'limitations': [
            'This is an offline candidate and was not installed in the application.',
            'The five new labels use official INCLUDE train/test samples; signer identifiers are not provided, so this is not signer-independent evaluation.',
            'The official test has only 1 to 4 clips per new label; per-label scores are preliminary.',
            'Exact English label matching does not prove that the sign variant matches the app vocabulary; an ISL-fluent review is still needed.',
            'The 100-label target is not complete; the candidate has 24 labels and requires new verified data for the remaining 76 labels.',
            'The source dataset license is CC-BY-4.0; attribution and license terms must be retained.'
        ],
        'source_manifest_sha256': file_hash(HERE / 'source_manifest.json'),
        'old_manifest_sha256': file_hash(old_manifest_path),
        'training_script_sha256': file_hash(Path(__file__).resolve()),
        'random_seed': None, 'determinism': 'RidgeClassifier with fixed data/split order',
    }
    (HERE / 'metrics.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    if file_hash(baseline_path) != baseline_hash:
        raise RuntimeError('Active 19-class baseline file changed during training')
    print(json.dumps({key: report[key] for key in ('model', 'clips', 'validation', 'test',
          'test_existing_19', 'test_new_5', 'test_per_label')}, indent=2), flush=True)

if __name__ == '__main__':
    with threadpool_limits(limits=2):
        main()




