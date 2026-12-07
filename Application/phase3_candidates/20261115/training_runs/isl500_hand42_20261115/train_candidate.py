from __future__ import annotations

import hashlib
import json
import platform
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import h5py
import joblib
import numpy as np
import sklearn
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC

HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent.parent
APP = CANDIDATE.parent.parent
SEED = 20261115
WINDOW = 30
FEATURES_PER_FRAME = 128


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def load_sequence(path: Path) -> np.ndarray:
    with h5py.File(path, 'r') as source:
        if 'intermediate' not in source:
            raise ValueError(f'Missing intermediate tensor: {path}')
        hands = np.asarray(source['intermediate'], dtype=np.float32)
    if hands.ndim != 4 or hands.shape[1:] != (2, 21, 3):
        raise ValueError(f'Unexpected hand tensor {hands.shape}: {path}')
    if len(hands) < WINDOW or not np.isfinite(hands).all():
        raise ValueError(f'Invalid or too-short hand sequence: {path}')
    # Match dual_isl_v1.word_runtime.hand_features: each hand is a presence
    # mask followed by 21 XYZ points. These source slots have no side labels.
    present = np.any(hands != 0, axis=(2, 3)).astype(np.float32)
    output = np.zeros((len(hands), 2, 64), dtype=np.float32)
    output[:, :, 0] = present
    output[:, :, 1:] = hands.reshape(len(hands), 2, 63)
    return output.reshape(len(hands), FEATURES_PER_FRAME)


def window_samples(sequence: np.ndarray) -> list[np.ndarray]:
    starts = np.unique(np.rint(np.linspace(0, len(sequence) - WINDOW, 3)).astype(int))
    samples = []
    for start in starts:
        window = sequence[start:start + WINDOW]
        if np.count_nonzero(window[:, (0, 64)]) < 5:
            continue
        pooled = np.stack([part.mean(axis=0) for part in np.array_split(window, 4, axis=0)]).astype(np.float32)
        samples.append(pooled.reshape(-1))
    return samples


def swap_hands(flat: np.ndarray) -> np.ndarray:
    return flat.reshape(-1, 4, 2, 64)[:, :, ::-1, :].copy().reshape(-1, 4 * FEATURES_PER_FRAME)


def make_records():
    vocab = json.loads((CANDIDATE / 'vocabulary.json').read_text(encoding='utf-8'))
    inventory = json.loads((CANDIDATE / 'landmark_inventory.json').read_text(encoding='utf-8'))
    splits = vocab['signer_split']
    split_for_signer = {signer: split for split, signers in splits.items() for signer in signers}
    rows = {row['sign']: row for row in inventory['rows']}
    labels = [row['gloss'] for row in vocab['labels'] if row['availability'] == 'available']
    if len(labels) != 42 or len(set(labels)) != 42:
        raise ValueError(f'Expected the inventory\'s 42 available labels, found {len(labels)}')
    records = []
    for label in labels:
        if label not in rows:
            raise ValueError(f'No landmark inventory entry for {label}')
        clips = rows[label]['landmark_paths']
        if len(clips) != 15:
            raise ValueError(f'{label} expected 15 signer clips, found {len(clips)}')
        seen_signers = set()
        for clip in clips:
            signer = clip['signer']
            if signer in seen_signers or signer not in split_for_signer:
                raise ValueError(f'Duplicate or unassigned signer for {label}: {signer}')
            seen_signers.add(signer)
            path = CANDIDATE / 'data' / 'landmarks' / signer / Path(clip['path']).name
            if path.stat().st_size != clip['size'] or sha256(path) != clip['oid']:
                raise ValueError(f'Landmark integrity check failed: {path}')
            records.append({'label': label, 'signer': signer,
                            'split': split_for_signer[signer], 'path': path,
                            'sequence': load_sequence(path)})
    return labels, splits, records


def expand_split(records, split):
    xs, ys, refs = [], [], []
    for record in records:
        if record['split'] != split:
            continue
        windows = window_samples(record['sequence'])
        for sample in windows:
            xs.append(sample)
            ys.append(record['label'])
            refs.append(record)
    return np.asarray(xs, dtype=np.float32), np.asarray(ys), refs


def score_clips(model, records, split, labels, order_mode='ensemble'):
    y_true, y_pred, details = [], [], []
    for record in records:
        if record['split'] != split:
            continue
        windows = window_samples(record['sequence'])
        if not windows:
            prediction = None
        else:
            x = np.asarray(windows, dtype=np.float32)
            if order_mode == 'raw':
                scores = model.decision_function(x).mean(axis=0)
            elif order_mode == 'swapped':
                scores = model.decision_function(swap_hands(x)).mean(axis=0)
            else:
                raw_scores = model.decision_function(x).mean(axis=0)
                swapped_scores = model.decision_function(swap_hands(x)).mean(axis=0)
                scores = (raw_scores + swapped_scores) / 2
            prediction = labels[int(np.argmax(scores))]
        y_true.append(record['label'])
        y_pred.append(prediction or '<no valid window>')
        details.append({'signer': record['signer'], 'expected': record['label'],
                        'predicted': prediction})
    accuracy = accuracy_score(y_true, y_pred) if y_true else 0.0
    macro_f1 = f1_score(y_true, y_pred, labels=labels, average='macro', zero_division=0) if y_true else 0.0
    return {'clips': len(y_true), 'correct': sum(a == b for a, b in zip(y_true, y_pred)),
            'accuracy': float(accuracy), 'macro_f1': float(macro_f1),
            'predictions': details}


def main():
    labels, splits, records = make_records()
    train_x, train_y, _ = expand_split(records, 'train')
    print(f"Loaded {len(records)} verified clips; {len(train_y)} train windows", flush=True)
    val_rows = []
    selected = None
    leaderboard = []
    for c in (0.01, 0.1, 1.0):
        print(f"Fitting validation candidate C={c}", flush=True)
        model = make_pipeline(StandardScaler(), LinearSVC(C=c, class_weight='balanced',
                                                            dual=False, max_iter=4000,
                                                            random_state=SEED))
        # Slot order is unknown in the H5 files, so train on both source orders.
        model.fit(np.concatenate([train_x, swap_hands(train_x)]),
                  np.concatenate([train_y, train_y]))
        validation = score_clips(model, records, 'validation', labels, 'ensemble')
        leaderboard.append({'C': c, 'accuracy': validation['accuracy'],
                            'macro_f1': validation['macro_f1']})
        rank = (validation['accuracy'], validation['macro_f1'])
        if selected is None or rank > selected[0]:
            selected = (rank, c, model, validation)
    _, best_c, model, validation = selected
    test = score_clips(model, records, 'test', labels, 'ensemble')
    raw_test = score_clips(model, records, 'test', labels, 'raw')
    swapped_test = score_clips(model, records, 'test', labels, 'swapped')
    labels_path = HERE / 'labels.json'
    model_path = HERE / 'candidate_model.joblib'
    labels_path.write_text(json.dumps(labels, indent=2) + '\n', encoding='utf-8')
    joblib.dump(model, model_path, compress=3)
    per_label = {}
    for label in labels:
        items = [row for row in test['predictions'] if row['expected'] == label]
        correct = sum(row['predicted'] == label for row in items)
        per_label[label] = {'correct': correct, 'clips': len(items),
                            'accuracy': correct / len(items) if items else None,
                            'predictions': items}
    metrics = {
        'run': 'ISL500 42-label hand-only experimental candidate',
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'dataset': 'ISL500/ISL-DATA repository revision bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32',
        'target_labels': labels,
        'target_count': 100,
        'available_labels': len(labels),
        'unavailable_target_labels': 58,
        'feature_schema': 'Each 30-frame window is pooled into 4 temporal bins x (left mask + 21 XYZ + right mask + 21 XYZ) = 512; H5 source slots were unlabeled and hand-order swap augmentation/ensemble was used',
        'split_signers': splits,
        'clips_by_split': {split: sum(row['split'] == split for row in records)
                           for split in splits},
        'windows_per_train_clip': 'up to 3 evenly spaced 30-frame windows, then both hand-slot orders',
        'model': 'sklearn StandardScaler + LinearSVC',
        'hyperparameter_selection': {'C_candidates': [0.01, 0.1, 1.0],
                                     'selected_C': best_c,
                                     'validation_order_ensemble': validation,
                                     'leaderboard': leaderboard},
        'test_order_ensemble': test,
        'test_raw_slot_order': raw_test,
        'test_swapped_slot_order': swapped_test,
        'test_per_label': per_label,
        'source_data_integrity': 'All selected H5 files passed inventory size and SHA-256 checks before training.',
        'limitations': [
            'This is a hand-only offline candidate; it does not reproduce active PilotModel shoulder-relative pose features.',
            'The 100 target vocabulary has 58 labels without exact ISL500 examples.',
            'The 42 exact filename mappings have not been reviewed by an ISL-fluent signer.',
            'The held-out test uses only three unseen source signers per label and is not live-webcam accuracy.',
            'Raw landmark files do not contain handedness; reported main metrics average predictions over both hand orders.',
            'The app uses an optional TensorFlow word runtime; this sklearn artifact is not wired into the app.'
        ],
        'environment': {'python': platform.python_version(), 'numpy': np.__version__,
                        'scikit_learn': sklearn.__version__},
        'model_sha256': sha256(model_path),
        'labels_sha256': sha256(labels_path),
    }
    (HERE / 'metrics.json').write_text(json.dumps(metrics, indent=2) + '\n', encoding='utf-8')
    truth = [r['expected'] for r in test['predictions']]
    guesses = [r['predicted'] if r['predicted'] is not None else '<no valid window>'
               for r in test['predictions']]
    confusion = confusion_matrix(truth, guesses, labels=labels + ['<no valid window>'])
    np.save(HERE / 'test_confusion_matrix.npy', confusion)
    print(json.dumps({k: metrics[k] for k in ('available_labels', 'clips_by_split',
          'model', 'hyperparameter_selection', 'test_order_ensemble',
          'test_raw_slot_order', 'test_swapped_slot_order')}, indent=2))

if __name__ == '__main__':
    main()




