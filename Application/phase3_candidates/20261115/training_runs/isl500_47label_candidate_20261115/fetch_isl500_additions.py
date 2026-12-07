from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

import requests

HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent.parent
REVISION = 'bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32'
REPOSITORY = 'ISL500/ISL-DATA'
API = f'https://huggingface.co/api/datasets/{REPOSITORY}/tree/{REVISION}'
BASE = f'https://huggingface.co/datasets/{REPOSITORY}'
DATA = HERE / 'data'
WORKERS = 8
SPLIT_BY_USER = {f'User{i:03d}': ('train' if i <= 10 else 'validation' if i <= 12 else 'test')
                 for i in range(1, 16)}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def load_inventory():
    inventory = json.loads((CANDIDATE / 'video_inventory.json').read_text(encoding='utf-8'))
    vocabulary = json.loads((CANDIDATE / 'vocabulary.json').read_text(encoding='utf-8'))
    if inventory['revision'] != REVISION:
        raise ValueError('Video inventory is not pinned to the expected ISL500 revision')
    labels = [row['gloss'] for row in vocabulary['labels']
              if row['availability'] == 'available' and row['group'] == 'proposed addition']
    if len(labels) != 23:
        raise ValueError(f'Expected 23 exact-label additions, found {len(labels)}')
    rows = []
    for item in inventory['rows']:
        if item['sign'] not in labels:
            continue
        for clip in item['clips']:
            rows.append({'gloss': item['sign'], 'signer': clip['signer'],
                         'split': SPLIT_BY_USER[clip['signer']],
                         'path': clip['path'], 'size': int(clip['size'])})
    expected = {(signer, label) for signer in SPLIT_BY_USER for label in labels}
    observed = {(row['signer'], row['gloss']) for row in rows}
    if len(rows) != 345 or observed != expected:
        raise ValueError(f'Expected 345 balanced clips; got {len(rows)}')
    return labels, rows


def pinned_rows(rows):
    session = requests.Session()
    by_signer = {}
    for signer in sorted(SPLIT_BY_USER):
        response = session.get(f'{API}/Videos/{signer}', params={'limit': 1000}, timeout=(20, 90))
        response.raise_for_status()
        by_signer[signer] = {item.get('path'): item for item in response.json()
                             if item.get('type') == 'file'}
        print(f'Pinned Hugging Face metadata for {signer}', flush=True)
    manifest = []
    for row in rows:
        upstream = by_signer[row['signer']].get(row['path'])
        if not upstream or int(upstream.get('size', -1)) != row['size']:
            raise ValueError(f'Missing or size-mismatched pinned video: {row["path"]}')
        lfs = upstream.get('lfs') or {}
        digest = lfs.get('oid', '').lower()
        if len(digest) != 64 or any(ch not in '0123456789abcdef' for ch in digest):
            raise ValueError(f'No pinned SHA-256 for {row["path"]}')
        manifest.append({**row, 'sha256': digest,
                         'source_url': f'{BASE}/resolve/{REVISION}/{quote(row["path"], safe="/")}'})
    return manifest


def download_one(row):
    target = DATA / row['path']
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size == row['size'] and sha256(target) == row['sha256']:
        return 'cached', row['size']
    partial = target.with_suffix(target.suffix + '.part')
    last_error = None
    for attempt in range(4):
        try:
            with requests.get(row['source_url'], stream=True, timeout=(30, 180)) as response:
                response.raise_for_status()
                with partial.open('wb') as stream:
                    for block in response.iter_content(1 << 20):
                        if block:
                            stream.write(block)
            if partial.stat().st_size != row['size'] or sha256(partial) != row['sha256']:
                raise ValueError(f'Integrity check failed for {row["path"]}')
            partial.replace(target)
            return 'downloaded', row['size']
        except (requests.RequestException, OSError, ValueError) as exc:
            last_error = exc
            partial.unlink(missing_ok=True)
            if attempt < 3:
                time.sleep(2 ** attempt)
    raise last_error


def main():
    labels, rows = load_inventory()
    manifest_rows = pinned_rows(rows)
    expected_bytes = sum(row['size'] for row in manifest_rows)
    if expected_bytes != 6030616354:
        raise ValueError(f'Video bytes differ from pinned inventory: {expected_bytes}')
    free = __import__('shutil').disk_usage(HERE.drive or 'C:\\').free
    if free < expected_bytes + (2 << 30):
        raise OSError(f'Not enough free space for isolated candidate: {free} bytes free')
    manifest = {
        'source': f'https://huggingface.co/datasets/{REPOSITORY}',
        'revision': REVISION,
        'license_note': 'Research and academic use only per the ISL500/ISL-DATA dataset card.',
        'target_labels': labels,
        'split_signers': {'train': [f'User{i:03d}' for i in range(1, 11)],
                          'validation': ['User011', 'User012'],
                          'test': ['User013', 'User014', 'User015']},
        'clips': manifest_rows,
        'expected_bytes': expected_bytes,
    }
    manifest_path = DATA / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    counts = {'downloaded': 0, 'cached': 0}
    bytes_done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        future_map = {pool.submit(download_one, row): row for row in manifest_rows}
        for i, future in enumerate(as_completed(future_map), 1):
            state, size = future.result()
            counts[state] += 1
            bytes_done += size
            if i % 10 == 0 or i == len(manifest_rows):
                print(f'{i}/{len(manifest_rows)} videos verified ({bytes_done/1e9:.2f}/{expected_bytes/1e9:.2f} GB)', flush=True)
    print(json.dumps({'labels': len(labels), 'clips': len(manifest_rows),
                      'expected_bytes': expected_bytes, **counts,
                      'manifest': str(manifest_path), 'data_folder': str(DATA)}, indent=2), flush=True)

if __name__ == '__main__':
    main()
