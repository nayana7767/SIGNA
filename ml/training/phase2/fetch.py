"""Fetch a pinned, signer-labelled ISL500 subset without downloading the full repository."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import quote

import requests

REPO = 'https://huggingface.co/datasets/ISL500/ISL-DATA'
REVISION = 'bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32'
LABELS = {'Go': 'GO', 'Hello': 'HELLO', 'I': 'I', 'School': 'SCHOOL',
          'Thankyou': 'THANK_YOU', 'Tomorrow': 'TOMORROW', 'Where': 'WHERE', 'You': 'YOU'}
SPLITS = {'train': tuple(range(1, 11)), 'validation': (11, 12), 'test': (13, 14, 15)}


def inventory(item):
    signer, split = item
    url = f'https://huggingface.co/api/datasets/ISL500/ISL-DATA/tree/{REVISION}/Videos/{signer}'
    response = requests.get(url, params={'limit': 1000}, timeout=45)
    response.raise_for_status()
    rows = []
    for file in response.json():
        path = file['path']
        name = Path(path).name
        gloss = LABELS.get(name.split('__', 1)[0])
        if gloss is not None and name.endswith('.mp4'):
            rows.append(dict(path=path, signer=signer, split=split, gloss=gloss,
                             sha256=file['lfs']['oid'], bytes=file['size']))
    if sorted(row['gloss'] for row in rows) != sorted(LABELS.values()):
        raise ValueError(f'{signer} does not have exactly one clip per requested gloss')
    return sorted(rows, key=lambda row: row['gloss'])


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def download(root, row):
    relative = row['path']
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size == row['bytes'] and digest(target) == row['sha256']:
        return
    part = target.with_suffix('.mp4.part')
    for attempt in range(3):
        try:
            with requests.get(f'{REPO}/resolve/{REVISION}/{quote(relative)}', stream=True,
                              timeout=(20, 90)) as response:
                response.raise_for_status()
                with part.open('wb') as handle:
                    for block in response.iter_content(1024 * 1024):
                        handle.write(block)
            if part.stat().st_size != row['bytes'] or digest(part) != row['sha256']:
                raise ValueError(f'Hash or size mismatch for {relative}')
            part.replace(target)
            print(f'Downloaded {relative}', flush=True)
            return
        except (requests.RequestException, OSError, ValueError):
            part.unlink(missing_ok=True)
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    manifest = args.data / 'manifest.json'
    if manifest.exists():
        data = json.loads(manifest.read_text(encoding='utf-8'))
        if data['revision'] != REVISION:
            raise ValueError('Existing manifest has a different ISL500 revision')
        rows = data['clips']
    else:
        items = [(f'User{number:03d}', split) for split, numbers in SPLITS.items() for number in numbers]
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            rows = [row for group in executor.map(inventory, items) for row in group]
        if len({row['sha256'] for row in rows}) != len(rows):
            raise ValueError('The subset contains duplicate video hashes')
        args.data.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps(dict(source=REPO, revision=REVISION, clips=rows), indent=2) + '\n',
                            encoding='utf-8')
    print(f'{len(rows)} clips, {sum(row["bytes"] for row in rows) / 1e9:.2f} GB', flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        list(executor.map(lambda row: download(args.data, row), rows))


if __name__ == '__main__':
    main()
