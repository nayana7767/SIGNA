"""Train on known signers, select on validation signers, and score unseen signers."""
import argparse
import json
from pathlib import Path
import warnings
import sys

import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import RidgeClassifier
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.neural_network import MLPClassifier
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'isl_core'))

from dual_isl_v1.pilot import FEATURES, PilotModel, SCHEMA, describe
from .fetch import LABELS, REVISION, SPLITS, digest


CLASSES = sorted(LABELS.values())
SEED = 11


def load_split(rows, cache, split):
    prepared = []
    for row in rows:
        if row['split'] != split:
            continue
        item = dict(row)
        path = cache / row['signer'] / (row['sha256'] + '.npz')
        with np.load(path, allow_pickle=False) as values:
            item['video'] = [values[key] for key in ('times', 'hands', 'poses', 'aspect')]
        try:
            item['features'] = np.stack([describe(*item['video'], mirrored=mirror) for mirror in (False, True)])
        except ValueError as exc:
            item['features'] = None
            item['tracking_error'] = str(exc)
        prepared.append(item)
    return prepared


def predict(model, row):
    if row['features'] is None:
        return None
    return model.labels[int(model.scores(row['features']).mean(axis=0).argmax())]


def evaluate(model, rows):
    items = []
    for row in rows:
        item = {key: row[key] for key in ('signer', 'path', 'gloss')}
        item['prediction'] = predict(model, row)
        if 'tracking_error' in row:
            item['tracking_error'] = row['tracking_error']
        items.append(item)
    labels = [item['gloss'] for item in items]
    guesses = [item['prediction'] or '<no prediction>' for item in items]
    matrix = confusion_matrix(labels, guesses, labels=CLASSES + ['<no prediction>'])
    return dict(clips=len(items), correct=int(np.trace(matrix)),
                accuracy=float(np.trace(matrix) / len(items)),
                macro_f1=float(f1_score(labels, guesses, labels=CLASSES, average='macro', zero_division=0)),
                no_prediction=guesses.count('<no prediction>'),
                confusion=matrix[:len(CLASSES)].tolist(), predictions=items)


def train(rows, mean, scale):
    usable = [row for row in rows if row['features'] is not None]
    features = np.stack([describe(*row['video'], mirrored=mirror, trim=trim)
                         for row in usable for trim in (-.06, 0., .06, .12) for mirror in (False, True)])
    labels = np.repeat([row['gloss'] for row in usable], 8)
    if set(labels) != set(CLASSES):
        raise ValueError('Training extraction lost all usable clips for at least one class')
    values = (features - mean) / scale
    for alpha in (10, 100, 1000):
        estimator = RidgeClassifier(alpha=alpha).fit(values, labels)
        yield f'Ridge alpha={alpha}', dict(first=np.zeros((FEATURES, 0)), bias=np.zeros(0),
                                            final=estimator.coef_.T, intercept=estimator.intercept_)
    for alpha in (.1, 1., 10.):
        estimator = MLPClassifier(hidden_layer_sizes=(32,), alpha=alpha, max_iter=450,
                                  random_state=SEED, solver='lbfgs')
        with warnings.catch_warnings():
            warnings.simplefilter('error', ConvergenceWarning)
            estimator.fit(values, labels)
        first, final = estimator.coefs_
        bias, intercept = estimator.intercepts_
        yield f'MLP width=32 alpha={alpha}', dict(first=first, bias=bias, final=final, intercept=intercept)


def run(args):
    manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
    rows = manifest['clips']
    expected = {(f'User{number:03d}', split, gloss) for split, numbers in SPLITS.items()
                for number in numbers for gloss in CLASSES}
    observed = {(row['signer'], row['split'], row['gloss']) for row in rows}
    if manifest['revision'] != REVISION or observed != expected or len(rows) != len(expected):
        raise ValueError('Manifest differs from the pinned signer/class split')
    if len({row['sha256'] for row in rows}) != len(rows):
        raise ValueError('Duplicate video hash across clips')
    training = load_split(rows, args.cache, 'train')
    validation = load_split(rows, args.cache, 'validation')
    base = np.concatenate([row['features'] for row in training if row['features'] is not None])
    mean, scale = base.mean(axis=0), np.maximum(base.std(axis=0), .15)
    args.output.mkdir(parents=True, exist_ok=True)
    candidate_path = args.output / 'candidate.npz'
    winner_path = args.output / 'pilot_model.npz'
    leaderboard = []
    best = (-1., -1.)
    for name, weights in train(training, mean, scale):
        np.savez_compressed(candidate_path, schema=np.asarray(SCHEMA), labels=np.asarray(CLASSES),
                            mean=mean, scale=scale, **{key: value.astype(np.float32) for key, value in weights.items()})
        candidate = PilotModel(candidate_path)
        stats = evaluate(candidate, validation)
        score = stats['accuracy'], stats['macro_f1']
        print(name, score, flush=True)
        leaderboard.append(dict(model=name, accuracy=score[0], macro_f1=score[1]))
        if score > best:
            best = score
            winner_path.write_bytes(candidate_path.read_bytes())
            winner_name = name
    candidate_path.unlink()
    winner = PilotModel(winner_path)
    # Test clips are first loaded here, after the model and preprocessing are fixed.
    test = load_split(rows, args.cache, 'test')
    test_stats = evaluate(winner, test)
    test_stats['by_signer'] = {}
    for signer in sorted({item['signer'] for item in test_stats['predictions']}):
        predictions = [item for item in test_stats['predictions'] if item['signer'] == signer]
        test_stats['by_signer'][signer] = dict(clips=len(predictions),
                                               correct=sum(item['prediction'] == item['gloss'] for item in predictions))
    report = dict(source=manifest['source'], revision=REVISION, manifest_sha256=digest(args.manifest),
                  model=winner_name, model_sha256=digest(winner_path), sklearn=sklearn_version, seed=SEED,
                  labels=CLASSES, confusion_columns=CLASSES + ['<no prediction>'], chance_accuracy=1 / len(CLASSES),
                  split_signers={split: [f'User{number:03d}' for number in numbers]
                                 for split, numbers in SPLITS.items()},
                  training_clips=len(training), training_usable=len(base) // 2, selection=leaderboard,
                  validation=evaluate(winner, validation), test=test_stats,
                  extraction=json.loads((args.cache / 'extraction.json').read_text(encoding='utf-8')))
    (args.output / 'metrics.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: test_stats[key] for key in ('correct', 'clips', 'accuracy', 'macro_f1', 'by_signer')}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    with threadpool_limits(limits=2):
        run(parser.parse_args())


if __name__ == '__main__':
    main()
